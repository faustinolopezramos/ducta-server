"""
Copyright (C) 2024-2026 Faustino Lopez Ramos

This file is part of ducta_server.

Licensed under the Apache License, Version 2.0 (the "License"); you may not
use this file except in compliance with the License. You may obtain a copy
of the License at

    https://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
License for the specific language governing permissions and limitations
under the License.

SPDX-License-Identifier: Apache-2.0

Single sign-on with OpenID Connect (ADR 0004: SSO after per-project roles): the
authorization-code flow with PKCE against the company's identity provider. The server
never sees a password; the ID token is verified (signature from the provider's JWKS,
issuer, audience, nonce, expiry) before an account is used.

Settings (environment):

* ``DUCTA_OIDC_ISSUER`` — the provider (its ``/.well-known/openid-configuration`` is read);
* ``DUCTA_OIDC_CLIENT_ID`` and, for a confidential client, ``DUCTA_OIDC_CLIENT_SECRET``;
* ``DUCTA_OIDC_REDIRECT_URI`` — ``https://<server>/api/auth/oidc/callback``;
* ``DUCTA_OIDC_SCOPES`` (``openid email profile``);
* ``DUCTA_OIDC_DEFAULT_ROLE`` (``member``: no project until someone grants one);
* ``DUCTA_OIDC_ROLE_CLAIM`` and ``DUCTA_OIDC_ROLE_MAP`` (``group=role,group=role``): roles
  from the provider's groups, applied at every login.
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
import secrets
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import jwt

STATE_COOKIE = "ducta_oidc"
STATE_TTL_SECONDS = 600
_DISCOVERY: Dict[str, Any] = {}


class OIDCError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


@dataclass
class OIDCConfig:
    issuer: str
    client_id: str
    redirect_uri: str
    client_secret: Optional[str] = None
    scopes: str = "openid email profile"
    default_role: str = "member"
    role_claim: Optional[str] = None
    role_map: Dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> Optional["OIDCConfig"]:
        issuer = os.environ.get("DUCTA_OIDC_ISSUER", "").strip().rstrip("/")
        client_id = os.environ.get("DUCTA_OIDC_CLIENT_ID", "").strip()
        redirect = os.environ.get("DUCTA_OIDC_REDIRECT_URI", "").strip()
        if not (issuer and client_id and redirect):
            return None
        mapping: Dict[str, str] = {}
        for pair in os.environ.get("DUCTA_OIDC_ROLE_MAP", "").split(","):
            if "=" in pair:
                group, role = pair.split("=", 1)
                mapping[group.strip()] = role.strip()
        return cls(
            issuer=issuer, client_id=client_id, redirect_uri=redirect,
            client_secret=os.environ.get("DUCTA_OIDC_CLIENT_SECRET") or None,
            scopes=os.environ.get("DUCTA_OIDC_SCOPES", "openid email profile"),
            default_role=os.environ.get("DUCTA_OIDC_DEFAULT_ROLE", "member"),
            role_claim=os.environ.get("DUCTA_OIDC_ROLE_CLAIM") or None, role_map=mapping,
        )  # fmt: skip


def discovery(config: OIDCConfig, http: Any = None) -> Dict[str, Any]:
    """The provider's metadata (cached)."""
    if config.issuer not in _DISCOVERY:
        import httpx

        client = http or httpx
        response = client.get(f"{config.issuer}/.well-known/openid-configuration", timeout=10)
        response.raise_for_status()
        data = response.json()
        if data.get("issuer", "").rstrip("/") != config.issuer:
            raise OIDCError("The provider's metadata names another issuer.", status=502)
        _DISCOVERY[config.issuer] = data
    return dict(_DISCOVERY[config.issuer])


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def start(config: OIDCConfig, signing_key: str, meta: Dict[str, Any]) -> Dict[str, str]:
    """``{"url", "cookie"}``: where to send the browser, and the signed state to keep."""
    from urllib.parse import urlencode

    state, nonce, verifier = (
        secrets.token_urlsafe(24),
        secrets.token_urlsafe(24),
        secrets.token_urlsafe(48),
    )
    challenge = _b64(hashlib.sha256(verifier.encode("ascii")).digest())
    query = urlencode({
        "response_type": "code", "client_id": config.client_id, "redirect_uri": config.redirect_uri,
        "scope": config.scopes, "state": state, "nonce": nonce,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })  # fmt: skip
    cookie = jwt.encode(
        {"state": state, "nonce": nonce, "verifier": verifier, "exp": int(time.time()) + STATE_TTL_SECONDS},
        signing_key, algorithm="HS256",
    )  # fmt: skip
    return {"url": f"{meta['authorization_endpoint']}?{query}", "cookie": cookie}


