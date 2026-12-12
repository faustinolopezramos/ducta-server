"""The allowlist policy for read-only questions: what may run, and what never does."""

from __future__ import annotations

import pytest

from ducta_server.data.sql_select import SQLForbidden, SQLRefused, validate_select

TABLES = {"t0": {"fecha", "producto_id", "importe", "email"}, "t1": {"id", "nombre"}}
PII = {"t0": {"email"}}


def _ok(sql: str, **kw):
    return validate_select(sql, TABLES, pii=PII, **kw)


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO t0 VALUES (1)",
        "UPDATE t0 SET importe = 0",
        "DELETE FROM t0",
        "CREATE TABLE x AS SELECT 1",
        "DROP TABLE t0",
        "ALTER TABLE t0 ADD COLUMN x INT",
        "COPY t0 TO 'out.csv'",
        "ATTACH 'other.db'",
        "INSTALL httpfs",
        "LOAD httpfs",
        "PRAGMA database_list",
        "SET threads = 64",
        "CALL pragma_version()",
        "SELECT 1; DROP TABLE t0",
        "SELECT importe FROM t0; SELECT 2",
        "SELECT * FROM read_csv('/etc/passwd')",
        "SELECT * FROM read_parquet('s3://bucket/x.parquet')",
        "SELECT * FROM 's3://bucket/x.parquet'",
        "SELECT * FROM '/etc/passwd'",
        "SELECT importe FROM other_table",
        "SELECT importe FROM main.t0",
        "SELECT getenv('HOME')",
        "SELECT read_text('/etc/hosts')",
        "SELECT importe FROM t0 WHERE importe > (SELECT max(x) FROM read_csv('/x.csv'))",
        "SELECT * FROM t0",
        "SELECT t0.importe FROM t0, t1",
        "SELECT a.importe FROM t0 AS a CROSS JOIN t1 AS b",
        "SELECT a.importe FROM t0 AS a JOIN t1 AS b ON TRUE",
        "SELECT a.importe FROM t0 AS a JOIN t1 AS b ON 1 = 1",
        "SELECT a.importe FROM t0 AS a JOIN t1 AS b ON a.importe > 0",
        "SELECT a.importe FROM t0 AS a JOIN t1 AS b ON a.producto_id = 5",
        "SELECT importe, nada FROM t0",
        "SELECT importe FROM t0 LIMIT 10 OFFSET 5",
        "SELECT importe FROM t0 LIMIT $1",
        "SELECT importe FROM t0 /* ; DROP TABLE t0 */ UNION SELECT 1",
    ],
)
def test_refused(sql):
    with pytest.raises(SQLRefused):
        _ok(sql)


def test_personal_data_takes_the_permission():
    with pytest.raises(SQLForbidden, match="personal data"):
        _ok("SELECT email, count(*) FROM t0 GROUP BY email")
    assert _ok("SELECT email, count(*) AS n FROM t0 GROUP BY email", can_read_pii=True)


def test_a_limit_is_always_there_and_never_above_the_cap():
    assert _ok("SELECT importe FROM t0", max_rows=50).sql.endswith("LIMIT 50")
    assert _ok("SELECT importe FROM t0 LIMIT 100000", max_rows=50).limit == 50
    assert _ok("SELECT importe FROM t0 LIMIT 7", max_rows=50).limit == 7


def test_what_runs_is_the_tree_rendered_again_without_comments():
    checked = _ok("SELECT importe /* hello */ FROM t0 -- bye")
    assert "hello" not in checked.sql and "bye" not in checked.sql
    assert checked.checks[0] == "one SELECT statement"


def test_an_analytic_query_passes():
    checked = _ok(
        'SELECT "j"."nombre" AS "Producto", SUM(CASE WHEN "b"."importe" > 0 THEN "b"."importe" END) '
        'AS "Total" FROM t0 AS b LEFT JOIN t1 AS j ON TRIM(CAST(b.producto_id AS TEXT)) = '
        "TRIM(CAST(j.id AS TEXT)) WHERE TRY_CAST(b.fecha AS TIMESTAMP) >= CAST('2026-01-01' AS TIMESTAMP) "
        'GROUP BY "j"."nombre" ORDER BY "Total" DESC LIMIT 5'
    )
    assert checked.tables == ["t0", "t1"]
    assert "SUM" in checked.functions and checked.limit == 5


def test_a_join_on_an_equality_of_columns_is_allowed():
    assert _ok("SELECT a.importe FROM t0 AS a JOIN t1 AS b ON a.producto_id = b.id")
    assert _ok(
        "SELECT a.importe FROM t0 AS a JOIN t1 AS b ON a.producto_id = b.id AND b.nombre = 'x'"
    )


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT t0 AS t0 FROM t0",
        "SELECT CAST(t0 AS VARCHAR) AS t0 FROM t0",
        "SELECT LOWER(CAST(x AS VARCHAR)) AS x FROM t0 AS x",
    ],
)
def test_a_table_name_is_not_a_column(sql):
    # In DuckDB it is the whole row as a struct, personal columns included.
    with pytest.raises(SQLRefused, match="names a table"):
        _ok(sql)
