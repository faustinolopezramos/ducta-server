"""CONNECT databases (SQLite here; PostgreSQL in test_postgres.py) and credentials."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest

from ducta_server.connect import secrets
from ducta_server.connect.errors import ConnectError, SecretsUnavailable


@pytest.fixture
def key(monkeypatch):
    from cryptography.fernet import Fernet

    value = Fernet.generate_key().decode()
    monkeypatch.setenv(secrets.KEY_ENV, value)
    return value


def test_credentials_round_trip_and_are_not_stored_in_clear(key):
    token = secrets.encrypt({"password": "S3cret-pass"})
    assert "S3cret" not in token
    assert secrets.decrypt(token) == {"password": "S3cret-pass"}


def test_another_key_cannot_read_them(key, monkeypatch):
    from cryptography.fernet import Fernet

    token = secrets.encrypt({"password": "x"})
    monkeypatch.setenv(secrets.KEY_ENV, Fernet.generate_key().decode())
    with pytest.raises(SecretsUnavailable, match="enter them again"):
        secrets.decrypt(token)


def test_without_a_key_nothing_is_stored(monkeypatch):
    monkeypatch.delenv(secrets.KEY_ENV, raising=False)
    with pytest.raises(SecretsUnavailable, match=secrets.KEY_ENV):
        secrets.encrypt({"password": "x"}, allow_keychain=False)
    monkeypatch.setattr("ducta_server.ai.secrets.keychain_available", lambda: False)
    with pytest.raises(SecretsUnavailable):
        secrets.encrypt({"password": "x"}, allow_keychain=True)


def test_a_malformed_key_is_explained(monkeypatch):
    monkeypatch.setenv(secrets.KEY_ENV, "not-a-key")
    with pytest.raises(SecretsUnavailable, match="not a valid key"):
        secrets.encrypt({"password": "x"})


# ── where CONNECT may connect ───────────────────────────────────────────────
