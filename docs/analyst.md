# AI ANALYST — questions in plain language, answers you can check

Once a project's data is described and its metrics are approved
([UNDERSTAND](understand.md)), anyone with access can ask questions such as
"¿Cuáles fueron mis cinco productos más vendidos este mes?" and get the result, a
chart when one helps, and how it was computed. Nobody writes SQL or code. Design:
[ADR 0002](adr/0002-ai-safety-contract.md) (the safe-query contract) and
[ADR 0006](adr/0006-agent-system-director.md) (analyst agents).

## How a question is answered

```
question → the model writes a plan (JSON, never SQL)
         → names resolved against the APPROVED model, dates computed by the server
         → SQL compiled by code → SQL validated (allowlist) → run read-only, bounded
         → result + explanation + sources + SQL + warnings + chart
```

1. **Interpretation.** The model answers with one of three things:
   - a **plan**: intent (`value`, `ranking`, `breakdown`, `trend`, `compare`,
     `share`), metrics, dimensions, filters, period, comparison, grain, order and
     limit;
   - **clarify**: a question back;
   - **unsupported**: it cannot answer with what is defined, and says what is
     missing.
2. **Resolution.** Every name must be:
   - an approved, active **metric**: its name, or one of its synonyms;
   - an approved **dimension**, or a `dataset.column` of a profiled dataset.

   Drafts and suggestions do not count. A name that does not resolve is sent back to
   the model once, with the reason; if it is still wrong, the answer says the question
   cannot be answered and lists the close names. **Nothing is guessed.**
3. **Joins.** A dimension of another table is reached only through **confirmed**
   relationships (Understand › Relationships), many-to-one, at most 3. A join never
   repeats a row, so a sum is never inflated.
   - **Before running,** each joined table's key is checked to still identify one row.
     If the data changed and a key repeats, the question is refused rather than
     answered with inflated sums.
   - **Without a confirmed relationship,** the answer says which one to confirm.
   - **A column name** that exists in two linked tables must name its table.
   - **Repeated output names** get their table: `nombre (clientes)`.
4. **Dates.**
   - "This month" is the server's calendar month; "last month", "this quarter",
     "the last 30 days" and the rest are computed the same way.
   - A metric is placed in time by its **`time_column`**, set in its definition. A
     metric without one is not cut by date: the answer says so instead of guessing.
5. **Order.** Highest values first, or A to Z when sorting by a dimension, unless the
   question says otherwise. Ties break by the dimensions, so the same question always
   gives the same rows.
6. **Ambiguity.** If a word means two approved metrics ("ventas" for *Total facturado*
   and *Ventas netas*), the analyst asks which one.
