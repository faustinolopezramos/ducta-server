# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html). ducta-server is pre-alpha.

## [0.4.0] - Unreleased

Renamed: `ducta-ai` is `ducta-server` again, now a project of its own. The module is
`ducta_server`, the command `ducta-server`, and numbering continues after the published
`ducta-server` 0.3.1. `DUCTA_AI_*` variables, `~/.ducta/ai.toml` and stored keys keep
their names. The entries below use the old name.

Upgrade notes: what left Ducta lives here now: `ducta-server intent` and `ducta-server compile
--stub|--verify` (were `ducta …`), the project store (`ducta_server.projects`), the query
service and previews (`ducta_server.data`), certification and freshness (`ducta_server.trust`),
landing and source browsing (`ducta_server.connect`). Intents are checked before the runs
this platform launches.

The first version as a project of its own (briefly named ducta-ai): the code of the
former `ducta-server` 0.3 package is part of it.

### Added

- Build derives the pipeline by code when the intent's examples settle it
  (`agents/skeleton.py`): joins, filters, repeated rows, periods, aggregates, top N, with
  names nobody uses and no model call. What the examples leave open is listed for the
  person at the design gate. Otherwise the model fills a short recipe, or the steps of one
  node at a time, and sees the rows that came out next to the rows expected.
- "Try with real data" at Build's first gate: the result wanted, computed on the project's
  sources before anything is built (`POST /projects/{id}/goals/{goal}/try`).
- A model per step of a build: `[steps.<step>]` in `~/.ducta/ai.toml`, and Settings → AI.
- `ducta-server eval --suite build|steps`: ten requests measured to a checked dataset.
- The AI layer (drafting, fixing and reviewing pipelines with a model, intents
  compiled by a model, Architect, Sentinel), the REST API and the web app, moved
  from Ducta 0.4.0 (ADR 0001): `ducta_ai.ai`, `ducta_ai.server`, `ui/`.
- The `ducta-ai` command: what `ducta ai`, `ducta ui`, `ducta server` and the model
  step of `ducta compile` were.
- `tests/test_ducta_boundary.py`: the internal Ducta modules ducta_ai still imports,
  listed; the list may only shrink.
- `ducta_ai.runs` (metrics, diagnosis, alerts, node tests), moved from `ducta.runs`;
  Ducta is pinned to one minor release (`~0.4.0`), so its patch releases install.
- CONNECT, steps S1 and S4 of [docs/design/connections.md](docs/design/connections.md):
  a connector registry (`ducta_ai.connect.connectors`, entry points
  `ducta_ai.connectors`); the keys and comment a database declares
  (`GET …/tables/describe`), kept with each imported table and suggested first by
  UNDERSTAND's discovery (origin `database`); **explore before import**
  (`POST …/tables/explore`: a bounded sample profiled, cached 24 h); and the engine
  advice (`GET/PUT …/sources/engine`), which is Ducta's (`ducta.advise_engine`,
  `ducta.set_engine`): ducta-ai only decides to apply pandas after an import, to a
  project with no pipelines and no engine chosen.
- CONNECT, steps S2, S3, S5, S6 and S7: personal and organization **connections**
  (`/api/connections`) with versioned, encrypted credentials (shared or per user, or a
  reference to Vault, AWS Secrets Manager, Azure Key Vault or Databricks secrets; extras
  `aws`, `azure`, `databricks`), grants, a life cycle, scoped bindings to projects, an
  access log; **live mode** (credentials injected into each run's process, never on
  disk); folders, S3, GCS, ADLS and Databricks; the connector SDK
  (`ducta_ai.connect.sdk.check_conformance`); `ducta-ai server import-env-credentials`.
  Data › Connections in the web app; "Use an existing connection" when adding a source;
  "Read live" on a source.
- **Agents** (`ducta_ai.agents`, ADR 0006): specialists (Explorer, Interpreter,
  Architect, Stage configurator, Reviewer, Runner, Sentinel, Validator), the Director
  (with a model or by rules), a runtime with allowed moves, audits by code, gates only a
  person passes, budgets and a ledger in the database (`/api/projects/{id}/goals`).
- The **Build** page and builder mode (ADR 0007): the journey from sources to a certified
  result, with stage previews on a sample.
- **Trust** (ADR 0004): per-project roles (`project_members`, role `member`,
  `ducta-ai server users grant|revoke|members`), SSO with OIDC (PKCE), daily quotas
  (`DUCTA_QUOTA_*`), certification by a person signed by Ducta.
- **Horizon 2** (ADR 0008): data products published from certified runs; questions,
  dashboards (tiles keep the last certified answer and are refreshed when a run is
  certified), Markdown reports and insights with their evidence, all reading certified
  data products only; the Analysis page.

