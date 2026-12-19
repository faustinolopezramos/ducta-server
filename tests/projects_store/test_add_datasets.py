"""V2ProjectStore.add_datasets: new catalog entries in one validated transaction."""

from __future__ import annotations

from pathlib import Path

import pytest
from ducta.console.cli import UnifiedCLI

from ducta_server.projects.store.store import V2ProjectStore


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "shop"
    assert UnifiedCLI().run(["init", "project", "--name", "shop", "--path", str(root)]) == 0
    return root


def test_a_new_dataset_is_declared_and_existing_ones_are_left_alone(project: Path):
    store = V2ProjectStore.detect(project)
    before = set(store.project().catalog)
    added = store.add_datasets(
        {"sources.sales": {"format": "parquet", "path": "data/sources/sales/sales"}}
    )
    assert added == ["sources.sales"]
    catalog = store.project().catalog
    assert set(catalog) == before | {"sources.sales"}
    assert store.add_datasets({"sources.sales": {"format": "csv", "path": "x"}}) == []
    assert store.project().catalog["sources.sales"].format == "parquet"


def test_an_invalid_entry_leaves_the_catalog_as_it_was(project: Path):
    store = V2ProjectStore.detect(project)
    files = {p: p.read_text() for p in project.rglob("catalog*.yaml")}
    with pytest.raises(Exception):  # noqa: B017 — the project's own validation error
        store.add_datasets({"sources.bad": {"path": "no/format"}})
    assert {p: p.read_text() for p in project.rglob("catalog*.yaml")} == files


def test_update_merges_into_a_declared_dataset_and_keeps_the_rest(project: Path):
    store = V2ProjectStore.detect(project)
    store.add_datasets(
        {
            "sources.sales": {
                "format": "parquet",
                "path": "data/sources/sales/sales",
                "metadata": {"owner": "ana", "tags": ["imported"]},
            }
        }
    )
    assert store.update_datasets(
        {
            "sources.sales": {
                "description": "Monthly sales",
                "metadata": {"pii": ["email"], "columns": {"amount": "Invoiced, tax included"}},
            }
        }
    ) == ["sources.sales"]
    entry = store.project().catalog["sources.sales"]
    assert entry.description == "Monthly sales"
    assert entry.metadata["owner"] == "ana" and entry.metadata["tags"] == ["imported"]
    assert entry.metadata["pii"] == ["email"]
    assert entry.metadata["columns"] == {"amount": "Invoiced, tax included"}


def test_update_refuses_an_undeclared_dataset_and_an_invalid_result(project: Path):
    store = V2ProjectStore.detect(project)
    with pytest.raises(KeyError, match="sources.nope"):
        store.update_datasets({"sources.nope": {"description": "x"}})
    name = next(iter(store.project().catalog))
    files = {p: p.read_text() for p in project.rglob("catalog*.yaml")}
    with pytest.raises(Exception):  # noqa: B017 — the project's own validation error
        store.update_datasets({name: {"metadata": {"pii": "not a list"}}})
    assert {p: p.read_text() for p in project.rglob("catalog*.yaml")} == files


def test_remove_datasets_takes_them_out_of_the_file_that_declares_them(tmp_path):
    from ducta import TemplateGenerator, TemplateType

    from ducta_server.engine.edit import V2ProjectStore

    root = tmp_path / "p"
    TemplateGenerator(root).generate_project(TemplateType.MEDALLION_BASIC, "p")
    store = V2ProjectStore.detect(root)
    assert store is not None
    store.add_datasets({"sources.a": {"format": "parquet", "path": "data/sources/a"},
                        "sources.b": {"format": "parquet", "path": "data/sources/b"}})  # fmt: skip
    assert store.remove_datasets(["sources.a", "sources.unknown"]) == ["sources.a"]
    catalog = store.project().catalog
    assert "sources.a" not in catalog and "sources.b" in catalog
    assert store.remove_datasets([]) == []