7. **SQL.** It is compiled from the plan by building a [sqlglot](https://sqlglot.com)
   tree: identifiers are quoted, values are literals, never text from a model. Then it
   is validated:
   - one `SELECT`;
   - only the views of the datasets of the question;
   - only listed functions (aggregates, `CASE`, casts, rounding, text case, dates);
   - no `INSERT`, `UPDATE`, `DELETE`, DDL, `COPY`, `ATTACH`, `INSTALL`, `LOAD`,
     `PRAGMA`, `SET` or `CALL`, no file or table functions, no `SELECT *`, no cross
     join, at most 3 joins;
   - personal-data columns only with `data.read.pii`;
   - a `LIMIT` always (at most 1000 rows).

   What runs is the validated tree rendered again, without comments.
8. **Execution.** It runs on an embedded DuckDB that can open only the files of
   those datasets. External access is off and the configuration locked, with the
   limits of `DUCTA_UNDERSTAND_MEMORY_MB` (1024) and
   `DUCTA_UNDERSTAND_TIMEOUT_SECONDS` (120). A slow or too-large query is stopped
   and reported; the server goes on. At most 2 MB of rows are returned.

## The answer

| Field | What it holds |
|---|---|
| `result` | Columns (name, role: `dimension`, `time`, `metric`, `previous`, `change`, `share`; unit) and rows |
| `chart` | `bar` (rankings are horizontal), `line` (a trend), `pie` (a share of 2 to 6 parts) or `null` (one number, or more than 30 bars). The table is always there |
| `explanation` | The calculation, written by code: each metric's formula and approved revision, the period with its days and date column, the comparison, filters, grouping, the ranking, the joins |
| `summary` | One sentence by the model, written from the aggregated result (at most 20 rows). Not written when the result is grouped by personal data, or with `"summarize": false` |
| `metrics`, `period`, `previous_period`, `filters`, `dimensions` | What was used, as data |
| `model`, `provider` | The model that interpreted the question (questions only) |
| `sources` | Each dataset read, with the fingerprint and date of its last profile |
| `query` | The SQL that ran and the checks it passed (tables named by their datasets) |
| `warnings` | The period is not over yet (it counts the data up to today), no data in the period (never shown as 0), fewer rows than asked, rows cut, data changed since it was profiled |
| `hashes` | SHA-256 of the plan, the SQL and the result |

Example, for "¿Cuáles fueron mis cinco productos más vendidos este mes?" (the plan
`{"intent": "ranking", "metrics": ["Unidades vendidas"], "dimensions": ["Producto"],
"period": {"relative": "this_month"}, "limit": 5}`):

```
Unidades vendidas (units) = sum(sources.ventas.cantidad), approved revision 1.
Period: November 2026 (2026-11-01 to 2026-11-30), by the date in fecha.
Grouped by Producto.
The 5 with the highest Unidades vendidas.
sources.productos joined through the confirmed relationship producto_id = sources.productos.id.
```

## What the model sees

**It sees:**
- names, units, formulas and synonyms of approved metrics;
- approved dimensions;
- ambiguous terms;
- column names, types and roles (a personal-data column is marked, never shown);
- confirmed relationships;
- approved descriptions and business context;
- today's date;
- the questions and plans earlier in the conversation;
- for the summary, the aggregated result.

**It never sees:** rows, values of personal-data columns, or credentials. Text goes
through `ducta.redaction` first.

Personal data is every column the catalog lists in `metadata.pii`, and every column an
**approved** definition classifies as `pii`, from the moment it is approved. The second
group counts before the export writes it to the catalog, in Ask and in Understand
(profiles, AI suggestions).

**Provider:** the server's model, configured with `ducta-ai setup` or *Settings → AI*:
OpenAI, Anthropic, Gemini (`--provider gemini`, Google's OpenAI-compatible endpoint),
Ollama, LM Studio, or any OpenAI-compatible endpoint (vLLM, a private gateway). The
project's `ai:` policy applies: `ai.enabled: false` refuses, and `ai.remote: false`
allows only a local model.

## API (under `/api/projects/{id}`)

| Method and path | Permission | Does |
|---|---|---|
| `GET /analyst/vocabulary` | `understand.read` | The approved metrics and dimensions, ambiguous terms |
| `GET /analyst/conversations` | `analyst.ask` | My conversations (`everyone=true`: everyone's, admin) |
| `POST /analyst/conversations` | `analyst.ask` | Start one |
| `GET /analyst/conversations/{c}` | `analyst.ask` | Its questions and answers (the owner's, or an admin's) |
| `DELETE /analyst/conversations/{c}` | `analyst.ask` | Delete it; its audit records stay |
| `POST /analyst/conversations/{c}/ask` | `analyst.ask` | `{"question", "env"?, "summarize"?}` → the message with its answer |
| `POST /analyst/query` | `analyst.query` | `{"plan", "env"?}` → the answer, with no model: the value of a metric, a report |
| `GET /analyst/audit` | `analyst.audit` (admin) | Every question asked in the project |

- **Roles.** `developer`, `operator` and `viewer` have `analyst.ask` and
  `analyst.query`; the `admin` has everything.
- **Protected environments.** Asking about a protected environment (`prod`) takes
  `data.read.protected`.
- **Answers that are not answers.** An answer's `status` is `answered`, `clarify`,
  `unsupported`, `refused`, `forbidden`, `too_slow` or `error`. A question that is not
  answered is still a message of the conversation, with the reason. That includes an
  unexpected failure, which is also audited.

## In the web app

**Ask** in a project's menu, after Understand:
- **Conversations** on the left: only yours; deleting one keeps its audit records.
- **The answer:**
  - the model's sentence, marked as the model's;
  - what was used (period, comparison, metric, grouping, filters, top N);
  - warnings;
  - the chart or the table. One number shows as a figure. A comparison opens on its
    table, with the change in %.
  - **How this was calculated**: the explanation, the sources, the SQL that ran (with
    *Copy SQL*) and the checks it passed.
- **A word with two meanings** offers its metrics as buttons; choosing one asks again
  with it.
- **A question outside the model** links to Understand › Model.
- **What I can answer**, on the right: the approved metrics and dimensions, and the
  words that mean two metrics.

Ask uses the `dev` environment, as Understand does: the profiles and the vocabulary
live there.

In Understand › Model, a metric's **Date column** offers only the columns that hold
dates.

## Audit

Every question is recorded, answered or not, and the record is never changed or
deleted. It holds:
- the person and their organization;
- the conversation, the environment and the question;
- the model's answers;
- the plan, the SQL and the checks;
- the provider and model;
- the rows, the duration and the status;
- the error, when there was one;
- the hashes of the question, plan, SQL and result.

## Not yet

- Other analysts (BI, predictive, data quality, business advisor): the interface is
  there (ADR 0006); none is implemented.
- Metrics from two different tables in one question, and two metrics dated by
  different columns: ask about them one at a time.
- Spark or Databricks as the engine; Delta datasets.
- Choosing the environment in Understand and Ask (both use `dev`).
- A metric whose definition filters or counts a personal-data column needs
  `data.read.pii` to be asked about, even though its answer shows no personal values.
  The validator refuses any reference to such a column.
- A signed answer certificate (the hashes are kept; signing is for multi-user trust).
