"""CONNECT databases (SQLite here; PostgreSQL in test_postgres.py) and credentials."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest
from ducta.gate.gateway.source_errors import LandError

from ducta_server.connect.database import DatabaseConnector as Connector
from ducta_server.connect.database import DatabaseSpec
from ducta_server.connect.database import check_database as check_spec


@pytest.fixture
def sqlite_db(tmp_path: Path) -> Path:
    path = tmp_path / "shop.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE orders (id INTEGER, customer TEXT, amount REAL, day DATE)")
        conn.executemany(
            "INSERT INTO orders VALUES (?, ?, ?, ?)",
            [(i, f"c{i}", i * 1.5, "2026-01-0%d" % (i % 9 + 1)) for i in range(1, 121)],
        )
        conn.execute("CREATE VIEW big_orders AS SELECT * FROM orders WHERE amount > 100")
    return path


def _sqlite(tmp_path: Path, name: str = "shop.db") -> Connector:
    return Connector(check_spec(DatabaseSpec(kind="sqlite", path=name), tmp_path))


def test_a_sqlite_database_lists_its_tables_and_previews_rows(tmp_path, sqlite_db):
    connector = _sqlite(tmp_path)
    assert connector.test()["ok"]
    assert connector.list_tables() == [
        {"name": "orders", "kind": "table"},
        {"name": "big_orders", "kind": "view"},
    ]
    preview = connector.preview(None, "orders", limit=5)
    assert len(preview["rows"]) == 5 and preview["total_rows"] == 120
    assert [c["kind"] for c in preview["columns"]] == ["integer", "text", "decimal", "date"]
    batches = list(connector.read_batches(None, "orders", batch_size=50))
    assert [len(b) for b in batches] == [50, 50, 20]


def test_it_never_writes(tmp_path, sqlite_db):
    from sqlalchemy import text

    connector = _sqlite(tmp_path)
    with pytest.raises(Exception, match="readonly|read-only|read only"):  # noqa: B017 — the driver's own error
        with connector.engine().begin() as conn:
            conn.execute(text("DELETE FROM orders"))
    with sqlite3.connect(sqlite_db) as conn:
        assert conn.execute("SELECT count(*) FROM orders").fetchone()[0] == 120


def test_a_table_the_database_does_not_list_is_refused(tmp_path, sqlite_db):
    with pytest.raises(LandError, match="no table"):
        _sqlite(tmp_path).preview(None, "orders; DROP TABLE orders", limit=5)


def test_a_sqlite_file_outside_the_workspace_or_not_sqlite_is_refused(tmp_path, sqlite_db):
    inside = tmp_path / "ws"
    inside.mkdir()
    with pytest.raises(LandError, match="inside the workspace"):
        check_spec(DatabaseSpec(kind="sqlite", path="../shop.db"), inside)
    (tmp_path / "fake.db").write_text("not a database")
    with pytest.raises(LandError, match="not a SQLite"):
        check_spec(DatabaseSpec(kind="sqlite", path="fake.db"), tmp_path)


@pytest.mark.parametrize("host", ["169.254.169.254", "metadata.google.internal", "fe80::1"])
def test_a_cloud_metadata_address_is_refused(tmp_path, host):
    spec = DatabaseSpec(kind="postgresql", host=host, database="d", username="u", password="p")
    with pytest.raises(LandError, match="metadata|Invalid host"):
        check_spec(spec, tmp_path)


def test_a_host_with_parameters_is_refused(tmp_path):
    spec = DatabaseSpec(kind="postgresql", host="db?sslmode=disable", database="d", username="u")
    with pytest.raises(LandError, match="host"):
        check_spec(spec, tmp_path)


def test_a_missing_driver_says_what_to_install(tmp_path, monkeypatch):
    import importlib.util

    real = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util, "find_spec", lambda n, *a: None if n == "pymysql" else real(n, *a)
    )
    spec = DatabaseSpec(kind="mysql", host="db.local", database="d", username="u")
    with pytest.raises(LandError, match=r"ducta\[mysql\]"):
        check_spec(spec, tmp_path)


def test_the_password_never_reaches_a_message(tmp_path):
    spec = DatabaseSpec(kind="postgresql", host="127.0.0.1", port=1, database="d",
                        username="u", password="S3cret-pass")  # fmt: skip
    connector = Connector(check_spec(spec, tmp_path))
    error = connector._failed(RuntimeError("login failed for S3cret-pass at host"))
    assert "S3cret-pass" not in error.message and "***" in error.message
    assert "S3cret-pass" not in repr(spec) and "password" not in spec.public()


# ── credentials ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "host",
    ["fd00:ec2::254", "100.100.100.200", "192.0.0.192", "::ffff:169.254.169.254",
     "::ffff:a9fe:a9fe", "2852039166", "METADATA.GOOGLE.INTERNAL."],
)  # fmt: skip
def test_every_known_metadata_address_is_refused(tmp_path, host):
    from ducta.gate.gateway.netguard import is_metadata_host, reaches_metadata

    assert reaches_metadata(host)
    if ":" in host or not host.isdigit():
        assert is_metadata_host(host) or host == "2852039166"
    spec = DatabaseSpec(kind="postgresql", host=host, database="d", username="u")
    with pytest.raises(LandError, match="metadata|Invalid host"):
        check_spec(spec, tmp_path)


def test_a_name_is_resolved_once_and_the_checked_address_is_used(tmp_path, monkeypatch):
    """DNS rebinding: a name that answers a safe address when it is checked and a metadata
    address afterwards never reaches the metadata service."""
    answers = iter([["203.0.113.7"], ["169.254.169.254"]])
    monkeypatch.setattr(
        "ducta.gate.gateway.netguard.resolved_addresses", lambda host: next(answers)
    )
    spec = check_spec(
        DatabaseSpec(kind="postgresql", host="rebind.example", database="d", username="u",
                     password="p"),
        tmp_path,
    )  # fmt: skip
    assert spec.address == "203.0.113.7"
    assert "address" not in spec.public() and "203.0.113.7" not in repr(spec)

    built = {}
    monkeypatch.setattr(
        "sqlalchemy.create_engine", lambda url, **kw: built.update(url=url, **kw) or object()
    )
    Connector(spec).engine()
    # PostgreSQL: the name stays the host (TLS verifies it); libpq connects to hostaddr.
    assert built["url"].host == "rebind.example"
    assert built["connect_args"]["hostaddr"] == "203.0.113.7"

    # MySQL and SQL Server have no hostaddr: they connect to the checked address itself.
    monkeypatch.setattr("sqlalchemy.event.listens_for", lambda *a: (lambda f: f))
    mysql = DatabaseSpec(kind="mysql", host="rebind.example", database="d", username="u",
                         address="203.0.113.8")  # fmt: skip
    Connector(mysql).engine()
    assert built["url"].host == "203.0.113.8"


def test_a_name_that_resolves_to_a_metadata_address_or_nothing_is_refused(tmp_path, monkeypatch):
    spec = DatabaseSpec(kind="postgresql", host="evil.example", database="d", username="u")
    monkeypatch.setattr(
        "ducta.gate.gateway.netguard.resolved_addresses", lambda h: ["fd00:ec2::254"]
    )
    with pytest.raises(LandError, match="metadata"):
        check_spec(spec, tmp_path)
    monkeypatch.setattr("ducta.gate.gateway.netguard.resolved_addresses", lambda h: [])
    with pytest.raises(LandError, match="does not resolve"):
        check_spec(spec, tmp_path)


def test_private_networks_can_be_denied(tmp_path, monkeypatch):
    from ducta.gate.gateway.netguard import PRIVATE_NETWORKS_ENV

    spec = DatabaseSpec(kind="postgresql", host="127.0.0.1", database="d", username="u")
    assert check_spec(spec, tmp_path).address == "127.0.0.1"  # allowed by default
    monkeypatch.setenv(PRIVATE_NETWORKS_ENV, "deny")
    for host in ("127.0.0.1", "10.1.2.3", "192.168.1.10", "localhost"):
        with pytest.raises(LandError, match="private network"):
            check_spec(DatabaseSpec(kind="postgresql", host=host, database="d", username="u"),
                       tmp_path)  # fmt: skip
    # A name answering a unique-local IPv6 address is private too.
    monkeypatch.setattr("ducta.gate.gateway.netguard.resolved_addresses", lambda h: ["fd12::1"])
    with pytest.raises(LandError, match="private network"):
        check_spec(DatabaseSpec(kind="postgresql", host="db.corp", database="d", username="u"),
                   tmp_path)  # fmt: skip
    monkeypatch.undo()
    monkeypatch.setenv(PRIVATE_NETWORKS_ENV, "deny")
    public = DatabaseSpec(kind="postgresql", host="8.8.8.8", database="d", username="u")
    assert check_spec(public, tmp_path).address == "8.8.8.8"  # a literal: nothing resolved


@pytest.fixture
def shop(tmp_path: Path) -> Connector:
    path = tmp_path / "shop.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute(
            "CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER "
            "REFERENCES customers(id), amount REAL)"
        )
        conn.executemany("INSERT INTO customers VALUES (?, ?)", [(i, f"c{i}") for i in range(20)])
        conn.executemany(
            "INSERT INTO orders VALUES (?, ?, ?)", [(i, i % 20, i * 1.5) for i in range(500)]
        )
    connector = Connector(check_spec(DatabaseSpec(kind="sqlite", path="shop.db"), tmp_path))
    yield connector
    connector.close()


# ── declared keys ───────────────────────────────────────────────────────────


def test_describe_returns_the_keys_the_database_declares(shop):
    orders = shop.describe(None, "orders")
    assert orders["primary_key"] == ["id"]
    assert orders["foreign_keys"] == [
        {"columns": ["customer_id"],
         "references": {"schema": None, "table": "customers", "columns": ["id"]}}
    ]  # fmt: skip
    assert [c["name"] for c in orders["columns"]] == ["id", "customer_id", "amount"]
    assert orders["comment"] is None
    with pytest.raises(LandError):
        shop.describe(None, "nope")


def test_read_batches_stops_at_the_limit(shop):
    frames = list(shop.read_batches(None, "orders", batch_size=40, limit=100))
    assert sum(len(f) for f in frames) == 100


# ── Databricks (Unity Catalog through a SQL warehouse) ──────────────────────


def test_a_databricks_spec_needs_a_warehouse_a_catalog_and_a_token(tmp_path, monkeypatch):
    import importlib.util

    real = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name, *a: object() if name == "databricks.sqlalchemy" else real(name, *a),
    )
    monkeypatch.setattr("ducta.gate.gateway.netguard.resolved_addresses", lambda h: ["52.1.2.3"])
    good = dict(kind="databricks", host="adb-123.4.azuredatabricks.net", http_path="/sql/1.0/warehouses/abc123",
                catalog="main", password="dapiXYZ")  # fmt: skip
    spec = check_spec(DatabaseSpec(**good), tmp_path)
    assert (spec.username, spec.port) == ("token", 443)
    for bad, message in ((dict(http_path="/x"), "HTTP path"), (dict(catalog="1bad"), "catalog"),
                         (dict(password=None), "token")):  # fmt: skip
        with pytest.raises(LandError, match=message):
            check_spec(DatabaseSpec(**{**good, **bad}), tmp_path)
    built = {}
    monkeypatch.setattr(
        "sqlalchemy.create_engine", lambda url, **kw: built.update(url=url) or object()
    )
    Connector(spec).engine()
    assert built["url"].drivername == "databricks" and built["url"].query["catalog"] == "main"
    assert built["url"].host == "adb-123.4.azuredatabricks.net"
