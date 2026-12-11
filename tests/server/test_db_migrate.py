"""Startup migrations: a fresh database gets every table, with the ORM's columns."""

import asyncio
import sqlite3

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

pytest.importorskip("alembic")
pytest.importorskip("aiosqlite")

import ducta_server.server.db.migrate as migrate  # noqa: E402


def _migrate(path):
    migrate._migrations_run = False

    async def go():
        engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
        try:
            await migrate.run_migrations(engine)
        finally:
            await engine.dispose()

    asyncio.run(go())


def _tables(path):
    with sqlite3.connect(path) as conn:
        return {row[0] for row in conn.execute("select name from sqlite_master where type='table'")}


#: The newest migration (CONNECT's ``sources`` table).
HEAD = "0011"


def _version(path):
    with sqlite3.connect(path) as conn:
        return conn.execute("select version_num from alembic_version").fetchall()


def test_fresh_database_gets_every_table(tmp_path):
    db = tmp_path / "fresh.db"
    _migrate(db)
    assert {"executions", "execution_logs", "users", "alembic_version"} <= _tables(db)
    assert len(_version(db)) == 1


def test_running_twice_is_a_no_op(tmp_path):
    db = tmp_path / "twice.db"
    _migrate(db)
    first = _version(db)
    _migrate(db)
    assert _version(db) == first


def test_the_migrated_schema_is_the_orm_schema(tmp_path):
    """One migration builds the whole schema: every ORM table and column, nothing else."""
    import ducta_server.server.db.models  # noqa: F401 — registers the tables
    from ducta_server.server.db.base import Base

    db = tmp_path / "ducta.db"
    _migrate(db)
    with sqlite3.connect(db) as conn:
        for name, table in Base.metadata.tables.items():
            have = {row[1] for row in conn.execute(f"PRAGMA table_info({name})")}
            assert have == {col.name for col in table.columns}, name


def _stamp(path, revision):
    with sqlite3.connect(path) as conn:
        conn.execute("update alembic_version set version_num = ?", (revision,))


def test_a_database_from_a_newer_ducta_is_named(tmp_path):
    db = tmp_path / "newer.db"
    _migrate(db)
    _stamp(db, "0099_future")
    with pytest.raises(RuntimeError, match="migrated by a newer Ducta.*0099_future"):
        _migrate(db)


def test_an_older_database_is_backed_up_before_migrating(tmp_path, monkeypatch):
    from alembic.script import ScriptDirectory

    db = tmp_path / "older.db"
    _migrate(db)
    [(current,)] = _version(db)
    # Only one migration exists today: pretend a newer head so this one is "old".
    monkeypatch.setattr(ScriptDirectory, "get_current_head", lambda self: "0002_next")
    _migrate(db)
    backup = tmp_path / f"older.db.bak-{current}"
    assert backup.is_file() and "alembic_version" in _tables(backup)


def test_an_up_to_date_database_is_not_backed_up(tmp_path):
    db = tmp_path / "current.db"
    _migrate(db)
    _migrate(db)
    assert not list(tmp_path.glob("*.bak-*"))


@pytest.mark.parametrize("old", ["0002", "0003", "0004"])
def test_a_database_left_by_ducta_0_2_0_is_restamped_not_refused(tmp_path, old):
    """0.2.0's chain ran to 0004; 0002-0004 were folded into 0001 afterwards. Such a database
    already has 0001's schema: it starts, keeps its rows, and a copy is kept."""
    db = tmp_path / "from_0_2_0.db"
    _migrate(db)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "insert into users (id, username, email, password_hash) values ('admin', 'admin', 'a@b.c', 'x')"
        )
        # 0.2.0 had 0001's schema only (no 0005 sources, 0006 UNDERSTAND, 0007 analyst,
        # 0008 agents, 0009 project roles)
        for table in ("sources", "semantic_revisions", "semantic_objects", "relationships",
                      "dataset_profiles", "analyst_messages", "analyst_conversations",
                      "analyst_audit", "agent_tasks", "agent_artifacts", "agent_decisions",
                      "agent_goals", "project_members", "connection_grants",
                      "connection_credentials", "connections", "source_access_log",
                      "tile_snapshots", "dashboards", "data_products"):  # fmt: skip
            conn.execute(f"drop table {table}")
    _stamp(db, old)

    _migrate(db)  # used to raise "migrated by a newer Ducta (migration 0004)"

    assert _version(db) == [(HEAD,)]  # restamped to 0001, then upgraded
    assert {"sources", "dataset_profiles", "semantic_revisions"} <= set(_tables(db))
    with sqlite3.connect(db) as conn:
        assert conn.execute("select username from users").fetchall() == [("admin",)]
    backup = tmp_path / f"from_0_2_0.db.bak-{old}"
    assert backup.is_file()
    assert len(list(tmp_path.glob("*.bak-*"))) == 1  # once, not again for the new mark

    _migrate(db)  # and the next start is the ordinary no-op
    assert _version(db) == [(HEAD,)]
    assert len(list(tmp_path.glob("*.bak-*"))) == 1


def test_existing_database_sources_become_personal_connections(tmp_path):
    """0010 (ADR 0003): a project's database source becomes its owner's personal
    connection; the secret moves to credential version 1; the slug, so the catalog, stays."""
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine

    import ducta_server.server.db.migrate as migrate_module

    db = tmp_path / "old.db"
    cfg = Config()
    cfg.set_main_option(
        "script_location", str(Path(migrate_module.__file__).resolve().parent / "migrations")
    )
    engine = create_engine(f"sqlite:///{db}")
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db}")
        command.upgrade(cfg, "0009")
    with sqlite3.connect(db) as conn:
        conn.execute(
            "insert into sources (id, project_id, name, slug, kind, owner_id, owner_name, status, config, secret, metadata) "
            "values ('s1', 'p', 'ERP', 'erp', 'postgresql', 'u1', 'ana', 'ready', '{\"host\": \"db\"}', 'gAAAA-cipher', '{}')"
        )
        conn.execute(
            "insert into sources (id, project_id, name, slug, kind, status, config, metadata) "
            "values ('s2', 'p', 'Sheet', 'sheet', 'file', 'ready', '{}', '{}')"
        )
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0010")
    with sqlite3.connect(db) as conn:
        (cid, secret, scope) = conn.execute(
            "select connection_id, secret, scope from sources where id = 's1'"
        ).fetchone()
        assert cid and secret is None and scope == "{}"
        assert conn.execute(
            "select scope, owner_name, kind from connections where id = ?", (cid,)
        ).fetchone() == ("personal", "ana", "postgresql")
        assert conn.execute("select version, ciphertext, status from connection_credentials where connection_id = ?",
                            (cid,)).fetchone() == (1, "gAAAA-cipher", "active")  # fmt: skip
        assert conn.execute("select connection_id from sources where id = 's2'").fetchone() == (
            None,
        )
