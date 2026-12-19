"""
Copyright (C) 2024-2026 Faustino Lopez Ramos

This file is part of ducta_server.

Licensed under the Apache License, Version 2.0 (the "License"); you may not
use this file except in compliance with the License. You may obtain a copy
of the License at

    https://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
License for the specific language governing permissions and limitations
under the License.

SPDX-License-Identifier: Apache-2.0

SQL safety, the allowlist policy: what a read-only question may run over the query
service (``ducta_server.data.query.QueryReader``). It is the counterpart of the denylist Ducta applies to the SQL
of pipelines: a pipeline may transform data, a question may only read it, so the two
policies are separate and a question is held to the stricter one.

The allowlist, over the parsed SQL tree, applied to every query before it runs,
whoever wrote it:

* exactly one statement, a ``SELECT``;
* tables: only the views of the datasets the question may read, no schema, no file,
  no table function;
* columns: only columns of those views; personal data only when the caller allows it;
* functions: an explicit list; anything else is refused, including every file,
  network or system function;
* joins match rows by an equality between columns (no cross product, not even
  ``ON TRUE``) and are at most :data:`MAX_JOINS`;
* a ``LIMIT`` is always there, never above the cap.

What runs is the tree rendered again, not the text that came in.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Mapping, Set, Tuple

import sqlglot
from ducta import IOManagerError
from sqlglot import exp
from sqlglot.errors import ParseError


class SQLRefused(IOManagerError):
    """A query the allowlist refuses; the message says the first reason."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class SQLForbidden(SQLRefused):
    """A query that would read personal data without the right to."""


DIALECT = "duckdb"
MAX_JOINS = 3

_FUNCTION_NAMES = (
    # aggregates
    "Sum", "Avg", "Min", "Max", "Count", "Median", "Stddev", "StddevSamp", "StddevPop",
    "Variance", "VariancePop",
    # conditional and null handling
    "Case", "If", "Nullif", "Coalesce", "Greatest", "Least",
    # types, numbers, text
    "Cast", "TryCast", "Round", "Abs", "Floor", "Ceil", "Trim", "Lower", "Upper", "Length",
    # dates
    "TimestampTrunc", "DateTrunc", "Extract", "Year", "Month", "Quarter", "Day", "Week",
)  # fmt: skip
#: Function node classes a query may use; looked up by name so a sqlglot version that
#: lacks one simply does not allow it.
ALLOWED_FUNCTIONS: Tuple[type, ...] = tuple(
    getattr(exp, n) for n in _FUNCTION_NAMES if isinstance(getattr(exp, n, None), type)
)

#: AND / OR are function nodes to sqlglot; they are logic, not functions.
_ALLOWED_NODES: Tuple[type, ...] = ALLOWED_FUNCTIONS + (exp.Connector,)

_FORBIDDEN_NAMES = (
    "DDL", "DML", "Command", "Set", "Pragma", "Copy", "Attach", "Detach", "Install",
    "Use", "Transaction", "Commit", "Rollback", "Merge", "Describe", "Show", "Placeholder",
    "Parameter", "Into",
)  # fmt: skip
_FORBIDDEN: Tuple[type, ...] = tuple(
    getattr(exp, n) for n in _FORBIDDEN_NAMES if isinstance(getattr(exp, n, None), type)
)


@dataclass
class Validated:
    """The query that may run, and what was checked."""

    sql: str
    limit: int
    checks: List[str] = field(default_factory=list)
    tables: List[str] = field(default_factory=list)
    functions: List[str] = field(default_factory=list)


def _parse(sql: str) -> exp.Expr:
    try:
        statements = [s for s in sqlglot.parse(sql, read=DIALECT) if s is not None]
    except ParseError as e:
        raise SQLRefused(f"The query does not parse: {str(e).splitlines()[0][:200]}") from e
    if len(statements) != 1:
        raise SQLRefused(f"One statement is allowed; this has {len(statements)}.")
    return statements[0]


def _joins_on_columns(join: exp.Join) -> bool:
    """Whether *join* matches rows by their values: ``USING``, or an ``ON`` with an
    equality that has a column on each side. ``ON TRUE`` or ``ON 1 = 1`` is a cross
    product with a condition written next to it."""
    if join.args.get("using"):
        return True
    on = join.args.get("on")
    if on is None:
        return False
    return any(
        eq.this.find(exp.Column) is not None and eq.expression.find(exp.Column) is not None
        for eq in on.find_all(exp.EQ)
    )