def finish(config: OIDCConfig, signing_key: str, meta: Dict[str, Any], *, code: str, state: str,
           cookie: Optional[str], http: Any = None, jwks_client: Any = None) -> Dict[str, Any]:  # fmt: skip
    """The verified ID-token claims of the person who signed in."""
    if not cookie:
        raise OIDCError("The sign-in started elsewhere or expired: start again.")
    try:
        saved = jwt.decode(cookie, signing_key, algorithms=["HS256"])
    except jwt.InvalidTokenError as e:
        raise OIDCError("The sign-in expired: start again.") from e
    if not secrets.compare_digest(str(saved.get("state")), state):
        raise OIDCError("The sign-in does not match the one started here.")
    import httpx

    client = http or httpx
    form = {"grant_type": "authorization_code", "code": code, "redirect_uri": config.redirect_uri,
            "client_id": config.client_id, "code_verifier": saved["verifier"]}  # fmt: skip
    if config.client_secret:
        form["client_secret"] = config.client_secret
    response = client.post(meta["token_endpoint"], data=form, timeout=15)
    if response.status_code != 200:
        raise OIDCError("The identity provider refused the sign-in.", status=401)
    id_token = response.json().get("id_token")
    if not id_token:
        raise OIDCError("The identity provider sent no ID token.", status=502)
    keys = jwks_client or jwt.PyJWKClient(meta["jwks_uri"])
    try:
        key = keys.get_signing_key_from_jwt(id_token).key
        claims = jwt.decode(id_token, key, algorithms=["RS256", "ES256", "PS256", "EdDSA"],
                            audience=config.client_id, issuer=meta["issuer"])  # fmt: skip
    except jwt.InvalidTokenError as e:
        raise OIDCError(f"The ID token is not valid: {e}", status=401) from e
    if not secrets.compare_digest(str(claims.get("nonce", "")), str(saved.get("nonce"))):
        raise OIDCError("The ID token was not issued for this sign-in.", status=401)
    return dict(claims)


def username_of(claims: Dict[str, Any]) -> str:
    """A DUCTA user name from the claims: ``preferred_username``, else the e-mail's local
    part, made to fit the user-name rule."""
    raw = str(
        claims.get("preferred_username")
        or str(claims.get("email", "")).split("@")[0]
        or claims["sub"]
    )
    name = re.sub(r"[^a-z0-9_.-]", "-", raw.strip().lower())
    if not name or not name[0].isalpha():
        name = f"u-{name}"
    return (
        name[:32].rstrip("-.") or f"u-{hashlib.sha256(str(claims['sub']).encode()).hexdigest()[:8]}"
    )


def roles_of(config: OIDCConfig, claims: Dict[str, Any]) -> Optional[List[str]]:
    """Roles from the provider's groups (None: no mapping configured or no group matched)."""
    if not config.role_claim or not config.role_map:
        return None
    groups = claims.get(config.role_claim) or []
    groups = [groups] if isinstance(groups, str) else list(groups)
    roles = [config.role_map[g] for g in groups if g in config.role_map]
    return sorted(set(roles)) or None
