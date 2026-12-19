# `ducta_server.server`

The REST and WebSocket server, built on FastAPI, that also serves the web app. This page
is for working on its code. To run it, see [docs/server.rst](../../../docs/server.rst);
for the API, [docs/server_api.rst](../../../docs/server_api.rst).

## Layout

| Folder or module | What it holds |
|---|---|
| `main.py` | `create_app`: start-up checks and refusals, the lifespan (migrations, admin seed, execution manager, scheduler, SLA watch, Sentinel), middleware, routes, the built web app |
| `config.py` | `Settings`: every setting, read from the environment (`pydantic-settings`) |
| `dependencies.py` | What routes `Depends` on: the current user (JWT, OIDC, or a local admin with accounts off), project roles, `require_permission`, the request's `source` |
| `launcher.py`, `cli.py` | `ducta-server ui` and `ducta-server server …` (start, users, rotating secrets) |
| `routes/` | HTTP under `/api` and the WebSockets; health probes without authentication. `projects.py` includes the `project_*.py` sub-routers |
| `auth/` | Accounts, JWT sessions, login throttle, single sign-on (`oidc.py`) |
| `execution/` | The queue and the runs: `manager*.py` (one `ExecutionManager` from four mixins), `runner.py` (a run in this process), `child_runner.py` + `child.py` (a run in its own process), logs (`buffering.py`, `log_sink.py`, `output_capture.py`, `file_log_store.py`), `scheduler.py`, `timeout.py`, `cli_runs.py` (runs started by `ducta start`) |
| `db/` | SQLAlchemy models (`models.py`), one store per area (`stores/`) and Alembic migrations (`migrations/versions/`, run at start) |
| `services/`, `repositories/` | What the routes call to read and edit a project, its data and its runs |
| `models/` | Pydantic request and response models; `auth.py` holds the roles and their permissions |
| `source/`, `workspace/` | Resolving the `source` of a request (local path or Git URL) and the workspace's projects; preflight |
| `middleware/` | Request ids, access log and audit, security headers, rate limiting, host and origin checks, errors |
| `core/` | Git synchronisation and configuration locks |
| `sentinel_hooks.py` | Sentinel inside the server: the hook every finished run goes through, and its periodic pass |
| `ui_dist/` | The web app built by `npm run build` in `ui/` (gitignored, shipped in the wheel) |

Pipelines are run by Ducta. Project files are read and written by
`ducta_server.projects.store`: in place, keeping comments and key order, validating every
edit against every environment, and never committing. Its concurrency token, still named
`commit_sha`, is a hash of the file's content. A request names its project with
`source`: a local path inside the workspace the server was started in, or a Git URL on
an allowed host.

## Permissions

**Roles and permissions** (`ROLE_PERMISSIONS` in `models/auth.py`; with `AUTH_ENABLED=false` every request runs as a local admin):

| Role | Permissions |
|------|-------------|
| `admin` | `*`, including what no other role has: `ai.configure` (the server's model and key), `members.manage`, `connection.manage` (organization connections), `analyst.audit`, `data.write.protected`, `model.promote.production` |
| `developer` | read and write on workspace, configs, pipelines, nodes, datasets, Git, repositories, executions, projects, quality, ingestion and templates; `pipeline.execute`, `quality.run`, `git.revert`, `model.promote`, `model.delete`, `data.read.pii`; `ai.use`, `sentinel.read`; `source.read`, `source.write`, `connection.create`; `understand.read`, `understand.run`, `semantic.write`; `analyst.ask`, `analyst.query` |
| `operator` | read, plus `pipeline.execute`, `pipeline.execute.protected`, `data.read.protected`, `execution.write`, `quality.run`; `sentinel.read`, `sentinel.manage`; `source.read`; `understand.read`, `understand.run`, `semantic.approve`; `analyst.ask`, `analyst.query`; `run.certify`. Runs what is there, including in protected environments, approves definitions and certifies results, but does not change projects or code |
| `viewer` | read only (`*.read`, including `project.read`), plus `analyst.ask` and `analyst.query` |
| `member` | `workspace.read` only: sees no project until given a role in one |

A role held in one project (`project_members`, `ducta-server server user grant`) adds its permissions in that project only, never those that act on the whole workspace (`WORKSPACE_PERMISSIONS`: Git, repositories, `members.manage`, `template.write`, `connection.manage`, `ai.configure`).

Some routes need more than their name suggests:
- The preflight and the stream plan (`POST .../pipelines/{name}/stream-plan`) need `pipeline.execute`, because they import project code (in a subprocess).
- A Git URL as `source` needs `repository.write`, because the server clones it.
- Promoting a model needs `model.promote`; deleting a version or running gc needs `model.delete`.
- Testing an unsaved ingestion connection needs `ingestion.write`.
- Rows of a protected environment (preview, failing rows, stream rows, trying checks) need `data.read.protected`; the columns a dataset lists in `metadata.pii` read `••••` without `data.read.pii`, and a check naming one is refused.
- Running or retrying in a protected environment (`server.protected_environments` in `ducta.yaml`, `[prod, production]` by default) needs `pipeline.execute.protected`: operators and admins have it, developers do not.

`GET /api/auth/me` returns `roles` and `permissions`, and the UI uses them to hide or disable actions. `tests/server/test_rbac.py` fails if a route that writes is reachable by a viewer.

## Execution history

**Where execution history lives**: the Execution History page reads from two layers merged together — the in-memory `ExecutionStore` (capped by `max_executions_in_memory`, evicted after `execution_retention_seconds`, lost on restart) and the file-based store at `RUNS_DIR` (persists across restarts). Setting `DATABASE_URL` adds a third, queryable layer used for single-run/log lookups once a record has aged out of both memory and `RUNS_DIR`. To fully clear history, delete `RUNS_DIR` (and the `executions`/`execution_logs` tables if `DATABASE_URL` is set) — restarting the server alone only clears memory. This is independent of Data Quality's storage, which lives under `<output_path>/<environment>/quality` (or `settings.quality.output.base_path`), not under `RUNS_DIR`.

## In tests

```python
from fastapi.testclient import TestClient
from ducta_server.server.main import app

client = TestClient(app)
assert client.get("/health").status_code == 200
```

Interactive API documentation is served at `/docs` and `/redoc`.
