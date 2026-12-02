"""A Ducta project with three related tables (clientes, pedidos, productos) as Parquet."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest


def write_tables(root: Path) -> None:
    data = root / "data" / "sources"
    clientes = pd.DataFrame(
        {
            "id": range(1, 51),
            "nombre": [f"Cliente {i}" for i in range(1, 51)],
            "email": [f"c{i}@example.com" for i in range(1, 51)],
            "pais": ["ES", "MX", "AR", "CO", "CL"] * 10,
        }
    )
    productos = pd.DataFrame(
        {
            "codigo": [f"P{i:03d}" for i in range(1, 21)],
            "descripcion": [f"Producto {i}" for i in range(1, 21)],
            "precio": [float(5 + i) for i in range(20)],
        }
    )
    n = 300
    pedidos = pd.DataFrame(
        {
            "pedido_id": range(1000, 1000 + n),
            "cliente_id": [1 + (i * 7) % 50 for i in range(n)],
            "producto": [f"P{1 + (i * 3) % 20:03d}" for i in range(n)],
            "fecha": pd.date_range("2025-01-01", periods=n, freq="D"),
            "importe": [10.0 + (i % 13) for i in range(n - 1)] + [90_000.0],
            "canal": ["web"] * n,
            "estado": ["pagado", "devuelto", "pagado"] * 100,
        }
    )
    for name, frame in (("clientes", clientes), ("productos", productos), ("pedidos", pedidos)):
        target = data / name
        target.mkdir(parents=True)
        frame.to_parquet(target / "part-0.parquet", index=False)


CATALOG = """\
sources.clientes:
  format: parquet
  path: data/sources/clientes
  description: Customers
  metadata: {pii: [email, nombre]}
sources.productos: {format: parquet, path: data/sources/productos}
sources.pedidos: {format: parquet, path: data/sources/pedidos}
"""


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "pipelines").mkdir(parents=True)
    (root / "ducta.yaml").write_text(
        "version: 2\nproject: proj\npaths: {input: data, output: output}\n", encoding="utf-8"
    )
    (root / "catalog.yaml").write_text(CATALOG, encoding="utf-8")
    write_tables(root)
    return root
