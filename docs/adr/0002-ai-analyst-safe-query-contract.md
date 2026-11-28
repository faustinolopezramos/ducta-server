# ADR 0002 — AI ANALYST: the safe-query contract

- Status: **proposed** (2026-11-27)
- Applies from phase F1 (query engine) and F4 (AI ANALYST)

## Context

ducta_ai answers business questions asked in natural language. A model takes
part in every question at run time, which Ducta never allowed (its AI only
writes files a person applies). The rules set for the product: never run code a
model wrote; analytic queries read-only by default; validation, resource limits
and permission checks; any AI provider; small and large companies.

## Decision

### 1. The model plans, ducta_ai executes

- The model answers with a **structured plan** (JSON validated against a schema):
  the metric(s), dimensions, filters, time grain, ordering and limit, named in
  terms of the workspace's semantic model (F3).
- ducta_ai compiles the plan to SQL **deterministically** (sqlglot AST, never
  string concatenation of model text).
- A model-written SQL string is accepted only as a fallback, only after it parses
  to an AST that passes the same allowlist as compiled SQL (point 2). It is never
  executed as text that was not re-rendered from that AST.
- No Python, shell, or any other code from a model is ever executed.

### 2. Query validation — allowlist, not denylist

Ducta's `gate/sql.py` `SQLSanitizer` is a denylist tuned for Spark pipeline SQL
written by engineers. Model SQL needs an allowlist over the parsed AST:

- exactly one statement, a `SELECT` (CTEs and subqueries allowed);
- tables: only datasets of the workspace the user may read;
- columns: only columns of those datasets; PII columns only with the PII permission;
- functions: an explicit list (aggregates, date, string, math, conditional);
  anything else is refused, including every file, network, or system function;
- a `LIMIT` is always present (added, or lowered to the cap);
- no `COPY`, `ATTACH`, `INSTALL`, `LOAD`, `PRAGMA`, `SET`, `CALL`, DDL or DML.

sqlglot and the comment/multi-statement helpers of Ducta's sanitizer are reused;
the allowlist is new code because the existing class has the opposite model.

### 3. Execution limits

- Default engine: DuckDB, embedded, **read-only** connection.
- Datasets are exposed as views by ducta_ai before the user's query runs; then
  `enable_external_access = false` and `lock_configuration = true`, so a query
  cannot read other files or change limits.
- `memory_limit`, `threads`, a wall-clock timeout (`interrupt()`), and a cap on
  returned rows and bytes, configurable per workspace with safe defaults.
- Spark / Databricks are later back ends behind the same engine interface, with
  the same validation; Ducta pipelines prepare and certify the datasets.

### 4. What a model sees

- Default: schema, descriptions, semantic model, profiling **statistics**, and
  **aggregated** results needed to explain an answer.
- Raw rows: never by default; a workspace admin may enable samples, per workspace,
  with PII columns always masked.
- Credentials and connection strings never (Ducta's `redaction` is reused).
- The UI says which provider receives what, and whether it is local.

### 5. Trust

- Every question is audited: who, when, question, plan, final SQL, datasets,
  provider/model, rows returned, duration, outcome.
- Every answer carries an **answer certificate**: hashes of question, plan, SQL
  and result, the Ducta run certificates of the datasets it read, and the model.
  Signing reuses Ducta's certificate signing scheme (HMAC-SHA256).
- Permissions: per workspace and dataset (F6 makes them per-user-per-workspace;
  until then the analyst is single-tenant).

## Acceptance tests (F1/F4)

- Refused: `INSERT`, `UPDATE`, `DELETE`, `CREATE`, `DROP`, `COPY`, `ATTACH`,
  `INSTALL`, `LOAD`, `PRAGMA`, `SET`, two statements, `read_csv('/etc/passwd')`,
  `read_parquet('s3://…')`, a table outside the workspace, a PII column without
  permission, an unlisted function, a comment-smuggled statement.
- A query over the time limit is interrupted and reported, the process survives.
- A query over the memory limit fails cleanly.
- A query without `LIMIT` gets the cap; one above it is lowered.
- Results equal pandas on the reference datasets.
- A provider swap (Ollama ↔ Anthropic ↔ OpenAI-compatible) changes no code path
  outside `ducta_ai.ai.providers`.
- The audit record and answer certificate exist for every answered and every
  refused question.

## Consequences

- A runtime model call per question: cost and latency are visible per answer.
- The semantic model (F3) becomes the vocabulary of the analyst; questions
  outside it are answered "not available yet", never guessed.
