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

``/api/auth``: whether the server asks for credentials and offers SSO, signing in with a
password or through OpenID Connect, the signed-in person (``/me``: roles and permissions,
which the web app uses to hide what they cannot do), refresh, sign-out, and their quotas.
"""

from __future__ import annotations

from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ducta_server.server.auth.service import AuthService, get_auth_service
from ducta_server.server.auth.users import UserStore, get_user_store
from ducta_server.server.config import Settings, get_settings
from ducta_server.server.dependencies import CurrentUserDep
from ducta_server.server.exceptions import ExpiredTokenError, InvalidTokenError
from ducta_server.server.models.auth import LoginRequest, TokenResponse, User

AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
UserStoreDep = Annotated[UserStore, Depends(get_user_store)]
SettingsDependency = Annotated[Settings, Depends(get_settings)]

router = APIRouter(prefix="/auth", tags=["Auth"])


def _build_token_response(user: User, auth_svc: AuthService) -> TokenResponse:
    return TokenResponse(
        access_token=auth_svc.create_access_token(user.id, user.username, user.roles),
        expires_in=auth_svc.access_token_lifetime_seconds,
        user=user,
    )


def _is_tls_request(request: Request) -> bool:
    """True if *this* request actually arrived over TLS.

    `settings.environment == "production"` doesn't reflect whether this
    particular connection is HTTPS — a production server sitting behind a
    plain-HTTP internal load balancer (mid-migration, misconfigured, or an
    intentionally internal-only deployment) would still mark the cookie
    Secure, and a real browser silently drops a Secure cookie set over plain
    HTTP — logins would appear to "not persist" with no visible error.
    """
    if request.url.scheme == "https":
        return True
    # Trust X-Forwarded-Proto only from a loopback/private immediate peer —
    # same trust model as RateLimitMiddleware._get_client_key's handling of
    # X-Forwarded-For, so the header can't be spoofed by a direct client.
    import ipaddress

    client_host = request.client.host if request.client else None
    forwarded_proto = request.headers.get("x-forwarded-proto", "")
    if client_host and forwarded_proto:
        try:
            addr = ipaddress.ip_address(client_host)
            if (addr.is_private or addr.is_loopback) and (
                forwarded_proto.split(",")[0].strip().lower() == "https"
            ):
                return True
        except ValueError:
            pass
    return False


def _set_token_cookie(
    request: Request, response: Response, token_response: TokenResponse, settings: Settings
) -> None:
    response.set_cookie(
        key="access_token",
        value=token_response.access_token,
        max_age=token_response.expires_in,
        httponly=True,
        secure=_is_tls_request(request),
        samesite="lax",
        path="/api",
    )


def _clear_token_cookie(response: Response) -> None:
    response.delete_cookie(key="access_token", path="/api")


def _extract_token(request: Request) -> Optional[str]:
    auth_header = request.headers.get("authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[7:]
    return request.cookies.get("access_token")


class AuthConfigResponse(BaseModel):
    auth_enabled: bool = Field(description="False when the server runs without authentication")
    sso: bool = Field(
        default=False, description="Whether sign-in with the company's provider is set up"
    )
    sso_login_url: Optional[str] = Field(
        default=None, description="Where the SSO button sends the browser"
    )


@router.get("/config")
async def get_auth_config(settings: SettingsDependency) -> AuthConfigResponse:
    """Whether this server asks for credentials, and whether SSO is set up. Public: the
    login page needs it."""
    from ducta_server.server.auth.oidc import OIDCConfig

    sso = settings.auth_enabled and OIDCConfig.from_env() is not None
    return AuthConfigResponse(
        auth_enabled=settings.auth_enabled, sso=sso,
        sso_login_url="/api/auth/oidc/login" if sso else None,
    )  # fmt: skip


@router.get("/quotas", summary="What I used in the last 24 hours, and my limits")
async def my_quotas(current_user: CurrentUserDep) -> dict:
    from ducta_server.server.services import quotas

    return await quotas.report(current_user)


@router.get(
    "/oidc/login", include_in_schema=True, summary="Start signing in with SSO (OpenID Connect)"
)
async def oidc_login(
    request: Request, settings: SettingsDependency, auth_svc: AuthServiceDep
) -> Response:
    import asyncio

    from fastapi.responses import RedirectResponse

    from ducta_server.server.auth.oidc import (
        STATE_COOKIE,
        STATE_TTL_SECONDS,
        OIDCConfig,
        OIDCError,
        discovery,
        start,
    )

    config = OIDCConfig.from_env()
    if config is None:
        raise HTTPException(status_code=404, detail="SSO is not set up on this server")
    try:
        meta = await asyncio.to_thread(discovery, config)
    except (OIDCError, Exception) as e:  # noqa: BLE001 — the provider is unreachable or wrong
        raise HTTPException(
            status_code=502, detail=f"The identity provider cannot be reached: {e}"
        ) from e
    begun = start(config, auth_svc._secret, meta)  # noqa: SLF001 — the server's own signing key
    response = RedirectResponse(begun["url"], status_code=302)
    response.set_cookie(STATE_COOKIE, begun["cookie"], max_age=STATE_TTL_SECONDS, httponly=True,
                        secure=_is_tls_request(request), samesite="lax", path="/api/auth/oidc")  # fmt: skip
    return response


@router.get("/oidc/callback", summary="Where the identity provider sends the browser back")
async def oidc_callback(
    request: Request, auth_svc: AuthServiceDep, settings: SettingsDependency,
    code: str = "", state: str = "",
) -> Response:  # fmt: skip
    import asyncio

    from fastapi.responses import RedirectResponse

    from ducta_server.server.auth.oidc import (
        STATE_COOKIE,
        OIDCConfig,
        OIDCError,
        discovery,
        finish,
        roles_of,
        username_of,
    )

    # fmt: skip
    from ducta_server.server.db.stores.user_store import UserAdminError, get_db_user_store

    config = OIDCConfig.from_env()
    if config is None:
        raise HTTPException(status_code=404, detail="SSO is not set up on this server")
    try:
        meta = await asyncio.to_thread(discovery, config)
        claims = await asyncio.to_thread(
            lambda: finish(
                config,
                auth_svc._secret,
                meta,
                code=code,
                state=state,  # noqa: SLF001
                cookie=request.cookies.get(STATE_COOKIE),
            )  # fmt: skip
        )
        user = await get_db_user_store().sign_in_sso(
            username_of(claims),
            claims.get("email"),
            roles_of(config, claims),
            config.default_role,
            subject=f"{claims.get('iss') or meta.get('issuer')}|{claims['sub']}",
        )
    except OIDCError as e:
        raise HTTPException(status_code=e.status, detail=e.message) from e
    except UserAdminError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    response = RedirectResponse("/", status_code=302)
    _set_token_cookie(request, response, _build_token_response(user, auth_svc), settings)
    response.delete_cookie(STATE_COOKIE, path="/api/auth/oidc")
    return response


@router.post("/login")
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    auth_svc: AuthServiceDep,
    store: UserStoreDep,
    settings: SettingsDependency,
) -> TokenResponse:
    from ducta_server.server.auth.throttle import get_login_throttle
    from ducta_server.server.middleware.rate_limit import RateLimitMiddleware

    throttle = get_login_throttle()
    client = RateLimitMiddleware._get_client_key(request)
    wait = throttle.retry_after(client, body.username)
    if wait:
        # Before bcrypt: a locked-out guess costs the server nothing.
        raise HTTPException(
            status_code=429,
            detail=f"Too many failed logins. Try again in {wait} seconds.",
            headers={"Retry-After": str(wait)},
        )
    user = await store.authenticate(body.username, body.password)
    if user is None:
        throttle.record_failure(client, body.username)
        raise HTTPException(status_code=401, detail="Invalid username or password")
    throttle.record_success(client, body.username)
    token_response = _build_token_response(user, auth_svc)
    _set_token_cookie(request, response, token_response, settings)
    return token_response


@router.get("/me")
async def get_me(current_user: CurrentUserDep) -> User:
    return current_user


@router.post("/logout", status_code=204, response_model=None)
async def logout(request: Request, response: Response, auth_svc: AuthServiceDep) -> None:
    # Clearing the cookie only stops *this browser* from sending the token —
    # a captured/leaked token (or one still held by another client/tab) kept
    # working for its full lifetime regardless of logout. Revoke it by jti.
    token = _extract_token(request)
    if token:
        try:
            payload = auth_svc.decode_access_token(token)
            jti = payload.get("jti", "")
            exp = payload.get("exp")
            if jti and exp:
                from datetime import datetime, timezone

                auth_svc.revoke_token(jti, datetime.fromtimestamp(exp, tz=timezone.utc))
        except (ExpiredTokenError, InvalidTokenError):
            pass  # already invalid/expired — nothing to revoke
    _clear_token_cookie(response)


class RefreshRequest(BaseModel):
    refreshToken: Optional[str] = Field(default=None, description="Ignored (forward-compat)")


@router.post("/refresh")
async def refresh_token(
    body: RefreshRequest,
    request: Request,
    response: Response,
    auth_svc: AuthServiceDep,
    store: UserStoreDep,
    settings: SettingsDependency,
) -> TokenResponse:
    if not settings.auth_enabled:
        # Authentication is off (local use): every request already acts as the
        # dev admin, so the web app gets a session without a login page that
        # asked for credentials nobody had been told. No cookie: the server
        # ignores tokens in this mode, and the next reload asks again.
        from ducta_server.server.dependencies import _dev_admin_user

        return _build_token_response(_dev_admin_user(), auth_svc)
    token = _extract_token(request)
    if not token:
        raise HTTPException(
            status_code=401,
            detail="No active session found. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = auth_svc.decode_access_token(token)
    except ExpiredTokenError as exc:
        raise HTTPException(
            status_code=401,
            detail="Session expired. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid session token. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = await store.get_by_id(payload["sub"])
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=401,
            detail="User not found or inactive.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Rotate: the presented token must stop working once its replacement is
    # issued, otherwise every refresh leaves one more live token behind.
    old_jti, old_exp = payload.get("jti", ""), payload.get("exp")
    if old_jti and old_exp:
        from datetime import datetime, timezone

        auth_svc.revoke_token(old_jti, datetime.fromtimestamp(old_exp, tz=timezone.utc))
    token_response = _build_token_response(user, auth_svc)
    _set_token_cookie(request, response, token_response, settings)
    return token_response
