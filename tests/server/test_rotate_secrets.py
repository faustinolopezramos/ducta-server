"""``ducta-server server rotate-secrets``: database credentials move to a new key."""

from __future__ import annotations

import asyncio
import sqlite3

import pytest
from cryptography.fernet import Fernet

from ducta_server.cli import main as cli_main
from ducta_server.connect import secrets
from ducta_server.connect.errors import SecretsUnavailable
from ducta_server.server.config import get_settings
from ducta_server.server.db import engine as db_engine
from ducta_server.server.db import session as db_session
from ducta_server.server.db.migrate import run_migrations
from ducta_server.server.db.stores.source_store import SourceStore


def test_several_keys_encrypt_with_the_first_and_read_with_any(monkeypatch):
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    monkeypatch.setenv(secrets.KEY_ENV, old)
    token = secrets.encrypt({"password": "p"})
    monkeypatch.setenv(secrets.KEY_ENV, f"{new}, {old}")
    assert secrets.decrypt(token) == {"password": "p"}
    rotated = secrets.rotate(token)
    monkeypatch.setenv(secrets.KEY_ENV, new)
    assert secrets.decrypt(rotated) == {"password": "p"}
    with pytest.raises(SecretsUnavailable):
        secrets.decrypt(token)


@pytest.fixture
def database(tmp_path, monkeypatch):
    path = tmp_path / "server.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{path}")
    get_settings.cache_clear()
    for module, name in ((db_engine, "_engine"), (db_session, "_session_factory")):
        monkeypatch.setattr(module, name, None, raising=False)
    monkeypatch.setattr("ducta_server.server.db.migrate._migrations_run", False, raising=False)
    yield path
    get_settings.cache_clear()


def _create(slug: str, secret: str) -> None:
    async def work() -> None:
        engine = db_engine.get_engine()
        await run_migrations(engine)
        await SourceStore().create(
            "proj", name=slug, slug=slug, kind="postgresql", description=None,
            owner_id=None, owner_name=None, secret=secret,
        )  # fmt: skip
        await engine.dispose()

    asyncio.run(work())
    db_engine._engine = None
    db_session._session_factory = None


def test_the_command_rotates_every_credential_and_names_the_unreadable(database, monkeypatch):
    old, new, lost = (Fernet.generate_key().decode() for _ in range(3))
    monkeypatch.setenv(secrets.KEY_ENV, old)
    _create("prod", secrets.encrypt({"password": "p"}))
    monkeypatch.setenv(secrets.KEY_ENV, lost)
    _create("gone", secrets.encrypt({"password": "q"}))

    monkeypatch.setenv(secrets.KEY_ENV, f"{new},{old}")
    assert cli_main(["server", "rotate-secrets"]) == 2  # "gone" is read by no key

    monkeypatch.setenv(secrets.KEY_ENV, new)
    rows = dict(sqlite3.connect(database).execute("SELECT slug, secret FROM sources"))
    assert secrets.decrypt(rows["prod"]) == {"password": "p"}
    with pytest.raises(SecretsUnavailable):
        secrets.decrypt(rows["gone"])


def test_the_command_needs_the_keys(monkeypatch, capsys):
    monkeypatch.delenv(secrets.KEY_ENV, raising=False)
    assert cli_main(["server", "rotate-secrets"]) == 2
    assert secrets.KEY_ENV in capsys.readouterr().err
