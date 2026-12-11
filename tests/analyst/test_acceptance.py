"""AI ANALYST acceptance: a person loads a sales file, defines a metric, and asks in Spanish
"¿Cuáles fueron mis cinco productos más vendidos este mes?". Ducta answers correctly,
shows the result, explains the calculation and picks a chart, without anyone writing
code or SQL.

Through the HTTP API, as the web app uses it. The model is a script (no model runs
here): it only returns the plan a model would; everything after it is the real path.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

import pandas as pd
from fastapi.testclient import TestClient

from tests.understand.test_acceptance import (  # noqa: F401 — app and project are fixtures
    As,
    _csv,
    _import,
    _user,
    app,
    project,
)

TODAY = date(2026, 11, 15)
PRODUCTOS = pd.DataFrame({"id": range(1, 9), "nombre": [f"Producto {c}" for c in "ABCDEFGH"]})
_N = 300
VENTAS = pd.DataFrame(
    {
        "venta_id": range(1, _N + 1),
        "fecha": [(date(2026, 10, 1) + timedelta(days=i % 45)).isoformat() for i in range(_N)],
        "producto_id": [1 + (i * 3) % 8 for i in range(_N)],
        "cantidad": [1 + (i * 7) % 6 for i in range(_N)],
        "importe": [round(10.0 + (i * 13) % 37, 2) for i in range(_N)],
    }
)
QUESTION = "¿Cuáles fueron mis cinco productos más vendidos este mes?"
TOP_FIVE = {
    "action": "plan", "language": "es",
    "plan": {"intent": "ranking", "metrics": ["Unidades vendidas"], "dimensions": ["Producto"],
             "period": {"relative": "this_month"}, "limit": 5},
}  # fmt: skip


class Model:
    """Stands for the configured model: returns the next scripted answer, keeps what it got."""

    script: list = []
    sent: list = []

    def complete(self, system, messages):
        from ducta_server.ai.providers import Completion

        Model.sent.append(messages[0].content)
        answer = Model.script.pop(0)
        return Completion(
            text=answer if isinstance(answer, str) else json.dumps(answer), model="model-x"
        )


def _expected(month_start: str, month_end: str) -> list:
    sold = VENTAS[(VENTAS.fecha >= month_start) & (VENTAS.fecha <= month_end)]
    totals = (
        sold.merge(PRODUCTOS, left_on="producto_id", right_on="id").groupby("nombre").cantidad.sum()
    )
    ranked = sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    return [[name, int(units)] for name, units in ranked]


def test_ask_the_five_best_selling_products_this_month(app, project, monkeypatch):
    from ducta_server.server.routes import analyst
    from ducta_server.understand import suggest

    monkeypatch.setattr(analyst, "_today", lambda: TODAY)
    monkeypatch.setattr(suggest, "provider_for", lambda root: (Model(), "fake"))
    Model.sent = []
    with TestClient(app) as client:
        dev = As(app, client, project, _user("developer", "ana"))
        operator = As(app, client, project, _user("operator", "marta"))
        viewer = As(app, client, project, _user("viewer", "vera"))
        other = As(app, client, project, _user("viewer", "otro"))
        admin = As(app, client, project, _user("admin", "root"))

        # The data is loaded, described and related (CONNECT, UNDERSTAND).
        ventas = _import(dev, "ventas.csv", _csv(VENTAS), "Ventas")
        productos = _import(dev, "productos.csv", _csv(PRODUCTOS), "Productos")
        for dataset in (ventas, productos):
            assert dev.post(f"/understand/datasets/{dataset}/profile").status_code == 200
        found = dev.post("/understand/discover").json()["relationships"]
        link = next(
            r for r in found if r["from_column"] == "producto_id" and r["to_dataset"] == productos
        )
        assert operator.post(f"/understand/relationships/{link['id']}/confirm").status_code == 200

        # The business defines the metric (and what "product" means); a second person approves.
        metric = dev.post("/semantic", json={
            "kind": "metric", "name": "Unidades vendidas",
            "body": {"description": "Units sold", "unit": "units", "aggregation": "sum",
                     "dataset": ventas, "column": "cantidad", "time_column": "fecha"}})  # fmt: skip
        assert metric.status_code == 201, metric.text
        dimension = dev.post("/semantic", json={
            "kind": "dimension", "name": "Producto",
            "body": {"dataset": productos, "column": "nombre"}})  # fmt: skip
        assert dimension.status_code == 201, dimension.text

        conversation = viewer.post("/analyst/conversations").json()
        Model.script = [TOP_FIVE, TOP_FIVE]  # a wrong name is retried once
        not_yet = viewer.post(f"/analyst/conversations/{conversation['id']}/ask",
                              json={"question": QUESTION, "summarize": False}).json()  # fmt: skip
        assert not_yet["status"] == "unsupported"  # drafts are not official: nothing invented

        for made in (metric, dimension):
            assert (
                operator.post(f"/semantic/{made.json()['id']}/revisions/1/approve").status_code
                == 200
            )
        vocabulary = viewer.get("/analyst/vocabulary").json()
        assert [m["name"] for m in vocabulary["metrics"]] == ["Unidades vendidas"]

        # The question, in Spanish, with no code and no SQL.
        Model.script = [TOP_FIVE, "Producto C fue el más vendido en noviembre."]
        asked = viewer.post(
            f"/analyst/conversations/{conversation['id']}/ask", json={"question": QUESTION}
        )
        assert asked.status_code == 200, asked.text
        answer = asked.json()["answer"]
        assert answer["status"] == "answered"
        assert answer["result"]["rows"] == _expected("2026-11-01", "2026-11-30")
        assert [c["name"] for c in answer["result"]["columns"]] == ["Producto", "Unidades vendidas"]
        assert answer["period"] == {
            "start": "2026-11-01",
            "end": "2026-11-30",
            "label": "November 2026",
        }
        assert answer["chart"]["type"] == "bar"
        assert answer["explanation"][0] == (
            f"Unidades vendidas (units) = sum({ventas}.cantidad), approved revision 1."
        )
        assert (
            "Period: November 2026 (2026-11-01 to 2026-11-30), by the date in fecha; "
            "rows without a readable date are not counted." in answer["explanation"]
        )
        assert "The 5 with the highest Unidades vendidas." in answer["explanation"]
        assert answer["metrics"] == [{"name": "Unidades vendidas", "revision": 1,
                                      "formula": f"sum({ventas}.cantidad)", "unit": "units"}]  # fmt: skip
        assert answer["sources"][0]["dataset"] == ventas
        assert "LIMIT 5" in answer["query"]["sql"] and answer["query"]["checks"]
        assert answer["summary"] == "Producto C fue el más vendido en noviembre."
        # What the model got to interpret the question carries names, never values.
        assert all("Producto C" not in s for s in Model.sent if '"facts"' in s)

        # A follow-up refers to the earlier answer.
        last_month = {
            **TOP_FIVE,
            "plan": {**TOP_FIVE["plan"], "period": {"relative": "last_month"}},
        }
        Model.script = [last_month, "En octubre lideró otro producto."]
        follow = viewer.post(f"/analyst/conversations/{conversation['id']}/ask",
                             json={"question": "¿Y el mes pasado?"}).json()["answer"]  # fmt: skip
        assert follow["period"]["label"] == "October 2026"
        assert follow["result"]["rows"] == _expected("2026-10-01", "2026-10-31")
        facts = json.loads(Model.sent[-2])["facts"]
        assert facts["conversation"][-1] == {"question": QUESTION, "plan": answer["plan"]}

        # The conversation is kept, and it is the viewer's own.
        kept = viewer.get(f"/analyst/conversations/{conversation['id']}").json()
        assert [m["status"] for m in kept["messages"]] == ["unsupported", "answered", "answered"]
        assert kept["title"] == QUESTION[:80]
        assert other.get(f"/analyst/conversations/{conversation['id']}").status_code == 404
        assert other.get("/analyst/conversations").json() == []
        assert admin.get(f"/analyst/conversations/{conversation['id']}").status_code == 200

        # Every question is audited: who, when, what, which model, which SQL, how it went.
        assert viewer.get("/analyst/audit").status_code == 403
        audit = admin.get("/analyst/audit").json()
        assert [a["status"] for a in audit] == ["answered", "answered", "unsupported"]
        newest = audit[0]
        assert newest["username"] == "vera" and newest["question"] == "¿Y el mes pasado?"
        assert newest["model"] == "model-x" and newest["provider"] == "fake"
        assert newest["sql"].startswith("SELECT") and newest["rows"] == 5
        assert newest["details"]["checks"] and newest["details"]["interpretation"] == [last_month]
        assert set(newest["details"]["hashes"]) == {"plan", "sql", "result", "question"}

        # Deleting the conversation keeps its audit.
        deleted = viewer._go("DELETE", f"/analyst/conversations/{conversation['id']}")
        assert deleted.status_code == 204
        assert len(admin.get("/analyst/audit").json()) == 3

        # Without a model: a plan through the same checks (and the value of a metric).
        value = viewer.post(
            "/analyst/query", json={"plan": {"intent": "value", "metrics": ["Unidades vendidas"]}}
        )
        assert value.status_code == 200 and value.json()["result"]["rows"] == [
            [int(VENTAS.cantidad.sum())]
        ]
        invented = viewer.post(
            "/analyst/query", json={"plan": {"intent": "value", "metrics": ["Margen"]}}
        )
        assert invented.status_code == 422
        assert admin.get("/analyst/audit").json()[0]["status"] == "unsupported"


def test_who_may_ask(app, project, monkeypatch):
    with TestClient(app) as client:
        nobody = As(app, client, project, _user("nobody", "x"))
        assert nobody.post("/analyst/conversations").status_code == 403
        assert nobody.post("/analyst/query", json={"plan": {}}).status_code == 403


def test_a_failure_is_audited_and_answered_never_a_bare_500(app, project, monkeypatch):
    from ducta_server.analyst import agents
    from ducta_server.understand import suggest

    def boom(self, question, context):
        raise RuntimeError("Conversion Error: something DuckDB did not expect")

    monkeypatch.setattr(suggest, "provider_for", lambda root: (Model(), "fake"))
    monkeypatch.setattr(agents.DataAnalyst, "answer", boom)
    with TestClient(app) as client:
        viewer = As(app, client, project, _user("viewer", "vera"))
        admin = As(app, client, project, _user("admin", "root"))
        conversation = viewer.post("/analyst/conversations").json()
        blank = viewer.post(
            f"/analyst/conversations/{conversation['id']}/ask", json={"question": "   "}
        )
        assert blank.status_code == 422
        asked = viewer.post(
            f"/analyst/conversations/{conversation['id']}/ask", json={"question": "¿Ventas?"}
        )
        assert asked.status_code == 200
        assert (
            asked.json()["status"] == "error"
            and "Conversion Error" in asked.json()["answer"]["error"]
        )
        record = admin.get("/analyst/audit").json()[0]
        assert record["status"] == "error" and "Conversion Error" in record["error"]
