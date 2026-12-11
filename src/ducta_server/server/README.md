# `ducta_server.server`

The REST and WebSocket server, built on FastAPI, that also serves the web app. This page
is for working on its code. To run it, see [docs/server.md](../../../docs/server.md);
for the API, [docs/server_api.rst](../../../docs/server_api.rst).

## Layout

| Folder | What it holds |
|---|---|
| `routes/` | HTTP under `/api` and the WebSockets; health probes without authentication |
| `auth/` | Accounts, JWT sessions, login throttle, single sign-on |
| `execution/` | The queue and the runs: in a thread or in their own process; the scheduler |
| `db/` | SQLAlchemy models, stores and Alembic migrations |
| `services/`, `repositories/` | What the routes call to read and edit a project |
| `source/`, `workspace/` | Resolving the `source` of a request (local path or Git URL) |
| `middleware/` | Request ids, origin and host checks, rate limiting, errors |
| `core/` | Git synchronisation and configuration locks |

Pipelines are run by Ducta. Project files are read and written by
`ducta_server.projects.store`: in place, keeping comments and key order, validating every
edit against every environment, and never committing. Its concurrency token, still named
`commit_sha`, is a hash of the file's content. A request names its project with
`source`: a local path inside the workspace the server was started in, or a Git URL on
an allowed host.

## Permissions

**Roles and permissions** (with `AUTH_ENABLED=true`; with auth off every request runs as a local admin):

| Role | Permissions |
|------|-------------|
| `admin` | `*` |
| `operator` | read, plus run pipelines (`pipeline.execute`, `pipeline.execute.protected`), `execution.write`, `quality.run` and the rows of protected environments (`data.read.protected`) — runs what is there, including in protected environments, but does not change projects or code |
| `developer` | read + write on workspace, configs, pipelines, nodes, datasets, Git, repositories, executions, projects, quality, ingestion, templates; `pipeline.execute`, `quality.run`, `git.revert`, `model.promote`, `model.delete`, `data.read.pii` |
| `viewer` | read only (`*.read`, including `project.read`) |

Some routes need more than their name suggests:
- The preflight and the stream plan (`POST .../pipelines/{name}/stream-plan`) need `pipeline.execute`, because they import project code (in a subprocess).
- A Git URL as `source` needs `repository.write`, because the server clones it.
- Promoting a model needs `model.promote`; deleting a version or running gc needs `model.delete`.
- Testing an unsaved ingestion connection needs `ingestion.write`.
- Rows of a protected environment (preview, failing rows, stream rows, trying checks) need `data.read.protected`; the columns a dataset lists in `metadata.pii` read `••••` without `data.read.pii`, and a check naming one is refused.
- Running or retrying in a protected environment (`governance.protected_environments` in `ducta.yaml`, `[prod, production]` by default) needs `pipeline.execute.protected`: operators and admins have it, developers do not.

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
