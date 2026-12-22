"""The web app's dependency map is the engine's graph (``ducta.project_graph``).

The server used to read every node's inputs and outputs itself to draw the map; the
same rule lives in Ducta, so the two could drift apart. These tests pin the map to
what the engine says on a hybrid project with a lookup, a stream read by a batch
pipeline and a declared ``after``.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from ducta_server.server.services.dependency_graph import build_dependency_graph
from ducta_server.server.services.project import ProjectService

REPORT = """\
description: Reports on what the stream wrote
requires_dates: false
nodes:
  report:
    run: pipelines.orders:build_products
    inputs: {products_raw: gold.shop.orders_enriched}
    outputs: [gold.shop.report]
  audit:
    run: pipelines.orders:build_products
    inputs: {products_raw: silver.shop.products}
    outputs: [gold.shop.audit]
    after: [report]
"""


@pytest.fixture
def project(tmp_path: Path) -> Path:
    from ducta import TemplateGenerator, TemplateType

    root = tmp_path / "shop"
    TemplateGenerator(root).generate_project(TemplateType.HYBRID_BASIC, "shop")
    (root / "pipelines" / "report.yaml").write_text(textwrap.dedent(REPORT))
    with open(root / "catalog.yaml", "a") as catalog:
        catalog.write("gold.shop.report: {format: parquet}\ngold.shop.audit: {format: parquet}\n")
    return root


def _graph(root: Path):
    svc = ProjectService(root)
    specs = svc.list_project_pipelines(root.name)
    return build_dependency_graph(svc.store(root.name).project(), specs)


def _edges(edges):
    return sorted(
        (e.from_pipeline, e.from_node, e.to_pipeline, e.to_node, e.dataset, e.kind) for e in edges
    )


def test_every_kind_of_edge_is_on_the_map(project):
    pipelines, edges = _graph(project)

    assert sorted(pipelines) == ["orders", "report"]
    assert _edges(edges) == [
        # a stream's lookup waits for the batch node that writes it
        ("orders", "build_products", "orders", "enrich_orders", "silver.shop.products", "dataset"),
        # a dataset that crosses pipelines, from the node that writes it to each reader
        ("orders", "build_products", "report", "audit", "silver.shop.products", "dataset"),
        ("orders", "enrich_orders", "report", "report", "gold.shop.orders_enriched", "dataset"),
        # declared in the file
        ("report", "report", "report", "audit", None, "explicit"),
    ]


def test_the_map_is_the_engines_graph(project):
    import ducta

    _, edges = _graph(project)
    engine = ducta.project_graph(ducta.validate_project(project, None))["pipelines"]

    within = {(e.from_node, e.to_node) for e in edges if e.from_pipeline == e.to_pipeline}
    across = {(e.from_pipeline, e.to_pipeline) for e in edges if e.from_pipeline != e.to_pipeline}
    assert within == {
        (edge["source"], node)
        for entry in engine.values()
        for node, waits in entry["nodes"].items()
        for edge in waits
    }
    assert across == {
        (edge["source"], p) for p, entry in engine.items() for edge in entry["depends_on"]
    }
