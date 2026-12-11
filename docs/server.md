# Running ducta-server

How to operate the server. Installing it and a first start are in the
[README](../README.md); the security checklist is in [SECURITY.md](../SECURITY.md).

## One process, one port

`ducta-server ui` and `ducta-server server start` serve the REST API, the WebSockets and
the web app together. `ui` is for your own machine and opens the browser; add
`--no-browser` on a server.

| Option | Default | Meaning |
|---|---|---|
| `--host` | `127.0.0.1` | Address to bind |
| `--port` | `8000` | Port |
| `--source` | the project around the current folder | Workspace or Git URL to open |
| `--db` | `~/.ducta/executions.db` | SQLite database for history and accounts |
| `--no-browser` | | Do not open a browser |
| `--allow-unauthenticated` | | Serve other machines without accounts. Anyone who reaches it can run code |

On an address other than this machine's, the server refuses to start without
authentication. `/health` answers when it is up.

## Settings

Environment variables, or a `.env` file in the folder the server starts in.

| Variable | Default | Meaning |
|---|---|---|
| `AUTH_ENABLED` | `false` | Require sign-in |
| `JWT_SECRET_KEY` | public default | Signs sessions: set a long random value |
| `DUCTA_ADMIN_PASSWORD` | `admin` | Password of the first administrator |
| `ALLOWED_HOSTS` | any | Names users type to reach the server |
| `DATABASE_URL` | SQLite file | `postgresql+asyncpg://…` for a shared server |
| `RUN_ISOLATION` | `auto` | `process` when accounts are on, `thread` on a personal machine |
| `MAX_CONCURRENT_EXECUTIONS` | `5` | Runs at once |
| `EXECUTION_TIMEOUT_SECONDS` | `3600` | Default run timeout |
| `ENVIRONMENT` | `development` | `production` refuses default credentials |
| `LOG_LEVEL`, `LOG_FORMAT` | `INFO`, `auto` | Server logs |
| `DUCTA_SECRETS_KEY` | system keychain on a personal machine | Encrypts the passwords of connected databases |
| `SENTINEL_SCAN_MINUTES` | `1` | How often Sentinel looks at runs |

## Accounts

```bash
ducta-server server user add <name> --role developer   # --password-env VAR in scripts
ducta-server server user list
ducta-server server user set-role <name> operator
ducta-server server user disable <name>
ducta-server server user grant <name> <project> developer
ducta-server server user members <project>
```

Add `--db <file>` before the subcommand when the server uses a database other than the
default; `DATABASE_URL` wins if it is set.

Keep accounts in PostgreSQL on a server others use: pipelines run as the same operating
system user and could rewrite a SQLite file, roles included.

## Rotating the key of stored credentials

```bash
export DUCTA_SECRETS_KEY="<new>,<old>"
ducta-server server rotate-secrets
export DUCTA_SECRETS_KEY="<new>"
```

## What runs a pipeline

Every run is Ducta's: the server starts it, streams its logs and keeps its record; the
run certificate is written in the project, as with `ducta start`. Before starting one,
the server checks the [intents](intents.rst) of the pipeline and refuses stale compiled
code in a protected environment. A run started with `ducta start` is not checked.

## Where things are kept

| What | Where |
|---|---|
| History and accounts | `~/.ducta/executions.db`, or `DATABASE_URL` |
| Model settings | `~/.ducta/ai.toml` and `DUCTA_AI_*` |
| Model API key | system keychain, or the variable you name |
| Run certificates | in each project, under its output folder |
