"""POST /api/quality/validate-config checks a node of the workspace's project.

The request names the node and the environment; the server finds the project
that owns the node. See tests/check/test_validate_node_config.py for the rules.
"""

from __future__ import annotations

from pathlib import Path

import pytest

# The project Ducta's own tests use for QualityService.validate_node_config
# (tests/check/test_validate_node_config.py in Ducta).
PROJECT = """\
version: 2
project: demo
paths: {input: data, output: data}
settings:
  quality:
    profiles:
      strict:
        checks:
          empty_dataset: {enabled: true}
environments:
  prod:
    settings.quality.profiles.release:
      checks:
        empty_dataset: {enabled: true}
"""

CATALOG = """\
orders: {format: csv, path: data/orders.csv}
silver.sales.orders: {format: parquet}
"""

PIPELINE = """\
requires_dates: false
nodes:
  clean:
    run: pipelines.etl:clean
    inputs: {raw: orders}
    outputs: [silver.sales.orders]
    input_checks:
      orders:
        checks:
          row_count: {min: 1}
    quality:
      profile: {profile}
      checks:
        null_rate: {columns: [order_id], threshold: 0}
        {extra}
  bare:
    run: pipelines.etl:bare
    inputs: [silver.sales.orders]
"""


def _project(root: Path, profile: str = "strict", extra: str = "") -> Path:
    (root / "pipelines").mkdir(parents=True)
    (root / "ducta.yaml").write_text(PROJECT)
    (root / "catalog.yaml").write_text(CATALOG)
    (root / "pipelines" / "etl.yaml").write_text(
        PIPELINE.replace("{profile}", profile).replace("{extra}", extra)
    )
    return root


class TestApi:
    @pytest.fixture
    def client(self, tmp_path, monkeypatch):
        from fastapi.testclient import TestClient

        from ducta_server.server.config import get_settings
        from ducta_server.server.main import create_app

        _project(tmp_path, profile="release")
        monkeypatch.setenv("DUCTA_WORKSPACE", str(tmp_path))
        monkeypatch.setenv("AUTH_ENABLED", "false")
        get_settings.cache_clear()
        with TestClient(create_app()) as c:
            yield c
        get_settings.cache_clear()

    def test_validates_the_node_in_the_requested_environment(self, client):
        prod = client.post(
            "/api/quality/validate-config", json={"node_name": "clean", "env": "prod"}
        )
        assert prod.status_code == 200, prod.text
        assert prod.json() == {"valid": True, "errors": [], "warnings": []}
        base = client.post("/api/quality/validate-config", json={"node_name": "clean"}).json()
        assert not base["valid"] and "Profile 'release'" in base["errors"][0]

    def test_an_unknown_node_is_404(self, client):
        resp = client.post("/api/quality/validate-config", json={"node_name": "ghost"})
        assert resp.status_code == 404
