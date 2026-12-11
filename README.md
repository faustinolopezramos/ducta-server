# ducta-server

The web application for [Ducta](https://github.com/faustinolopezramos/ducta) projects:
connect data sources, understand them, build pipelines with help from a model, run
them, check and certify the results, and ask questions about certified data.

**Ducta is the engine, ducta-server is the platform.** Ducta defines, runs and checks
pipelines and works on its own, from its CLI or from Python. ducta-server adds people,
a web interface, stored credentials and AI, and runs every pipeline with Ducta.

> **Status: alpha, not released.** Version 0.4.0 is not on PyPI yet. The
> `ducta-server` 0.3 releases there are the earlier server and do not match this
> documentation.

## Requirements

- Python 3.11 to 3.14.
- A JDK 17 or 21, only for pipelines that run on Spark.
- Node.js 20, only to build the web app from source.

## Install

ducta-server installs Ducta, the engine, as a dependency from PyPI:

```bash
pip install ducta-server                  # the server, and Ducta with it
pip install ducta-server "ducta[spark]"   # with Spark for the engine
```

ducta-server runs on one minor release of Ducta (0.4.x) and says so at start when the
installed one is missing or another. It reaches Ducta only through its public API
(`import ducta`), never through a copy of its code.

Until Ducta 0.4 is published, install it from a wheel first:

```bash
(cd ../ducta && python -m build --wheel --outdir dist)   # in Ducta's checkout
pip install "$(ls ../ducta/dist/ducta-*.whl)[spark,mlops]"
pip install -e .
(cd ui && npm ci && npm run build)        # the web app, served by the server
```

## Start

From a folder that holds a Ducta project (or a workspace with `projects/<name>/`):

```bash
ducta-server ui                  # http://127.0.0.1:8000, opens the browser
```

To open a project elsewhere: `ducta-server ui --source /path/to/project`. Other
options: `--host`, `--port`, `--no-browser`, `--db`.

No project yet? Create one in the web app (**Projects**), or with Ducta:
`ducta init project --name shop`. New projects run on Spark. Without Java, set
`settings.engine: pandas` in `ducta.yaml` (local files only).

## What you can do

| Section | What it is for |
|---|---|
| **Projects** | Create, open and import projects |
| **Build** | State the result you want; agents propose the steps and you decide at each gate |
| **Pipelines** | See and edit pipelines and their nodes |
| **Data** | Sources, connections, profiles, relationships and metric definitions ([connect](docs/connect.md), [understand](docs/understand.md)) |
| **Runs** | Run history and logs, schedules, reliability (Sentinel) and run certificates |
| **Quality** | Quality checks, reports and [intents](docs/intents.rst) |
| **Models** | Experiments and the model registry |
| **AI** | Drafts, questions in plain language ([analyst](docs/analyst.md)) and model settings |
| **Analysis** | Dashboards over certified data products ([analysis](docs/analysis.md)) |
| **Code**, **Git** | Read the project's code and its changes |

## Choose a model

The AI features need a model, local or remote. In the web app: **AI › Settings**. Or
from a terminal:

```bash
ducta-server setup --provider ollama       # a local model
ducta-server setup --provider anthropic    # a remote one
ducta-server login                         # store its API key in the system keychain
ducta-server doctor                        # check that it answers
```

Everything else works without a model.

## More than one person

By default there are no accounts and the server only answers on this machine. To let
others in:

```bash
export AUTH_ENABLED=true
export JWT_SECRET_KEY="$(openssl rand -hex 32)"
export DUCTA_ADMIN_PASSWORD='a password of your own'
ducta-server server user add maria --role viewer      # asks for the password
ducta-server server user grant maria shop developer   # a role in one project
ducta-server server start --host 0.0.0.0
```

| Role | Can |
|---|---|
| `admin` | Everything, including users and model settings |
| `developer` | Edit projects and run them, except in protected environments (`prod`) |
| `operator` | Run, including in protected environments; edits nothing |
| `viewer` | Read, and ask questions about the data |

Read [SECURITY.md](SECURITY.md) first.

> **Do not rely on it yet to keep people apart.** Known problems in this alpha:
> per-project roles are not an isolation boundary, so run one server per team; do not
> enable single sign-on; give the `developer` role only to people you trust as
> administrators; and treat a "certified" label as informative, not as proof that the
> data shown is the data that was certified.

## Docker

```bash
docker compose up --build        # needs ../ducta; http://localhost:8000
```

The image includes Spark and Java. Settings and accounts are described in
`docker-compose.yml`.

## Documentation

[docs/](docs/README.md): running the server, sources, analysis, AI and the REST API.
Pipelines, configuration, quality and certificates are Ducta's:
<https://ducta.readthedocs.io/en/stable/>.

## Develop

ducta-server accepts patch releases of one Ducta minor version (`~0.4.0`) and imports
Ducta only through its public API, `import ducta` (`tests/test_ducta_boundary.py`). When
the server needs something Ducta keeps internal, add it to Ducta's public API
(`ducta/__init__.py`) first. To work on both at once, install Ducta's checkout editable
instead of its wheel:

```bash
pip install -e "../ducta[spark,mlops,delta]"
pip install -e . pytest pytest-cov mypy "ruff>=0.4,<0.5" types-PyYAML types-toml
pytest
(cd ui && npm ci && npx vitest run && npm run build)
```

## Coming from `ducta-server` 0.3

Same package name, now a project of its own, from 0.4.0. The same folders and settings
are used, so history and configuration carry over. The commands are `ducta-server ui`
and `ducta-server server start | user | rotate-secrets`.

## License

Apache License 2.0 — see [LICENSE](LICENSE) and [NOTICE](NOTICE).
