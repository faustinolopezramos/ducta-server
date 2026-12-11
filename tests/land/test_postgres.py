"""CONNECT against a real PostgreSQL. Skipped unless one is given:

DUCTA_TEST_PG_HOST, DUCTA_TEST_PG_PORT, DUCTA_TEST_PG_USER, DUCTA_TEST_PG_PASSWORD,
DUCTA_TEST_PG_DB  (a database with schema ``ventas``: table ``pedidos`` of 1200 rows
and view ``grandes``; table ``public.vacia`` empty — see docs/connect.md)
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from ducta.gate.gateway.source_errors import SourceUnreachable as ConnectionFailed

from ducta_server.connect.database import DatabaseConnector as Connector
from ducta_server.connect.database import DatabaseSpec
from ducta_server.connect.database import check_database as check_spec

pytestmark = [
    pytest.mark.postgres,
    pytest.mark.skipif(not os.environ.get("DUCTA_TEST_PG_HOST"), reason="no PostgreSQL given"),
]


def _spec(**changes) -> DatabaseSpec:
    values = dict(
        kind="postgresql",
        host=os.environ.get("DUCTA_TEST_PG_HOST"),
        port=int(os.environ.get("DUCTA_TEST_PG_PORT", "5432")),
        database=os.environ.get("DUCTA_TEST_PG_DB", "shop"),
        username=os.environ.get("DUCTA_TEST_PG_USER"),
        password=os.environ.get("DUCTA_TEST_PG_PASSWORD"),
    )
    values.update(changes)
    return DatabaseSpec(**values)


@pytest.fixture
def connector(tmp_path):
    c = Connector(check_spec(_spec(), tmp_path))
    yield c
    c.close()


def test_it_connects_and_lists_only_user_schemas(connector):
    assert connector.test()["ok"]
    schemas = connector.list_schemas()
    assert {"ventas", "public"} <= set(schemas)
    assert not {"pg_catalog", "information_schema"} & set(schemas)


def test_tables_and_views_are_listed_and_previewed(connector):
    assert connector.list_tables("ventas") == [
        {"name": "pedidos", "kind": "table"},
        {"name": "grandes", "kind": "view"},
    ]
    preview = connector.preview("ventas", "pedidos", limit=10)
    assert len(preview["rows"]) == 10 and preview["total_rows"] == 1200
    labels = {c["name"]: c["label"] for c in preview["columns"]}
    assert labels == {"id": "Whole number", "cliente": "Text", "monto": "Decimal",
                      "fecha": "Date", "creado": "Date & time", "activo": "Yes/No"}  # fmt: skip


def test_the_session_is_read_only(connector):
    from sqlalchemy import text

    with pytest.raises(Exception, match="read-only"):  # noqa: B017 — the server's own error
        with connector.engine().begin() as conn:
            conn.execute(text("DELETE FROM ventas.pedidos"))
    assert connector.preview("ventas", "pedidos", limit=1)["total_rows"] == 1200


def test_a_wrong_password_is_said_without_it(tmp_path):
    connector = Connector(check_spec(_spec(password="Wrong-Pass-123"), tmp_path))
    with pytest.raises(ConnectionFailed) as raised:
        connector.test()
    assert "Wrong-Pass-123" not in raised.value.message
    assert (
        "password" in raised.value.message.lower()
        or "authentication" in raised.value.message.lower()
    )