- CONNECT (ADR 0003, [docs/connect.md](docs/connect.md)): a **Sources** page and
  `/api/projects/{id}/sources` bring CSV, Excel, PostgreSQL, SQLite, MySQL and SQL
  Server data into a project as Parquet datasets, without Spark; read-only database
  access, encrypted credentials (`DUCTA_SECRETS_KEY`), `source.read`/`source.write`
  permissions, migration `0005`. Extras `mysql` and `sqlserver`.
- UNDERSTAND (ADR 0003, [docs/understand.md](docs/understand.md)): an **Understand** page with dataset profiles, discovered
  keys (composite too) and relationships with confidence and evidence, a data dictionary, and a versioned
  semantic model (metrics, KPIs, dimensions, rules, synonyms) that people approve; AI
  suggestions stay suggestions. Permissions `understand.*`, `semantic.*`; migration `0006`.
- AI ANALYST (ADR 0002 accepted, ADR 0006, [docs/analyst.md](docs/analyst.md)): an **Ask** page with questions in plain language answered from approved metrics (the model writes a plan, never SQL; validated read-only queries), with explanation, sources, chart, conversations and an audit of every question; metrics get `time_column`; `gemini` provider preset. Permissions `analyst.*`; migration `0007`.

### Security

- Routes of CONNECT, UNDERSTAND and the analyst answer 404 for a project that does not
  exist; they used to fall back to the workspace's root project, writing its data there.
- CONNECT refuses more cloud metadata addresses (`fd00:ec2::254`, `100.100.100.200`,
  `192.0.0.192`), resolves a database host once and connects to the address it checked
  (no DNS rebinding), and can refuse private networks
  (`DUCTA_CONNECT_PRIVATE_NETWORKS=deny`).
- `DUCTA_SECRETS_KEY` takes several keys (`new,old`) and `ducta-ai server rotate-secrets`
  encrypts stored credentials again with the new one; documented in the deployment
  guide, `SECURITY.md` and `docker-compose.yml`.
- The safe-query validator refuses a join whose condition does not compare a column of
  each side (`ON TRUE`, `ON 1 = 1`): it is a cross product.

### Fixed

- Build obeys the project's `ai:` block (`enabled`, `remote`): the agents' own requests to
  the model did not check it.
- A drafted intent gets a free name and output, and its examples are checked by code before
  the gate: a wrong sum, or a row for a group nothing counts in, is corrected and said.
- A step that drops repeated rows, written by the model when nobody asked for it, is taken
  out of a build: examples without repeated rows did not show the rows it lost.
- Ollama's models are listed when its address is written without `/v1`.
- `sqlglot` (which the safe-query validator relies on), `pandas`, `loguru`, `PyYAML`,
  `rich` and `tomli-w` are declared; a test keeps every imported module declared.
- A CSV preview with an encoding that is not a text encoding (`rot13`, `base64`) said
  "500"; it now says why (400).
- An upload being imported is no longer purged when it reaches its 24 hours.
- A database host is resolved off the server's event loop.
- CI runs the PostgreSQL tests of CONNECT against a real PostgreSQL.
- The dataset list left out datasets the catalog declares but no node uses yet.
- `pydantic-settings` and `pyarrow` are declared: they came only through Ducta's
  dependencies and extras, so a clean install could not import a file in CONNECT.

### Changed

- ducta-server is separate from Ducta: it installs `ducta` from PyPI and imports it only
  through its public API (`import ducta`), everywhere — the folders
  that were allowed Ducta's internal modules (`engine/`, `projects/`, `intent/`, `data/`,
  `trust/`, `connect/`) no longer are. `tests/test_ducta_boundary.py` holds it, lazy
  tables included; the tests' remaining internals are listed in
  `tests/ducta_test_internals.txt` and only shrink. `ducta-server` and the API say at
  start when Ducta is missing or of another minor release (`ducta_server/ducta_check.py`).
- Platform concepts that were in Ducta are now ducta-ai's:
  - `ducta_ai.server_secrets`: reserved in Ducta at start-up.
  - `ducta_ai.project_sections`: the `alerts`, `sentinel` and `ai` sections, validated
    with the project and described in the editor's schema; see
    [docs/project_sections.md](docs/project_sections.md).
  - `ducta_ai.ai.paths.ai_dir`.
  - `PROTECTED_PERMISSION` in `server/models/auth.py`.
  - `server/utils/paths.safe_path`.
  - `ducta_ai.error_status`: the HTTP status of each Ducta error.
- `ducta-ai`'s command line defines its own options instead of borrowing Ducta's parser.

### Removed

- `POST`/`DELETE /api/ingestion/connections` answer `410 Gone`: connections live in
  `/api/connections`.
- What only earlier versions needed: drafts of the pre-0.4 `new` kind (refused, made again),
  the web app's redirects from old URLs (`/project/…`, `…/connections`,
  `/workspace/nodes/…/code`), and the always-empty `warnings`/`warning_count` of
  `GET /api/executions/{id}/errors`.
