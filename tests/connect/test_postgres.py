"""CONNECT against a real PostgreSQL. Skipped unless one is given:

DUCTA_TEST_PG_HOST, DUCTA_TEST_PG_PORT, DUCTA_TEST_PG_USER, DUCTA_TEST_PG_PASSWORD,
DUCTA_TEST_PG_DB  (a database with schema ``ventas``: table ``pedidos`` of 1200 rows
and view ``grandes``; table ``public.vacia`` empty — see docs/connect.rst)
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from ducta_server.connect.database import DatabaseConnector, DatabaseSpec, check_database
from ducta_server.connect.errors import ConnectionFailed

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
    c = DatabaseConnector(check_database(_spec(), tmp_path))
    yield c
    c.close()


def test_tables_are_imported_into_a_project(connector, tmp_path):
    import pyarrow.parquet as pq
    from ducta.console.cli import UnifiedCLI

    from ducta_server.connect import importer
    from ducta_server.data.dataset_preview import dataset_location, preview

    root = tmp_path / "proj"
    assert UnifiedCLI().run(["init", "project", "--name", "proj", "--path", str(root)]) == 0
    result = importer.import_tables(
        root, connector,
        [{"schema": "ventas", "table": "pedidos"}, {"schema": "public", "table": "vacia"}],
        slug="tienda", description="Shop database", owner="ana",
    )  # fmt: skip
    assert result["datasets"] == ["sources.tienda.ventas_pedidos", "sources.tienda.vacia"]
    assert result["rows"] == 1200
    path, fmt = dataset_location(root, "dev", "sources.tienda.ventas_pedidos")
    assert preview(path, fmt, 5)["total_rows"] == 1200
    path, _ = dataset_location(root, "dev", "sources.tienda.vacia")
    assert pq.read_table(Path(path) / "part-0.parquet").column_names == ["a", "b"]
