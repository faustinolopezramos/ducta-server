"""UNDERSTAND without the server: profiles, roles, keys, relationships."""

from __future__ import annotations

import pandas as pd
import pytest

from ducta_server.understand import discovery, profiles, reader
from ducta_server.understand.errors import NotFound, NotReadable, TooSlow

DATASETS = ("sources.clientes", "sources.productos", "sources.pedidos")


def _profiles(project):
    pii = {"sources.clientes": ["email", "nombre"]}
    return {d: profiles.measure(project, "dev", d, pii=pii.get(d, ())) for d in DATASETS}


class TestProfile:
    def test_describes_the_structure(self, project):
        p = profiles.measure(project, "dev", "sources.pedidos")
        assert p["row_count"] == 300 and p["column_count"] == 7 and not p["sampled"]
        columns = {c["name"]: c for c in p["columns"]}
        assert columns["fecha"]["kind"] == "temporal"
        assert columns["fecha"]["min_text"].startswith("2025-01-01")
        assert columns["importe"]["maximum"] == 90_000.0
        assert sum(b["count"] for b in columns["importe"]["histogram"]) == 300
        kinds = {a["kind"] for c in p["columns"] for a in c["anomalies"]}
        assert {"constant", "outliers"} <= kinds
        assert p["fingerprint"] and p["format"] == "parquet"

    def test_a_sample_is_said_and_the_count_stays_exact(self, project):
        p = profiles.measure(project, "dev", "sources.pedidos", sample_rows=50)
        assert p["row_count"] == 300 and p["sampled"] and p["sample_rows"] == 50

    def test_personal_data_values_are_never_kept(self, project):
        p = profiles.measure(project, "dev", "sources.clientes", pii=["EMAIL"])
        email = {c["name"]: c for c in p["columns"]}["email"]
        assert email["pii"] and email["top_values"] == {} and email["min_text"] is None
        assert email["null_count"] == 0 and email["distinct_count"] == 50  # shape stays

    def test_unknown_and_unreadable_datasets_say_why(self, project):
        with pytest.raises(NotFound):
            profiles.measure(project, "dev", "sources.nope")
        catalog = project / "catalog.yaml"
        catalog.write_text(
            catalog.read_text() + "gold.x: {format: delta, path: data/x}\n", encoding="utf-8"
        )
        (project / "data" / "x").mkdir()
        with pytest.raises(NotReadable, match="Delta"):
            profiles.measure(project, "dev", "gold.x")

    def test_the_fingerprint_follows_the_data(self, project):
        before = reader.locate(project, "dev", "sources.productos").fingerprint()
        assert before == reader.locate(project, "dev", "sources.productos").fingerprint()
        path = project / "data/sources/productos/part-0.parquet"
        pd.DataFrame({"codigo": ["X"]}).to_parquet(path)
        assert before != reader.locate(project, "dev", "sources.productos").fingerprint()


class TestReaderLimits:
    def test_only_the_given_files_can_be_read(self, project):
        files = reader.locate(project, "dev", "sources.productos")
        with reader.Reader([files]) as r:
            with pytest.raises(Exception, match="disabled by configuration"):
                r.con.execute("SELECT * FROM read_csv('/etc/hosts')").fetchall()
            with pytest.raises(Exception, match="locked"):
                r.con.execute("SET enable_external_access = true")

    def test_a_slow_query_is_stopped(self, project):
        files = reader.locate(project, "dev", "sources.productos")
        with reader.Reader([files], timeout=1) as r:
            with pytest.raises(TooSlow):
                r._run(lambda: r.con.execute("SELECT count(*) FROM range(100000000000)").fetchall())
            assert r.count() == 20  # the connection survives

    def test_a_column_not_in_the_dataset_is_refused(self, project):
        files = reader.locate(project, "dev", "sources.productos")
        with reader.Reader([files]) as r, pytest.raises(NotFound):
            r.distinct_count(0, ['codigo" FROM t0; --'])


