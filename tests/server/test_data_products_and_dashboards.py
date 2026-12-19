"""Horizon 2: data products from certified runs, questions that read only them,
dashboards whose tiles keep the last certified answer, Markdown reports, insights."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from ducta_server.analyst import answering
from ducta_server.server.dependencies import get_current_user
from ducta_server.server.models.auth import User
from tests.analyst.sales_support import project, vocab  # noqa: F401 — fixtures

ADMIN = User(id="admin", username="admin", email="a@x", roles=["admin"])
STATE = {"latest": "run-1", "certified": "run-1"}


def _fresh(root, env, dataset):
    latest = {"run_id": STATE["latest"], "status": "success", "ended_at": "2026-11-14T00:00:00Z"}
    certified = {"run_id": STATE["certified"], "status": "success", "ended_at": "2026-11-14T00:00:00Z",
                 "certified_by": {"username": "ana"}} if STATE["certified"] else None  # fmt: skip
    return {"dataset": dataset, "latest": latest, "certified": certified, "stale_hours": 1.0,
            "newer_uncertified": STATE["certified"] not in (None, STATE["latest"])}  # fmt: skip


@pytest.fixture
def app(tmp_path, monkeypatch, project, vocab):  # noqa: F811
    from ducta_server.server.config import get_settings
    from ducta_server.server.db import engine as engine_module
    from ducta_server.server.db import migrate as migrate_module
    from ducta_server.server.db import session as session_module
    from ducta_server.server.main import create_app
    from ducta_server.server.routes import analyst as analyst_routes

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'server.db'}")
    monkeypatch.setattr(engine_module, "_engine", None)
    monkeypatch.setattr(session_module, "_session_factory", None)
    monkeypatch.setattr(migrate_module, "_migrations_run", False)
    monkeypatch.setattr("ducta_server.trust.freshness.dataset_freshness", _fresh)

    async def scope(project_id, root, env, user):
        return answering.Scope(
            project_root=project, env="dev", vocabulary=vocab, today=date(2026, 11, 15)
        )

    monkeypatch.setattr(analyst_routes, "_scope", scope)

    STATE.update(latest="run-1", certified="run-1")
    get_settings.cache_clear()
    application = create_app()
    application.dependency_overrides[get_current_user] = lambda: ADMIN
    yield application
    get_settings.cache_clear()


PLAN = {"intent": "breakdown", "metrics": ["Ingresos"], "dimensions": ["Producto"]}


def test_a_product_answers_only_from_its_certified_dataset(app, project):  # noqa: F811
    src = {"source": str(project)}
    with TestClient(app) as client:
        STATE["certified"] = None
        assert client.post("/api/projects/proj/data-products", params=src,
                           json={"dataset": "sources.ventas", "name": "Sales"}).status_code == 409  # fmt: skip
        STATE["certified"] = "run-1"
        made = client.post("/api/projects/proj/data-products", params=src,
                           json={"dataset": "sources.ventas", "name": "Sales", "metrics": ["Ingresos"]})  # fmt: skip
        assert made.status_code == 201, made.text
        pid = made.json()["id"]
        refused = client.post(
            f"/api/projects/proj/data-products/{pid}/query", params=src, json={"plan": PLAN}
        )
        assert (
            refused.status_code == 422 and "not a data product" in refused.text
        )  # Producto is another dataset
        answer = client.post(f"/api/projects/proj/data-products/{pid}/query", params=src,
                             json={"plan": {"intent": "value", "metrics": ["Ingresos"]}}).json()  # fmt: skip
        assert (
            answer["status"] == "answered"
            and answer["provenance"]["certified_run"]["run_id"] == "run-1"
        )
        listed = client.get("/api/projects/proj/data-products", params=src).json()
        assert listed[0]["freshness"]["certified"]["run_id"] == "run-1"


def test_dashboards_keep_the_last_certified_answer_and_report_it(app, project):  # noqa: F811
    src = {"source": str(project)}
    with TestClient(app) as client:
        pid = client.post("/api/projects/proj/data-products", params=src,
                          json={"dataset": "sources.ventas", "name": "Sales", "metrics": ["Ingresos"],
                                "freshness_hours": 48}).json()["id"]  # fmt: skip
        did = client.post(
            "/api/projects/proj/dashboards", params=src, json={"name": "Weekly"}
        ).json()["id"]
        client.post(f"/api/projects/proj/dashboards/{did}/tiles", params=src,
                    json={"title": "Revenue", "product_id": pid, "plan": {"intent": "value", "metrics": ["Ingresos"]}})  # fmt: skip
        assert client.post(f"/api/projects/proj/dashboards/{did}/refresh", params=src).json()[
            "refreshed"
        ]
        assert client.post(f"/api/projects/proj/dashboards/{did}/refresh", params=src).json()[
            "kept"
        ]  # same run

        STATE["latest"] = "run-2"  # a newer run, not certified
        board = client.get(f"/api/projects/proj/dashboards/{did}", params=src).json()
        tile = board["tiles"][0]
        assert tile["snapshot"]["run_id"] == "run-1"
        assert any("not certified" in w for w in tile["warnings"])

        report = client.get(f"/api/projects/proj/dashboards/{did}/report", params=src).text
        assert (
            report.startswith("# Weekly")
            and "## Revenue" in report
            and "Certified run run-1" in report
        )


def test_insights_rest_on_evidence(app, project):  # noqa: F811
    src = {"source": str(project)}
    with TestClient(app) as client:
        pid = client.post("/api/projects/proj/data-products", params=src,
                          json={"dataset": "sources.ventas", "name": "Sales", "metrics": ["Ingresos"]}).json()["id"]  # fmt: skip
        found = client.get(f"/api/projects/proj/data-products/{pid}/insights", params=src).json()
    assert found["data_product"] == "Sales"
    for insight in found["insights"]:
        assert (
            insight["evidence"]["sql"] and insight["evidence"]["certified_run"]["run_id"] == "run-1"
        )
        assert insight["kind"] in ("trend", "anomaly") and insight["sentence"]


def test_the_gate_says_whether_it_is_met(app, project, monkeypatch):  # noqa: F811
    with TestClient(app) as client:
        r = client.get("/api/projects/proj/horizon2/gate", params={"source": str(project)})
        assert r.status_code == 200, r.text
        assert r.json()["met"] is False
        monkeypatch.setenv("DUCTA_H2_USABILITY_PASSED", "true")
        assert (
            client.get("/api/projects/proj/horizon2/gate", params={"source": str(project)}).json()[
                "met"
            ]
            is True
        )


def test_prod_data_takes_its_permission_and_each_env_keeps_its_own_tiles(app, project):  # noqa: F811
    """Review 2026-12-12: a viewer read prod through data products and dashboards, and a
    dashboard read for dev showed the snapshot a prod refresh had taken."""
    src = {"source": str(project)}
    viewer = User(id="v", username="vic", email="v@x", roles=["viewer", "member"])
    with TestClient(app) as client:
        pid = client.post("/api/projects/proj/data-products", params=src,
                          json={"dataset": "sources.ventas", "name": "Sales", "metrics": ["Ingresos"]}).json()["id"]  # fmt: skip
        did = client.post("/api/projects/proj/dashboards", params=src, json={"name": "W"}).json()[
            "id"
        ]
        client.post(f"/api/projects/proj/dashboards/{did}/tiles", params=src,
                    json={"title": "R", "product_id": pid, "plan": {"intent": "value", "metrics": ["Ingresos"]}})  # fmt: skip
        prod = {**src, "env": "prod"}
        assert client.post(f"/api/projects/proj/dashboards/{did}/refresh", params=prod).json()[
            "refreshed"
        ]
        dev_tile = client.get(f"/api/projects/proj/dashboards/{did}", params=src).json()["tiles"][0]
        assert dev_tile["snapshot"] is None  # prod's snapshot is not dev's

        app.dependency_overrides[get_current_user] = lambda: viewer
        for call in (
            lambda: client.get(f"/api/projects/proj/dashboards/{did}", params=prod),
            lambda: client.get(f"/api/projects/proj/dashboards/{did}/report", params=prod),
            lambda: client.get(f"/api/projects/proj/data-products/{pid}/insights", params=prod),
        ):
            assert call().status_code == 403
        assert client.get(f"/api/projects/proj/dashboards/{did}", params=src).status_code == 200
