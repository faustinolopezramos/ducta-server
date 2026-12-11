"""The read-only query engine: plans answered from the approved model, equal to pandas."""

from __future__ import annotations

import pandas as pd
import pytest

from ducta_server.analyst import answering
from ducta_server.analyst.errors import Ambiguous, Forbidden, Unsupported
from ducta_server.analyst.plan import parse_plan
from ducta_server.understand.errors import TooSlow
from tests.analyst.sales_support import CLIENTES, PRODUCTOS, TODAY, VENTAS

NOVEMBER = (VENTAS.fecha >= "2026-11-01") & (VENTAS.fecha < "2026-12-01")
OCTOBER = (VENTAS.fecha >= "2026-10-01") & (VENTAS.fecha < "2026-11-01")


def _answer(scope, **plan):
    return answering.answer_plan(parse_plan(plan), scope)


def _as_frame(answer) -> pd.DataFrame:
    return pd.DataFrame(
        answer["result"]["rows"], columns=[c["name"] for c in answer["result"]["columns"]]
    )


def test_top_five_products_this_month(scope):
    answer = _answer(scope, intent="ranking", metrics=["Unidades vendidas"], dimensions=["Producto"],
                     period={"relative": "this_month"}, limit=5)  # fmt: skip
    expected = (
        VENTAS[NOVEMBER]
        .merge(PRODUCTOS, left_on="producto_id", right_on="id")
        .groupby("nombre")
        .cantidad.sum()
        .sort_values(ascending=False)
        .head(5)
    )
    got = _as_frame(answer).set_index("Producto")["Unidades vendidas"]
    assert list(got.values) == list(expected.values)
    assert set(got.index) == set(expected.index) or got.values[-1] == expected.values[-1]
    assert answer["period"] == {
        "start": "2026-11-01",
        "end": "2026-11-30",
        "label": "November 2026",
    }
    assert answer["chart"] == {
        "type": "bar",
        "x": "Producto",
        "series": ["Unidades vendidas"],
        "horizontal": True,
    }
    assert answer["explanation"][0].startswith(
        "Unidades vendidas (units) = sum(sources.ventas.cantidad)"
    )
    assert any(
        "confirmed relationship producto_id = sources.productos.id" in line
        for line in answer["explanation"]
    )
    assert answer["query"]["sql"].startswith("SELECT") and "LIMIT 5" in answer["query"]["sql"]
    assert answer["sources"][0]["dataset"] == "sources.ventas"
    assert set(answer["hashes"]) == {"plan", "sql", "result"}
    assert "tables: sources.productos, sources.ventas" not in answer["query"]["checks"]
    assert "tables: sources.ventas, sources.productos" in answer["query"]["checks"]
    assert answer["warnings"] == ["November 2026 is not over: it counts the data up to 2026-11-15."]


def test_a_value_with_the_metrics_own_filter(scope):
    answer = _answer(scope, intent="value", metrics=["Ingresos"], period={"relative": "last_month"})
    expected = VENTAS[OCTOBER & (VENTAS.estado != "devuelto")].importe.sum()
    assert answer["result"]["rows"][0][0] == pytest.approx(expected)
    assert answer["chart"] is None  # one number: no chart
    assert (
        "Ingresos (EUR) = sum(sources.ventas.importe) where estado != 'devuelto'"
        in answer["explanation"][0]
    )


def test_a_derived_metric(scope):
    answer = _answer(
        scope, intent="value", metrics=["Ticket medio"], period={"relative": "this_month"}
    )
    month = VENTAS[NOVEMBER]
    expected = month[month.estado != "devuelto"].importe.sum() / len(month)
    assert answer["result"]["rows"][0][0] == pytest.approx(expected)
    assert any(
        line.startswith("Pedidos = count(sources.ventas rows)") for line in answer["explanation"]
    )


def test_a_trend_by_month(scope):
    answer = _answer(
        scope, intent="trend", metrics=["Unidades vendidas"], period={"relative": "this_year"}
    )
    expected = (
        VENTAS[VENTAS.fecha.dt.year == 2026].groupby(VENTAS.fecha.dt.to_period("M")).cantidad.sum()
    )
    assert [r[1] for r in answer["result"]["rows"]] == list(expected.values)
    assert [r[0] for r in answer["result"]["rows"]] == ["2026-10-01", "2026-11-01"]
    assert answer["chart"]["type"] == "line"


