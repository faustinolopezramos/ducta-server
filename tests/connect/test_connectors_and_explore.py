"""DatabaseConnector registry, declared keys, explore-before-import, declared relationships
(ADR 0003 §6 and §8)."""

from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path

import pytest

from ducta_server.connect import connectors, explore
from ducta_server.connect.database import DatabaseConnector, DatabaseSpec, check_database
from ducta_server.connect.errors import ConnectError
from ducta_server.understand import discovery


@pytest.fixture
def shop(tmp_path: Path) -> DatabaseConnector:
    path = tmp_path / "shop.db"
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute(
            "CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER "
            "REFERENCES customers(id), amount REAL)"
        )
        conn.executemany("INSERT INTO customers VALUES (?, ?)", [(i, f"c{i}") for i in range(20)])
        conn.executemany(
            "INSERT INTO orders VALUES (?, ?, ?)", [(i, i % 20, i * 1.5) for i in range(500)]
        )
    connector = DatabaseConnector(
        check_database(DatabaseSpec(kind="sqlite", path="shop.db"), tmp_path)
    )
    yield connector
    connector.close()


# ── registry ────────────────────────────────────────────────────────────────


def test_the_four_databases_are_built_in_and_open_through_the_registry(tmp_path, shop):
    kinds = {t["kind"]: t for t in connectors.describe_types()}
    assert set(kinds) >= {"postgresql", "sqlite", "mysql", "sqlserver"}
    assert "declared_keys" in kinds["sqlite"]["capabilities"]
    assert kinds["postgresql"]["secret_fields"] == ["password"]
    opened = connectors.open_connector("sqlite", {"path": "shop.db", "address": "x"}, tmp_path)
    try:
        assert isinstance(opened, connectors.SourceConnector)
        assert opened.list_tables() == [
            {"name": "customers", "kind": "table"},
            {"name": "orders", "kind": "table"},
        ]
    finally:
        opened.close()


def test_an_unknown_kind_is_refused_by_name():
    with pytest.raises(ConnectError, match="No connector for 'oracle'"):
        connectors.get("oracle")


def test_a_bad_connector_type_is_refused():
    def open_(config, workspace):  # pragma: no cover - never opened
        raise AssertionError

    with pytest.raises(ConnectError, match="unknown capabilities"):
        connectors.check_type(connectors.ConnectorType("x", "X", frozenset({"write"}), open_))
    with pytest.raises(ConnectError, match="lower-case"):
        connectors.check_type(connectors.ConnectorType("Bad Kind", "X", frozenset(), open_))
    with pytest.raises(ConnectError, match="must name a ConnectorType"):
        connectors.check_type(object())


def test_entry_points_add_connectors_but_never_replace_a_builtin(monkeypatch):
    def open_(config, workspace):  # pragma: no cover - never opened
        raise AssertionError

    good = connectors.ConnectorType("acme", "Acme", frozenset({"browse"}), open_)
    fake = connectors.ConnectorType("sqlite", "Fake SQLite", frozenset(), open_)

    class EP:
        def __init__(self, name, value, item):
            self.name, self.value, self._item = name, value, item
            self.dist = None

        def load(self):
            if isinstance(self._item, Exception):
                raise self._item
            return self._item

    eps = [
        EP("acme", "acme:T", good),
        EP("fake", "fake:T", fake),
        EP("broken", "b:T", ImportError("x")),
    ]
    monkeypatch.setattr("importlib.metadata.entry_points", lambda group: eps)
    try:
        types = connectors.registry(reload=True)
        assert types["acme"].origin == "acme:T"
        assert types["sqlite"].label == "SQLite"  # the built-in stays
    finally:
        monkeypatch.undo()
        connectors.registry(reload=True)


# ── explore before import ───────────────────────────────────────────────────


