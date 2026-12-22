"""SSO with OpenID Connect: PKCE, a verified ID token, and accounts with the default role."""

from __future__ import annotations

import time
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from ducta_server.server.auth import oidc

META = {"issuer": "https://idp.example", "authorization_endpoint": "https://idp.example/auth",
        "token_endpoint": "https://idp.example/token", "jwks_uri": "https://idp.example/jwks"}  # fmt: skip
CONFIG = oidc.OIDCConfig(issuer="https://idp.example", client_id="ducta", redirect_uri="https://d/cb",
                         role_claim="groups", role_map={"data-admins": "admin"})  # fmt: skip
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class Keys:
    def get_signing_key_from_jwt(self, token):
        return type("K", (), {"key": KEY.public_key()})()


def _provider(nonce, **claims):
    token = jwt.encode({"iss": META["issuer"], "aud": "ducta", "sub": "123", "nonce": nonce,
                        "exp": int(time.time()) + 300, "email": "Ana.Ruiz@corp.example", **claims},
                       KEY, algorithm="RS256")  # fmt: skip

    class Http:
        def post(self, url, data, timeout):
            assert data["code_verifier"] and data["code"] == "the-code"
            return type("R", (), {"status_code": 200, "json": lambda self: {"id_token": token}})()

    return Http()


def _begin():
    begun = oidc.start(CONFIG, "server-secret-0123456789abcdef0123456789", META)
    query = parse_qs(urlparse(begun["url"]).query)
    assert query["code_challenge_method"] == ["S256"] and query["client_id"] == ["ducta"]
    return begun, query["state"][0], query["nonce"][0]


def test_a_verified_id_token_signs_a_person_in():
    begun, state, nonce = _begin()
    claims = oidc.finish(CONFIG, "server-secret-0123456789abcdef0123456789", META, code="the-code", state=state, cookie=begun["cookie"],
                         http=_provider(nonce, groups=["data-admins"]), jwks_client=Keys())  # fmt: skip
    assert oidc.username_of(claims) == "ana.ruiz"
    assert oidc.roles_of(CONFIG, claims) == ["admin"]


@pytest.mark.parametrize("bad", ["state", "nonce", "audience", "cookie"])
def test_a_forged_or_replayed_sign_in_is_refused(bad):
    begun, state, nonce = _begin()
    kwargs = dict(code="the-code", state=state, cookie=begun["cookie"], jwks_client=Keys())
    http = _provider(nonce)
    if bad == "state":
        kwargs["state"] = "other"
    elif bad == "nonce":
        http = _provider("another-nonce")
    elif bad == "audience":
        http = _provider(nonce, aud="someone-else")
    else:
        kwargs["cookie"] = jwt.encode(
            {"state": state}, "not-the-server-key-0123456789abcdef012345", algorithm="HS256"
        )
    with pytest.raises(oidc.OIDCError):
        oidc.finish(CONFIG, "server-secret-0123456789abcdef0123456789", META, http=http, **kwargs)


@pytest.fixture
def app(tmp_path, monkeypatch):
    from ducta_server.server.config import get_settings
    from ducta_server.server.db import engine as engine_module
    from ducta_server.server.db import migrate as migrate_module
    from ducta_server.server.db import session as session_module
    from ducta_server.server.main import create_app

    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'server.db'}")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.setenv("ALLOW_SQLITE_WITH_ACCOUNTS", "true")
    monkeypatch.setenv("JWT_SECRET_KEY", "0123456789abcdef0123456789abcdef0123456789abcdef")
    monkeypatch.setenv("DUCTA_ADMIN_PASSWORD", "S3cure-pass-123!")
    monkeypatch.setenv(
        "DUCTA_SECRETS_KEY",
        __import__("cryptography.fernet", fromlist=["Fernet"]).Fernet.generate_key().decode(),
    )
    monkeypatch.setenv("DUCTA_OIDC_ISSUER", "https://idp.example")
    monkeypatch.setenv("DUCTA_OIDC_CLIENT_ID", "ducta")
    monkeypatch.setenv("DUCTA_OIDC_REDIRECT_URI", "http://testserver/api/auth/oidc/callback")
    monkeypatch.setattr(engine_module, "_engine", None)
    monkeypatch.setattr(session_module, "_session_factory", None)
    monkeypatch.setattr(migrate_module, "_migrations_run", False)
    monkeypatch.setattr(oidc, "discovery", lambda config, http=None: META)
    monkeypatch.setattr(
        oidc,
        "finish",
        lambda *a, **k: {"sub": "9", "preferred_username": "eva", "email": "eva@corp"},
    )
    # This app's user store and auth service must not outlive the test.
    from ducta_server.server.auth import service as service_module
    from ducta_server.server.auth import users as users_module

    monkeypatch.setattr(users_module, "_user_store", None)
    monkeypatch.setattr(service_module, "_auth_service", None)
    get_settings.cache_clear()
    yield create_app()
    get_settings.cache_clear()


def test_the_routes_redirect_and_create_a_member_account(app):
    with TestClient(app, follow_redirects=False) as client:
        config = client.get("/api/auth/config").json()
        assert config["auth_enabled"]
        assert config["sso"] and config["sso_login_url"] == "/api/auth/oidc/login"
        started = client.get("/api/auth/oidc/login")
        assert started.status_code == 302 and started.headers["location"].startswith(
            META["authorization_endpoint"]
        )
        back = client.get("/api/auth/oidc/callback", params={"code": "c", "state": "s"})
        assert back.status_code == 302 and "access_token" in back.headers.get("set-cookie", "")
        me = client.get("/api/auth/me").json()
        assert me["username"] == "eva" and me["roles"] == ["member"]
        refused = client.post("/api/auth/login", json={"username": "eva", "password": "anything"})
        assert refused.status_code == 401  # an SSO account has no password


def test_sso_never_signs_into_a_local_account_or_another_subject(app, monkeypatch):
    """Review 2026-12-12: an IdP user named like a local admin was signed in as that admin."""
    import asyncio

    from ducta_server.server.db.stores.user_store import get_db_user_store

    with TestClient(app, follow_redirects=False) as client:
        store = get_db_user_store()
        asyncio.run(store.create_user("eva", "LongEnough-Passw0rd!", ["admin"], "eva@local"))
        back = client.get("/api/auth/oidc/callback", params={"code": "c", "state": "s"})
        assert back.status_code == 403 and "access_token" not in back.headers.get("set-cookie", "")

        sso = {"sub": "9", "preferred_username": "leo", "email": "leo@corp"}
        monkeypatch.setattr(oidc, "finish", lambda *a, **k: dict(sso))
        assert (
            client.get("/api/auth/oidc/callback", params={"code": "c", "state": "s"}).status_code
            == 302
        )
        client.cookies.clear()
        sso["sub"] = "10"  # another person of the provider, same name
        assert (
            client.get("/api/auth/oidc/callback", params={"code": "c", "state": "s"}).status_code
            == 403
        )
