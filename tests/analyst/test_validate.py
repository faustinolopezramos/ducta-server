"""The analyst's SQL check is Ducta's (``ducta_server.data.sql_select``, tested in this
``tests/gate/query/test_sql_select.py``); here, only that its refusals become the analyst's
errors, and that UNDERSTAND's reader stays locked."""

from __future__ import annotations

import pytest

from ducta_server.analyst.errors import Forbidden, Refused
from ducta_server.analyst.validate import validate

TABLES = {"t0": {"importe", "email"}}
PII = {"t0": {"email"}}


def test_refusals_become_the_analysts_errors():
    with pytest.raises(Refused, match="Only a SELECT"):
        validate("DROP TABLE t0", TABLES, pii=PII)
    with pytest.raises(Forbidden, match="personal data"):
        validate("SELECT email FROM t0", TABLES, pii=PII)
    assert validate("SELECT importe FROM t0", TABLES, pii=PII, max_rows=5).limit == 5


def test_the_reader_is_locked_even_if_a_query_got_past_validation(project):
    """Defence in depth: the connection itself cannot read other files or change limits."""
    from ducta_server.understand import reader

    files = [reader.locate(project, "dev", "sources.ventas")]
    with reader.Reader(files) as rd:
        for sql in (
            "SELECT * FROM read_csv('/etc/passwd')",
            "SET enable_external_access = true",
            "SET memory_limit = '64GB'",
        ):
            with pytest.raises(Exception):  # noqa: B017 — DuckDB's own error types
                rd.select(sql, 10)
        assert rd.select("SELECT count(*) FROM t0", 10)[1] == [(400,)]
