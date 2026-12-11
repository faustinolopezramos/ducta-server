"""A small sales project for the analyst: sales (dated), products and customers, with an
approved vocabulary built the way the server builds it."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
import pytest

from ducta_server.analyst import answering, vocabulary

TODAY = date(2026, 11, 15)

PRODUCTOS = pd.DataFrame(
    {"id": range(1, 9), "nombre": [f"Producto {c}" for c in "ABCDEFGH"], "familia": ["X", "Y"] * 4}
)
CLIENTES = pd.DataFrame(
    {
        "id": range(1, 6),
        "nombre": [f"Cliente {i}" for i in range(1, 6)],
        "region": ["Norte", "Sur", "Norte", "Este", "Sur"],
    }
)
_N = 400
VENTAS = pd.DataFrame(
    {
        "venta_id": range(1, _N + 1),
        # October and November 2026, and a few in November 2025 (for "previous year").
        "fecha": [
            datetime(2025, 11, 3) + timedelta(days=i % 20)
            if i % 10 == 0
            else datetime(2026, 10, 1) + timedelta(days=i % 45)
            for i in range(_N)
        ],
        "producto_id": [1 + (i * 3) % 8 for i in range(_N)],
        "cliente_id": [1 + i % 5 for i in range(_N)],
        "cantidad": [1 + (i * 7) % 5 for i in range(_N)],
        "importe": [round(10.0 + (i * 13) % 37, 2) for i in range(_N)],
        "estado": ["pagado", "pagado", "devuelto", "pagado"] * (_N // 4),
    }
)

CATALOG = """\
sources.ventas: {format: parquet, path: data/sources/ventas}
sources.productos: {format: parquet, path: data/sources/productos}
sources.clientes:
  format: parquet
  path: data/sources/clientes
  metadata: {pii: [nombre]}
"""


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "pipelines").mkdir(parents=True)
    (root / "ducta.yaml").write_text(
        "version: 2\nproject: proj\npaths: {input: data, output: output}\n", encoding="utf-8"
    )
    (root / "catalog.yaml").write_text(CATALOG, encoding="utf-8")
    for name, frame in (("ventas", VENTAS), ("productos", PRODUCTOS), ("clientes", CLIENTES)):
        target = root / "data" / "sources" / name
        target.mkdir(parents=True)
        frame.to_parquet(target / "part-0.parquet", index=False)
    return root


def _profile(frame: pd.DataFrame) -> Dict[str, Any]:
    from ducta import profile_dataset

    return {"profile": profile_dataset(frame).to_dict(), "fingerprint": None, "created_at": None}


def approved(kind: str, name: str, body: Dict[str, Any], revision: int = 1) -> Dict[str, Any]:
    return {
        "id": name, "kind": kind, "name": name, "state": "active",
        "approved_revision": revision, "approved": {"body": body}, "current": {"body": body},
    }  # fmt: skip


OBJECTS: List[Dict[str, Any]] = [
    approved(
        "metric",
        "Unidades vendidas",
        {
            "aggregation": "sum",
            "dataset": "sources.ventas",
            "column": "cantidad",
            "time_column": "fecha",
            "unit": "units",
            "synonyms": ["más vendidos"],
        },
    ),  # fmt: skip
    approved(
        "metric",
        "Ingresos",
        {
            "aggregation": "sum",
            "dataset": "sources.ventas",
            "column": "importe",
            "time_column": "fecha",
            "unit": "EUR",
            "filters": [{"column": "estado", "op": "!=", "value": "devuelto"}],
        },
    ),  # fmt: skip
    approved(
        "metric",
        "Pedidos",
        {
            "aggregation": "count",
            "dataset": "sources.ventas",
            "time_column": "fecha",
        },
    ),  # fmt: skip
    approved("metric", "Ticket medio", {"expression": "[Ingresos] / [Pedidos]", "unit": "EUR"}),
    approved("dimension", "Producto", {"dataset": "sources.productos", "column": "nombre"}),
    approved("dimension", "Región", {"dataset": "sources.clientes", "column": "region"}),
]
RELATIONSHIPS = [
    {"from_dataset": "sources.ventas", "from_column": "producto_id", "to_dataset": "sources.productos",
     "to_column": "id", "status": "confirmed", "cardinality": "many_to_one"},
    {"from_dataset": "sources.ventas", "from_column": "cliente_id", "to_dataset": "sources.clientes",
     "to_column": "id", "status": "confirmed", "cardinality": "many_to_one"},
]  # fmt: skip


@pytest.fixture
def vocab() -> vocabulary.Vocabulary:
    profiles = {
        "sources.ventas": _profile(VENTAS),
        "sources.productos": _profile(PRODUCTOS),
        "sources.clientes": _profile(CLIENTES),
    }
    return vocabulary.build(OBJECTS, RELATIONSHIPS, profiles, {"sources.clientes": ["nombre"]})


@pytest.fixture
def scope(project: Path, vocab: vocabulary.Vocabulary) -> answering.Scope:
    return answering.Scope(project_root=project, env="dev", vocabulary=vocab, today=TODAY)