def test_products_selling_less_than_last_month(scope):
    answer = _answer(scope, intent="compare", metrics=["Unidades vendidas"], dimensions=["Producto"],
                     period={"relative": "this_month"}, compare_to="previous_period",
                     sort_by="change", order="asc")  # fmt: skip
    frame = _as_frame(answer)
    assert list(frame.columns) == ["Producto", "Unidades vendidas", "Unidades vendidas (previous)",
                                   "Unidades vendidas change %"]  # fmt: skip
    changes = [c for c in frame["Unidades vendidas change %"] if c is not None]
    assert changes == sorted(changes)
    merged = VENTAS.merge(PRODUCTOS, left_on="producto_id", right_on="id")
    first = frame.iloc[0]
    now = merged[NOVEMBER & (merged.nombre == first.Producto)].cantidad.sum()
    before = merged[OCTOBER & (merged.nombre == first.Producto)].cantidad.sum()
    assert first["Unidades vendidas change %"] == pytest.approx((now - before) / before * 100)
    assert answer["previous_period"]["label"] == "October 2026"
    assert any("a sum over a period without rows is 0" in line for line in answer["explanation"])
    assert answer["chart"]["series"] == ["Unidades vendidas", "Unidades vendidas (previous)"]


def test_a_share_is_a_pie_when_it_has_few_parts(scope):
    answer = _answer(scope, intent="share", metrics=["Ingresos"], dimensions=["Región"])
    frame = _as_frame(answer)
    assert frame["Ingresos share %"].sum() == pytest.approx(100)
    assert answer["chart"]["type"] == "pie"
    paid = VENTAS[VENTAS.estado != "devuelto"].merge(CLIENTES, left_on="cliente_id", right_on="id")
    assert dict(zip(frame["Región"], frame["Ingresos"], strict=False)) == pytest.approx(
        paid.groupby("region").importe.sum().to_dict()
    )


def test_a_filter_on_a_joined_dimension(scope):
    answer = _answer(scope, intent="value", metrics=["Pedidos"],
                     filters=[{"column": "Región", "op": "=", "value": "Norte"}])  # fmt: skip
    norte = CLIENTES[CLIENTES.region == "Norte"].id
    assert answer["result"]["rows"][0][0] == int(VENTAS.cliente_id.isin(norte).sum())
    assert answer["filters"] == ["Región = 'Norte'"]


def test_no_data_is_said_not_shown_as_zero(scope):
    answer = _answer(
        scope,
        intent="value",
        metrics=["Ingresos"],
        period={"start": "2020-01-01", "end": "2020-01-31"},
    )
    assert answer["result"]["rows"] == [[None]]
    assert answer["warnings"] == ["There is no data for Ingresos in January 2020."]


def test_nothing_is_invented(scope):
    with pytest.raises(Unsupported) as e:
        _answer(scope, intent="value", metrics=["Margen"])
    assert "no approved metric called 'Margen'" in e.value.message
    with pytest.raises(Unsupported) as e:
        _answer(scope, intent="breakdown", metrics=["Ingresos"], dimensions=["sucursal"])
    assert "no dimension or column called 'sucursal'" in e.value.message
    with pytest.raises(Unsupported) as e:
        _answer(scope, intent="value", metrics=["ingresos totales"])
    assert "Ingresos" in e.value.suggestions  # close names, never picked


def test_a_synonym_resolves_and_an_ambiguous_word_asks(scope):
    answer = _answer(scope, intent="value", metrics=["más vendidos"])
    assert answer["metrics"][0]["name"] == "Unidades vendidas"
    scope.vocabulary.terms["ventas"] = {"Ingresos", "Unidades vendidas"}
    with pytest.raises(Ambiguous) as e:
        _answer(scope, intent="value", metrics=["ventas"])
    assert e.value.options == ["Ingresos", "Unidades vendidas"]


def test_only_confirmed_relationships_join(scope):
    scope.vocabulary.relationships = [r for r in scope.vocabulary.relationships
                                      if r["to_dataset"] != "sources.productos"]  # fmt: skip
    with pytest.raises(Unsupported, match="confirm the relationship"):
        _answer(scope, intent="breakdown", metrics=["Ingresos"], dimensions=["Producto"])


def test_a_metric_without_a_date_cannot_be_placed_in_time(scope):
    scope.vocabulary.metrics["Ingresos"].body.pop("time_column")
    with pytest.raises(Unsupported, match="no date defined"):
        _answer(scope, intent="value", metrics=["Ingresos"], period={"relative": "this_month"})
    assert _answer(scope, intent="value", metrics=["Ingresos"])["period"] is None  # all the data