def validate_select(
    sql: str,
    tables: Mapping[str, Set[str]],
    *,
    pii: Mapping[str, Set[str]] | None = None,
    can_read_pii: bool = False,
    max_rows: int = 1000,
    labels: Mapping[str, str] | None = None,
) -> Validated:
    """*sql* checked against the allowlist; raises :class:`SQLRefused` (or
    :class:`SQLForbidden` for personal data) with the first reason.

    *tables* is ``{view name: column names}``; *pii* is ``{view name: personal columns}``;
    *labels* names the views in the checks a person reads (``{"t0": "sources.ventas"}``).
    """
    tree = _parse(sql)
    if not isinstance(tree, exp.Select):
        raise SQLRefused(f"Only a SELECT may run; this is {type(tree).__name__.upper()}.")
    lowered = {t: {c.lower() for c in cols} for t, cols in tables.items()}
    personal = {t: {c.lower() for c in cols} for t, cols in (pii or {}).items()}

    for node in tree.walk():
        if isinstance(node, _FORBIDDEN):
            raise SQLRefused(f"{type(node).__name__.upper()} is not allowed in a query.")
        if isinstance(node, exp.Func) and not isinstance(node, _ALLOWED_NODES):
            name = node.name if isinstance(node, exp.Anonymous) else node.sql_name()
            raise SQLRefused(f"The function {name.upper()} is not allowed in a query.")

    ctes = {c.alias_or_name for c in tree.find_all(exp.CTE)}
    aliases: Dict[str, str] = {}
    used: List[str] = []
    for table in tree.find_all(exp.Table):
        if (
            not isinstance(table.this, exp.Identifier)
            or table.args.get("db")
            or table.args.get("catalog")
        ):
            raise SQLRefused(f"'{table.sql(dialect=DIALECT)}' is not a table of this question.")
        name = table.name
        if name not in lowered and name not in ctes:
            raise SQLRefused(f"'{name}' is not a table of this question.")
        aliases[table.alias_or_name] = name
        if name in lowered:
            used.append(name)

    # A table's name used as a column is the whole row in DuckDB (a struct, PII included).
    relations = {n.lower() for n in aliases} | {c.lower() for c in ctes}
    # Output names (ORDER BY "Total") are the aliases the query gives, nothing else.
    outputs = {s.alias.lower() for s in tree.expressions if isinstance(s, exp.Alias)}
    for star in tree.find_all(exp.Star):
        if not isinstance(star.parent, exp.Count):
            raise SQLRefused("SELECT * is not allowed; name the columns.")
    for column in tree.find_all(exp.Column):
        if isinstance(column.this, exp.Star):
            raise SQLRefused("SELECT * is not allowed; name the columns.")
        name = column.name.lower()
        qualifier = column.table
        if qualifier:
            table_name = aliases.get(qualifier)
            if table_name is None:
                raise SQLRefused(f"'{qualifier}' is not a table of this question.")
            if table_name in ctes:
                continue
            candidates = [table_name]
            if name not in lowered[table_name]:
                raise SQLRefused(f"'{column.name}' is not a column of {table_name}.")
        else:
            candidates = [t for t in used if name in lowered[t]]
            if not candidates and name in relations:
                raise SQLRefused(f"'{column.name}' names a table, not a column.")
            if not candidates and name not in outputs:
                raise SQLRefused(f"'{column.name}' is not a column of this question's tables.")
        if not can_read_pii and any(name in personal.get(t, set()) for t in candidates):
            raise SQLForbidden(
                f"'{column.name}' holds personal data (it takes the data.read.pii permission)."
            )

    joins = list(tree.find_all(exp.Join))
    if len(joins) > MAX_JOINS:
        raise SQLRefused(f"At most {MAX_JOINS} joins are allowed; this has {len(joins)}.")
    for join in joins:
        if not _joins_on_columns(join):
            raise SQLRefused("A join without a condition (a cross product) is not allowed.")

    limit = max_rows
    given = tree.args.get("limit")
    if given is not None:
        value = given.expression if isinstance(given, exp.Limit) else None
        if not isinstance(value, exp.Literal) or not value.is_int:
            raise SQLRefused("LIMIT must be a whole number.")
        limit = min(int(value.this), max_rows)
    if tree.args.get("offset") is not None:
        raise SQLRefused("OFFSET is not allowed.")
    tree.limit(limit, copy=False)

    functions = sorted(
        {type(n).__name__.upper() for n in tree.walk() if isinstance(n, ALLOWED_FUNCTIONS)}
    )
    checks = [
        "one SELECT statement",
        f"tables: {', '.join((labels or {}).get(t, t) for t in sorted(set(used)))}",
        f"functions: {', '.join(functions) or 'none'}",
        f"joins: {len(joins)} of at most {MAX_JOINS}, each with a condition",
        "personal data: allowed" if can_read_pii else "personal data: not used",
        f"LIMIT {limit}",
    ]
    return Validated(
        sql=tree.sql(dialect=DIALECT, comments=False),
        limit=limit,
        checks=checks,
        tables=sorted(set(used)),
        functions=functions,
    )
