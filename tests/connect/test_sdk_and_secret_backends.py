"""The connector SDK's conformance check, and credentials kept in external secret managers."""

from __future__ import annotations

import sqlite3

import pytest

from ducta_server.connect import connectors, secrets
from ducta_server.connect.errors import SecretsUnavailable
from ducta_server.connect.sdk import check_conformance
from ducta_server.connect.secrets import backends as secret_backends


@pytest.fixture
def workspace(tmp_path):
    with sqlite3.connect(tmp_path / "shop.db") as conn:
        conn.execute("create table orders (id integer primary key, amount real)")
        conn.executemany("insert into orders values (?, ?)", [(i, i) for i in range(5)])
    (tmp_path / "files").mkdir()
    (tmp_path / "files" / "a.csv").write_text("x,y\n1,2\n3,4\n5,6\n")
    return tmp_path


def test_the_builtin_connectors_conform(workspace):
    assert check_conformance(connectors.get("sqlite"), {"path": "shop.db"}, workspace) == []
    assert (
        check_conformance(connectors.get("folder"), {"location": "files"}, workspace, schema="")
        == []
    )


def test_a_connector_that_ignores_limits_does_not_conform(workspace):
    import pandas as pd

    class Greedy:
        kind = "greedy"

        def test(self):
            return {"ok": True}

        def list_schemas(self):
            return [""]

        def list_tables(self, schema=None):
            return [{"name": "t", "kind": "table"}]

        def preview(self, schema, table, limit=50):
            return {"rows": [{}] * 10, "columns": [{"name": "a", "kind": "text"}]}

        def read_batches(self, schema, table, batch_size=1, limit=None):
            yield pd.DataFrame({"a": range(5)})

        def describe(self, schema, table):
            return {"columns": []}

        def close(self):
            pass

    kind = connectors.ConnectorType(
        "greedy", "Greedy", frozenset({"browse", "preview", "describe"}), lambda c, w: Greedy()
    )
    problems = check_conformance(kind, {}, workspace)
    assert any("more rows than its limit" in p for p in problems)
    assert any("more than one row" in p for p in problems)
    assert any("name the columns" in p for p in problems)


def test_a_reference_is_read_from_vault_and_never_stored(monkeypatch):
    calls = {}

    class Response:
        status_code = 200

        def json(self):
            return {"data": {"data": {"username": "reader", "password": "from-vault"}}}

    def fake_get(url, headers, timeout):
        calls["url"], calls["token"] = url, headers["X-Vault-Token"]
        return Response()

    monkeypatch.setenv("VAULT_ADDR", "https://vault.corp:8200")
    monkeypatch.setenv("VAULT_TOKEN", "s.token")
    monkeypatch.setattr("httpx.get", fake_get)
    stored = secret_backends.reference("vault", "secret/data/erp")
    assert stored == "ref:vault:secret/data/erp" and "from-vault" not in stored
    assert secrets.decrypt(stored) == {"username": "reader", "password": "from-vault"}
    assert calls == {"url": "https://vault.corp:8200/v1/secret/data/erp", "token": "s.token"}
    assert secrets.rotate(stored) == stored  # nothing to re-encrypt


def test_unknown_or_unconfigured_backends_say_so(monkeypatch):
    monkeypatch.delenv("VAULT_ADDR", raising=False)
    with pytest.raises(SecretsUnavailable, match="VAULT_ADDR"):
        secrets.decrypt("ref:vault:secret/data/x")
    with pytest.raises(SecretsUnavailable, match="Unknown secret backend"):
        secret_backends.reference("keepass", "x")
    with pytest.raises(SecretsUnavailable, match="boto3"):
        secrets.decrypt("ref:aws:prod/erp")


def test_who_may_point_a_credential_at_a_secret_store(monkeypatch):
    """Review 2026-12-12: anyone who could add a connection read any secret the server's
    identity reaches (``ref:aws:prod/db-admin``)."""
    from ducta_server.connect.errors import ConnectError

    monkeypatch.delenv("DUCTA_SECRET_REFERENCES", raising=False)
    secret_backends.allowed("aws", "prod/db-admin", may_manage=True)  # an administrator
    with pytest.raises(ConnectError) as refused:
        secret_backends.allowed("aws", "prod/db-admin", may_manage=False)
    assert refused.value.status == 403
    monkeypatch.setenv("DUCTA_SECRET_REFERENCES", "vault:secret/data/ducta/, aws:ducta/")
    secret_backends.allowed("vault", "secret/data/ducta/erp", may_manage=False)
    for backend, locator in [("aws", "prod/db-admin"), ("vault", "secret/data/ducta/../root")]:
        with pytest.raises(ConnectError):
            secret_backends.allowed(backend, locator, may_manage=True)