def test_personal_data_needs_its_permission(scope):
    with pytest.raises(Forbidden, match="personal data"):
        _answer(
            scope, intent="breakdown", metrics=["Ingresos"], dimensions=["sources.clientes.nombre"]
        )
    scope.can_read_pii = True
    answer = _answer(
        scope, intent="breakdown", metrics=["Ingresos"], dimensions=["sources.clientes.nombre"]
    )
    assert answer["personal_data"] is True and answer["result"]["row_count"] == 5


def test_a_slow_query_is_stopped_and_the_process_survives(project, monkeypatch):
    from ducta_server.understand import reader

    files = [reader.locate(project, "dev", "sources.ventas")]
    with reader.Reader(files, timeout=1) as rd:
        with pytest.raises(TooSlow, match="longer than 1 s"):
            rd.select("SELECT count(*) FROM range(100000000000) a, range(1000) b", 1)
        assert rd.select("SELECT count(*) FROM t0", 1)[1] == [(400,)]


def test_a_query_over_the_memory_limit_fails_cleanly(project, monkeypatch):
    from ducta_server.understand import reader

    monkeypatch.setenv("DUCTA_UNDERSTAND_MEMORY_MB", "16")
    files = [reader.locate(project, "dev", "sources.ventas")]
    with reader.Reader(files) as rd:
        with pytest.raises(TooSlow, match="more than 16 MB"):
            rd.select("SELECT list(range) FROM range(50000000)", 1)
        assert rd.select("SELECT count(*) FROM t0", 1)[1] == [(400,)]


# ── review fixes ─────────────────────────────────────────────────────────────


def test_sorting_by_a_dimension_runs_a_to_z_unless_asked(scope):
    plan = dict(
        intent="breakdown", metrics=["Pedidos"], dimensions=["Producto"], sort_by="dimension"
    )
    names = [r[0] for r in _answer(scope, **plan)["result"]["rows"]]
    assert names == sorted(names)
    names = [r[0] for r in _answer(scope, **plan, order="asc")["result"]["rows"]]
    assert names == sorted(names)
    names = [r[0] for r in _answer(scope, **plan, order="desc")["result"]["rows"]]
    assert names == sorted(names, reverse=True)


def test_a_column_name_in_two_linked_tables_is_never_guessed(scope):
    with pytest.raises(Unsupported) as e:
        _answer(scope, intent="breakdown", metrics=["Pedidos"], dimensions=["nombre"])
    assert set(e.value.suggestions) == {"sources.productos.nombre", "sources.clientes.nombre"}


def test_output_names_never_repeat(scope):
    scope.can_read_pii = True
    answer = _answer(scope, intent="breakdown", metrics=["Pedidos", "más vendidos", "Unidades vendidas"],
                     dimensions=["sources.productos.nombre", "sources.clientes.nombre"])  # fmt: skip
    names = [c["name"] for c in answer["result"]["columns"]]
    assert names == ["nombre", "nombre (clientes)", "Pedidos", "Unidades vendidas"]


def test_a_column_approved_as_personal_data_is_personal_at_once(project):
    from ducta_server.analyst import vocabulary
    from tests.analyst.sales_support import OBJECTS, RELATIONSHIPS, _profile, approved

    objects = OBJECTS + [approved("column", "familia", {"dataset": "sources.productos", "column": "familia",
                                                         "classification": "pii"})]  # fmt: skip
    profiles = {"sources.ventas": _profile(VENTAS), "sources.productos": _profile(PRODUCTOS),
                "sources.clientes": _profile(CLIENTES)}  # fmt: skip
    vocab = vocabulary.build(objects, RELATIONSHIPS, profiles, {})
    scope = answering.Scope(project_root=project, env="dev", vocabulary=vocab, today=TODAY)
    with pytest.raises(Forbidden, match="personal data"):
        _answer(
            scope, intent="breakdown", metrics=["Pedidos"], dimensions=["sources.productos.familia"]
        )


def test_a_join_whose_key_now_repeats_is_refused(scope, project):
    target = project / "data" / "sources" / "productos" / "part-1.parquet"
    PRODUCTOS.head(2).to_parquet(target, index=False)  # ids 1 and 2 now appear twice
    with pytest.raises(Unsupported, match="no longer identifies one row"):
        _answer(scope, intent="breakdown", metrics=["Unidades vendidas"], dimensions=["Producto"])


def test_the_checks_say_the_join_keys_are_unique(scope):
    answer = _answer(scope, intent="breakdown", metrics=["Pedidos"], dimensions=["Producto"])
    assert "sources.productos: id is unique" in answer["query"]["checks"]