def test_a_table_is_explored_on_a_sample_and_cached(tmp_path, shop):
    first = explore.explore_table(tmp_path, shop, "src1", None, "orders", rows=120)
    assert first["on_sample"] and not first["cached"]
    assert first["sample"]["rows"] == 120 and first["sample"]["stopped_by"] == "rows"
    assert first["profile"]["row_count"] == 120
    assert first["declared"]["primary_key"] == ["id"]
    names = [c["name"] for c in first["profile"]["columns"]]
    assert names == ["id", "customer_id", "amount"]

    again = explore.explore_table(tmp_path, shop, "src1", None, "orders", rows=120)
    assert again["cached"] and again["sample"] == first["sample"]
    fresh = explore.explore_table(tmp_path, shop, "src1", None, "orders", rows=120, refresh=True)
    assert not fresh["cached"]
    # Another size is another sample.
    assert (
        explore.explore_table(tmp_path, shop, "src1", None, "orders", rows=10)["sample"]["rows"]
        == 10
    )
    # Never a catalog dataset: it lives in the project's cache only.
    assert (tmp_path / explore.CACHE_DIR).is_dir()


def test_a_small_table_is_read_whole_and_the_byte_cap_stops_a_big_read(tmp_path, shop, monkeypatch):
    monkeypatch.setattr(explore, "_BATCH", 50)
    whole = explore.explore_table(tmp_path, shop, "s", None, "customers", rows=1000)
    assert whole["sample"]["rows"] == 20 and whole["sample"]["stopped_by"] is None
    capped = explore.write_sample(
        shop, None, "orders", tmp_path / "x.parquet", rows=500, max_bytes=1
    )
    assert capped["stopped_by"] == "bytes" and 0 < capped["rows"] < 500


def test_expired_samples_are_purged(tmp_path, shop):
    explore.explore_table(tmp_path, shop, "s", None, "orders", rows=5)
    (entry,) = list((tmp_path / explore.CACHE_DIR).iterdir())
    old = time.time() - explore.CACHE_TTL_SECONDS - 10
    os.utime(entry, (old, old))
    assert explore.purge_expired(tmp_path) == 1
    assert not entry.exists()


# ── declared relationships in discovery ─────────────────────────────────────


SOURCES = [
    {
        "details": {
            "tables": [
                {"dataset": "sources.shop.orders", "schema": None, "table": "orders",
                 "keys": {"primary_key": ["id"], "foreign_keys": [
                     {"columns": ["customer_id"],
                      "references": {"schema": None, "table": "customers", "columns": ["id"]}},
                     {"columns": ["store_id"],
                      "references": {"schema": None, "table": "stores", "columns": ["id"]}},
                 ]}},
                {"dataset": "sources.shop.customers", "schema": None, "table": "customers",
                 "keys": {"primary_key": ["id"], "foreign_keys": []}},
            ]
        }
    },
    {"details": {}},  # a file source: nothing declared
]  # fmt: skip


def test_declared_keys_become_relationships_only_between_imported_tables():
    found = discovery.declared_from_sources(SOURCES)
    (rel,) = found["relationships"]  # 'stores' was not imported: no relationship
    assert rel["from_dataset"] == "sources.shop.orders" and rel["from_column"] == "customer_id"
    assert rel["to_dataset"] == "sources.shop.customers" and rel["to_column"] == "id"
    assert rel["confidence"] == 1.0 and rel["declared"]
    assert "declared by the database" in rel["evidence"][0]
    assert found["keys"]["sources.shop.orders"][0]["columns"] == ["id"]


def test_declared_relationships_come_first_and_replace_the_inferred_duplicate():
    found = {
        "keys": {"sources.shop.orders": [{"columns": ["id"], "confidence": 0.9, "evidence": []}]},
        "relationships": [
            {"from_dataset": "sources.shop.orders", "from_column": "customer_id",
             "to_dataset": "sources.shop.customers", "to_column": "id", "confidence": 0.8},
            {"from_dataset": "sources.shop.orders", "from_column": "amount",
             "to_dataset": "sources.shop.customers", "to_column": "id", "confidence": 0.6},
        ],
    }  # fmt: skip
    discovery._merge_declared(
        found,
        discovery.declared_from_sources(SOURCES),
        ["sources.shop.orders", "sources.shop.customers"],
    )
    assert [r["confidence"] for r in found["relationships"]] == [1.0, 0.6]
    assert [k["confidence"] for k in found["keys"]["sources.shop.orders"]] == [1.0]
    # Nothing declared is added for a dataset that was not profiled.
    other = {"keys": {}, "relationships": []}
    discovery._merge_declared(other, discovery.declared_from_sources(SOURCES), ["x"])
    assert other == {"keys": {}, "relationships": []}
