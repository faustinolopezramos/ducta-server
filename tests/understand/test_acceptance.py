"""UNDERSTAND acceptance (ADR 0003): a person loads data and Ducta describes its structure,
finds its relationships, and lets the business define what its metrics mean.

Through the HTTP API, as the web app uses it: CONNECT imports three files, then the
profiles, discovery, the semantic model with its approvals, AI suggestions (a fake
model: no model runs here), the dictionary and the export to the project.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from ducta_server.server.dependencies import get_current_user
from ducta_server.server.models.auth import User

P = "/api/projects/proj"


def _user(role: str, name: str | None = None) -> User:
    name = name or role
    return User(id=f"u-{name}", username=name, email=f"{name}@example.com", roles=[role])


@pytest.fixture
def project(tmp_path, monkeypatch) -> Path:
    from ducta.console.templates import TemplateGenerator, TemplateType

    monkeypatch.chdir(tmp_path)
    root = tmp_path / "proj"
    TemplateGenerator(root).generate_project(TemplateType.MEDALLION_BASIC, "proj")
    return root


@pytest.fixture
def app(tmp_path, monkeypatch):
    from cryptography.fernet import Fernet

    from ducta_server.server.auth import users as users_module
    from ducta_server.server.config import get_settings
    from ducta_server.server.db import engine as engine_module
    from ducta_server.server.db import migrate as migrate_module
    from ducta_server.server.db import session as session_module
    from ducta_server.server.db.stores import user_store as user_store_module
    from ducta_server.server.main import create_app

    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'server.db'}")
    monkeypatch.setenv("DUCTA_SECRETS_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(engine_module, "_engine", None)
    monkeypatch.setattr(session_module, "_session_factory", None)
    monkeypatch.setattr(migrate_module, "_migrations_run", False)
    # The user stores are singletons: without this, later tests would get this test's
    # database-backed store (and its throwaway database) instead of their own.
    monkeypatch.setattr(users_module, "_user_store", None)
    monkeypatch.setattr(user_store_module, "_db_user_store", None)
    get_settings.cache_clear()
    yield create_app()
    get_settings.cache_clear()


class As:
    """Requests as one person (the auth dependency is replaced, as in the other route tests)."""

    def __init__(self, app, client: TestClient, project: Path, user: User) -> None:
        self.app, self.client, self.params, self.user = app, client, {"source": str(project)}, user

    def _go(self, method: str, path: str, **kw: Any):
        self.app.dependency_overrides[get_current_user] = lambda: self.user
        params = {**self.params, **kw.pop("params", {})}
        return self.client.request(method, P + path, params=params, **kw)

    def get(self, path: str, **kw: Any):
        return self._go("GET", path, **kw)

    def post(self, path: str, **kw: Any):
        return self._go("POST", path, **kw)

    def put(self, path: str, **kw: Any):
        return self._go("PUT", path, **kw)


def _csv(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False, sep=";").encode()


def _xlsx(frame: pd.DataFrame) -> bytes:
    out = io.BytesIO()
    frame.to_excel(out, index=False, sheet_name="pedidos")
    return out.getvalue()


CLIENTES = pd.DataFrame(
    {
        "id": range(1, 41),
        "nombre": [f"Cliente {i}" for i in range(1, 41)],
        "email": [f"c{i}@example.com" for i in range(1, 41)],
        "pais": ["ES", "MX", "AR", "CO"] * 10,
    }
)
PRODUCTOS = pd.DataFrame(
    {"codigo": [f"P{i:03d}" for i in range(1, 16)], "precio": [5.0 + i for i in range(15)]}
)
_N = 240
PEDIDOS = pd.DataFrame(
    {
        "pedido_id": range(5000, 5000 + _N),
        "cliente_id": [1 + (i * 7) % 40 for i in range(_N)],
        "producto_id": [f"P{1 + (i * 4) % 15:03d}" for i in range(_N)],
        "fecha": [f"2026-{1 + i % 12:02d}-{1 + i % 28:02d}" for i in range(_N)],
        "importe": [20.0 + (i % 9) for i in range(_N - 1)] + [75_000.0],
        "importe_sin_iva": [round((20.0 + (i % 9)) / 1.21, 2) for i in range(_N)],
        "estado": ["cobrado", "devuelto", "pendiente"] * 80,
        "canal": ["web"] * _N,
    }
)


def _import(user: As, filename: str, data: bytes, name: str) -> str:
    up = user.post("/sources/uploads", params={"filename": filename}, content=data,
                   headers={"content-type": "application/octet-stream"})  # fmt: skip
    assert up.status_code == 201, up.text
    done = user.post(f"/sources/uploads/{up.json()['upload_id']}/import", json={"name": name})
    assert done.status_code == 202, done.text
    source = user.get(f"/sources/{done.json()['id']}").json()
    assert source["status"] == "ready", source
    return source["details"]["datasets"][0]


def _add_pii(project: Path, dataset: str, columns: list[str]) -> None:
    from ducta_server.projects.store.store import V2ProjectStore

    V2ProjectStore.detect(project).update_datasets({dataset: {"metadata": {"pii": columns}}})


def test_load_describe_relate_and_define(app, project, monkeypatch):
    with TestClient(app) as client:
        dev = As(app, client, project, _user("developer", "ana"))
        dev2 = As(app, client, project, _user("developer", "luis"))
        operator = As(app, client, project, _user("operator", "marta"))
        viewer = As(app, client, project, _user("viewer", "vera"))

        clientes = _import(dev, "clientes.csv", _csv(CLIENTES), "Clientes")
        pedidos = _import(dev, "pedidos.xlsx", _xlsx(PEDIDOS), "Pedidos")
        productos = _import(dev, "productos.csv", _csv(PRODUCTOS), "Productos")
        _add_pii(project, clientes, ["email", "nombre"])

        # 1. Ducta describes the structure of each table.
        for dataset in (clientes, pedidos, productos):
            made = dev.post(f"/understand/datasets/{dataset}/profile")
            assert made.status_code == 200, made.text
            assert not made.json()["reused"]
        assert dev.post(f"/understand/datasets/{pedidos}/profile").json()[
            "reused"
        ]  # unchanged data
        profile = viewer.get(f"/understand/datasets/{pedidos}/profile").json()["profile"]
        assert profile["row_count"] == _N and profile["column_count"] == 8
        columns = {c["name"]: c for c in profile["columns"]}
        assert columns["importe"]["maximum"] == 75_000.0 and columns["importe"]["histogram"]
        assert columns["fecha"]["looks_like"] == "date" or columns["fecha"]["kind"] == "temporal"
        anomalies = {a["kind"] for c in profile["columns"] for a in c["anomalies"]}
        assert {"constant", "outliers"} <= anomalies
        email = {
            c["name"]: c
            for c in viewer.get(f"/understand/datasets/{clientes}/profile").json()["profile"][
                "columns"
            ]
        }["email"]
        assert email["pii"] and email["top_values"] == {}
        listed = {d["name"]: d for d in viewer.get("/understand/datasets").json()}
        assert listed[pedidos]["profile"]["current"] and listed[pedidos]["profile"]["rows"] == _N

        # 2. It detects relationships, with confidence and evidence, for a person to confirm.
        assert viewer.post("/understand/discover").status_code == 403
        found = dev.post("/understand/discover")
        assert found.status_code == 200, found.text
        assert found.json()["keys"][pedidos][0]["columns"] == ["pedido_id"]
        rels = {(r["from_column"], r["to_dataset"]): r for r in found.json()["relationships"]}
        to_clientes = rels[("cliente_id", clientes)]
        to_productos = rels[("producto_id", productos)]
        for rel in (to_clientes, to_productos):
            assert rel["status"] == "suggested" and rel["confidence"] >= 0.8 and rel["evidence"]
        assert (
            viewer.post(f"/understand/relationships/{to_clientes['id']}/confirm").status_code == 403
        )
        assert dev.post(f"/understand/relationships/{to_clientes['id']}/confirm").status_code == 403
        confirmed = operator.post(f"/understand/relationships/{to_clientes['id']}/confirm")
        assert (
            confirmed.json()["status"] == "confirmed" and confirmed.json()["decided_by"] == "marta"
        )
        operator.post(
            f"/understand/relationships/{to_productos['id']}/reject", json={"note": "test"}
        )
        again = {
            (r["from_column"], r["to_dataset"]): r
            for r in dev.post("/understand/discover").json()["relationships"]
        }
        assert again[("cliente_id", clientes)]["status"] == "confirmed"  # a decision stays
        assert again[("producto_id", productos)]["status"] == "rejected"

        # 3. The business defines what "ventas" means; Ducta never assumes.
        invoiced = dev.post("/semantic", json={
            "kind": "metric", "name": "Total facturado",
            "body": {"description": "Invoiced, tax included", "unit": "EUR", "aggregation": "sum",
                     "dataset": pedidos, "column": "importe", "synonyms": ["ventas"]}})  # fmt: skip
        assert invoiced.status_code == 201, invoiced.text
        net = dev.post("/semantic", json={
            "kind": "metric", "name": "Ventas netas",
            "body": {"description": "Without tax, returns excluded", "unit": "EUR",
                     "aggregation": "sum", "dataset": pedidos, "column": "importe_sin_iva",
                     "filters": [{"column": "estado", "op": "!=", "value": "devuelto"}]}})  # fmt: skip
        assert net.status_code == 201, net.text
        synonym = dev.post("/semantic", json={"kind": "synonym", "name": "ventas",
                                              "body": {"targets": ["Ventas netas"]}})  # fmt: skip
        assert synonym.status_code == 201, synonym.text
        bad = dev.post("/semantic", json={"kind": "metric", "name": "Mal",
                                          "body": {"aggregation": "sum", "dataset": pedidos, "column": "estado"}})  # fmt: skip
        assert bad.status_code == 422 and "numeric" in str(bad.json())
        model = viewer.get("/semantic").json()
        assert model["ambiguous"] == {}  # nothing approved yet: nothing official
        assert model["ambiguous_with_drafts"]["ventas"] == ["Total facturado", "Ventas netas"]

        inv_id, net_id, syn_id = invoiced.json()["id"], net.json()["id"], synonym.json()["id"]
        own = operator.post(f"/semantic/{inv_id}/revisions/1/approve")
        assert own.status_code == 200  # marta did not write it
        refused = dev.post(f"/semantic/{net_id}/revisions/1/approve")
        assert refused.status_code == 403  # developers do not approve
        operator_metric = operator.post("/semantic", json={"kind": "context", "name": "Fiscal year",
                                                           "body": {"description": "Starts in January"}})  # fmt: skip
        assert operator_metric.status_code == 403  # operators approve, they do not write
        for oid in (net_id, syn_id):
            assert operator.post(f"/semantic/{oid}/revisions/1/approve").status_code == 200
        assert viewer.get("/semantic").json()["ambiguous"]["ventas"] == [
            "Total facturado",
            "Ventas netas",
        ]

        # A new revision leaves the approved one official until it is approved too.
        revised = dev2.put(f"/semantic/{net_id}", json={"body": {**net.json()["current"]["body"], "unit": "USD"},
                                                        "reason": "the business reports in USD"})  # fmt: skip
        assert revised.status_code == 200, revised.text
        state = viewer.get(f"/semantic/{net_id}").json()
        assert state["approved_revision"] == 1 and state["current_revision"] == 2
        assert [r["number"] for r in state["revisions"]] == [2, 1]
        assert state["approved"]["body"]["unit"] == "EUR"

        # An admin may approve what they wrote; a non-admin author may not (separation of duties).
        admin = As(app, client, project, _user("admin", "root"))
        mine = admin.post("/semantic", json={"kind": "kpi", "name": "Meta mensual",
                                             "body": {"metric": "Ventas netas", "target": 120000}})  # fmt: skip
        assert admin.post(f"/semantic/{mine.json()['id']}/revisions/1/approve").status_code == 200

        # 4. AI suggestions stay suggestions.
        class Fake:
            def complete(self, system, messages):
                from ducta_server.ai.providers import Completion

                Fake.sent = messages[0].content
                return Completion(text="""```json
{"columns": [{"dataset": "%s", "column": "estado", "description": "Payment state", "role": "category"}],
 "metrics": [{"name": "Total cobrado", "description": "Collected", "aggregation": "sum",
              "dataset": "%s", "column": "importe", "filters": [{"column": "estado", "op": "=", "value": "cobrado"}]},
             {"name": "Inventado", "aggregation": "sum", "dataset": "%s", "column": "no_existe"}],
 "rules": [{"name": "Importe positivo", "description": "An order amount is never negative",
            "dataset": "%s", "check": {"range": {"column": "importe", "min": 0}}}]}
```""" % ((pedidos,) * 4), model="fake-1")  # fmt: skip

        from ducta_server.understand import suggest

        monkeypatch.setattr(suggest, "provider_for", lambda root: (Fake(), "fake"))
        assert viewer.post("/understand/suggest").status_code == 403
        asked = dev.post("/understand/suggest")
        assert asked.status_code == 200, asked.text
        body = asked.json()
        assert {d["name"] for d in body["definitions"]} == {
            f"{pedidos}.estado",
            "Total cobrado",
            "Importe positivo",
        }
        assert all(
            d["current"]["status"] == "suggested" and d["approved"] is None
            for d in body["definitions"]
        )
        assert any("no_existe" in d for d in body["dropped"])
        assert "c1@example.com" not in Fake.sent and "Cliente 1" not in Fake.sent  # no PII values
        assert '"cobrado"' in Fake.sent  # a short category list is what metrics filter on
        review = viewer.get("/understand/review").json()
        assert {d["name"] for d in review["definitions"]} >= {"Total cobrado", "Importe positivo"}
        rule = next(d for d in body["definitions"] if d["name"] == "Importe positivo")
        assert operator.post(f"/semantic/{rule['id']}/revisions/1/approve").status_code == 200

        # 5. The dictionary.
        rows = viewer.get("/understand/dictionary").json()["rows"]
        by = {(r["dataset"], r["column"]): r for r in rows}
        assert by[(clientes, "email")]["examples"] == ["(hidden: personal data)"]
        assert by[(clientes, "email")]["classification"] == "pii"
        assert by[(pedidos, "cliente_id")]["relationships"] == [f"→ {clientes}.id"]
        assert by[(pedidos, "estado")]["description_status"] == "pending"
        assert by[(pedidos, "importe")]["role"] == "metric"
        csv_text = viewer.get("/understand/dictionary", params={"format": "csv"}).text
        assert csv_text.startswith("dataset,column,type")
        assert "| Column |" in viewer.get("/understand/dictionary", params={"format": "md"}).text

        # 6. Approved definitions go to the project, where pipelines read them.
        column_def = next(d for d in body["definitions"] if d["name"] == f"{pedidos}.estado")
        operator.post(f"/semantic/{column_def['id']}/revisions/1/approve")
        plan = dev.post("/semantic/export").json()
        assert not plan["applied"] and {c["what"] for c in plan["changes"]} == {
            "description of estado", "quality check rule_importe_positivo"}  # fmt: skip
        assert dev.post("/semantic/export", params={"dry_run": "false"}).json()["applied"]
        from ducta_server.projects.store.store import V2ProjectStore

        entry = V2ProjectStore.detect(project).project().catalog[pedidos]
        assert entry.metadata["columns"] == {"estado": "Payment state"}
        assert entry.quality.checks["rule_importe_positivo"]["type"] == "range"
        assert dev.post("/semantic/export").json()["changes"] == []  # nothing left to write


def test_a_column_that_disappears_makes_its_definition_stale(app, project):
    with TestClient(app) as client:
        dev = As(app, client, project, _user("developer", "ana"))
        operator = As(app, client, project, _user("operator", "marta"))
        dataset = _import(dev, "productos.csv", _csv(PRODUCTOS), "Productos")
        dev.post(f"/understand/datasets/{dataset}/profile")
        made = dev.post("/semantic", json={"kind": "metric", "name": "Precio medio",
                                           "body": {"aggregation": "avg", "dataset": dataset, "column": "precio"}})  # fmt: skip
        operator.post(f"/semantic/{made.json()['id']}/revisions/1/approve")
        from ducta_server.understand.reader import locate

        assert dev.get(f"/semantic/{made.json()['id']}").json()["state"] == "active"
        (only,) = locate(project, "dev", dataset).files
        pd.DataFrame({"codigo": ["P1"], "coste": [1.0]}).to_parquet(only)
        dev.post(f"/understand/datasets/{dataset}/profile")
        stale = dev.get(f"/semantic/{made.json()['id']}").json()
        assert stale["state"] == "stale" and stale["approved_revision"] == 1  # kept, not deleted


def test_a_column_approved_as_personal_data_is_hidden_in_its_profile(app, project):
    with TestClient(app) as client:
        dev = As(app, client, project, _user("developer", "ana"))
        operator = As(app, client, project, _user("operator", "marta"))
        clientes = _import(dev, "clientes.csv", _csv(CLIENTES), "Clientes")
        assert dev.post(f"/understand/datasets/{clientes}/profile").status_code == 200
        email = {
            c["name"]: c
            for c in dev.get(f"/understand/datasets/{clientes}/profile").json()["profile"][
                "columns"
            ]
        }["email"]
        assert email["top_values"]  # not personal data yet: nothing says so
        made = dev.post("/semantic", json={"kind": "column", "name": f"{clientes}.email", "body": {
            "dataset": clientes, "column": "email", "classification": "pii"}})  # fmt: skip
        assert (
            operator.post(f"/semantic/{made.json()['id']}/revisions/1/approve").status_code == 200
        )
        email = {
            c["name"]: c
            for c in dev.get(f"/understand/datasets/{clientes}/profile").json()["profile"][
                "columns"
            ]
        }["email"]
        assert email["pii"] is True and email["top_values"] == {}
        again = dev.post(
            f"/understand/datasets/{clientes}/profile", params={"force": "true"}
        ).json()
        email = {c["name"]: c for c in again["profile"]["columns"]}["email"]
        assert email["pii"] is True and email["top_values"] == {}  # measured hidden from now on