class TestDiscovery:
    @pytest.fixture
    def found(self, project):
        return discovery.discover(project, "dev", _profiles(project))

    def test_roles(self, found):
        roles = {d: {c: r["role"] for c, r in cols.items()} for d, cols in found["roles"].items()}
        assert roles["sources.pedidos"] == {
            "pedido_id": "identifier", "cliente_id": "identifier", "producto": "category",
            "fecha": "date", "importe": "metric", "canal": "category", "estado": "category",
        }  # fmt: skip
        assert roles["sources.clientes"]["pais"] == "category"
        # Unique but made of words or addresses: names and emails are text, not keys.
        assert roles["sources.clientes"]["nombre"] == "text"
        assert roles["sources.clientes"]["email"] == "text"
        assert roles["sources.productos"]["precio"] == "metric"

    def test_keys(self, found):
        assert found["keys"]["sources.clientes"][0]["columns"] == ["id"]
        assert found["keys"]["sources.productos"][0]["columns"] == ["codigo"]
        assert found["keys"]["sources.pedidos"][0]["columns"] == ["pedido_id"]

    def test_relationships_have_confidence_and_evidence(self, found):
        rels = found["relationships"]
        to_clientes = discovery.find(rels, from_column="cliente_id", to_dataset="sources.clientes")
        to_productos = discovery.find(rels, from_column="producto", to_dataset="sources.productos")
        for rel in (to_clientes, to_productos):
            assert rel is not None and rel["confidence"] >= 0.8, rels
            assert rel["cardinality"] == "many_to_one" and rel["inclusion"] == 1.0
            assert "exist in" in rel["evidence"][0]

    def test_unrelated_id_columns_are_not_linked(self, found):
        rels = found["relationships"]
        assert discovery.find(rels, from_column="pedido_id", to_dataset="sources.clientes") is None
        assert (
            discovery.find(rels, from_dataset="sources.clientes", to_dataset="sources.pedidos")
            is None
        )

    def test_personal_data_columns_are_not_matched(self, found):
        assert not [r for r in found["relationships"] if r["from_column"] in ("email", "nombre")]


@pytest.mark.parametrize(
    "column, table, key, low",
    [
        ("cliente_id", "sources.clientes", "id", 1.0),
        ("id_pais", "ref.paises", "id", 1.0),
        ("customerId", "sales.customers", "id", 1.0),
        ("producto", "sources.productos", "codigo", 1.0),
        ("pedido_id", "sources.clientes", "id", 0.0),
    ],
)
def test_name_score(column, table, key, low):
    score = discovery.name_score(column, table, key)
    assert score >= low if low else score == 0.0


def test_a_composite_key_and_the_table_that_points_at_it(project):
    import pandas as pd

    lineas = pd.DataFrame(
        {"pedido": [1, 1, 2, 2, 3], "linea": [1, 2, 1, 2, 1], "cantidad": [3, 1, 2, 5, 1]}
    )
    devoluciones = pd.DataFrame(
        {"pedido": [1, 2, 2], "linea": [2, 1, 2], "motivo": ["a", "b", "c"]}
    )
    for name, frame in (("lineas", lineas), ("devoluciones", devoluciones)):
        (project / "data" / "sources" / name).mkdir()
        frame.to_parquet(project / "data" / "sources" / name / "part-0.parquet", index=False)
    catalog = project / "catalog.yaml"
    catalog.write_text(
        catalog.read_text()
        + "sources.lineas: {format: parquet, path: data/sources/lineas}\n"
        + "sources.devoluciones: {format: parquet, path: data/sources/devoluciones}\n",
        encoding="utf-8",
    )
    names = ("sources.lineas", "sources.devoluciones")
    found = discovery.discover(
        project, "dev", {d: profiles.measure(project, "dev", d) for d in names}
    )
    assert found["keys"]["sources.lineas"][0]["columns"] == ["pedido", "linea"]
    rel = discovery.find(
        found["relationships"], from_dataset="sources.devoluciones", to_dataset="sources.lineas"
    )
    assert rel is not None and rel["from_column"] == "pedido, linea" and rel["inclusion"] == 1.0
    assert rel["confidence"] >= 0.9
