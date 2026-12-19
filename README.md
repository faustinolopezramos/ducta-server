<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/ducta-logo-dark.svg">
  <img src="docs/img/ducta-logo.svg" alt="Ducta logo: two streams merging into one conduit" width="120" height="120">
</picture>

# ducta-server

### From your own sources to results you can trust.

The web application for [Ducta](https://github.com/faustinolopezramos/ducta) projects:
bring in your data, say the result you want, approve the steps an AI proposes, and
certify the result. Then ask questions about it and build dashboards on it.

[![Python](https://img.shields.io/badge/python-3.11%20|%203.12%20|%203.13%20|%203.14%20|%203.15-blue)](https://www.python.org/)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![Status: Alpha](https://img.shields.io/badge/status-alpha-orange)](CHANGELOG.md)

**[Documentation](https://ducta-server.readthedocs.io)** · [Changelog](CHANGELOG.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md)

</div>

---

> **Status: alpha, not released.** Version 0.4.0 is not on PyPI yet. The `ducta-server`
> 0.3 releases there are the earlier server and do not match this documentation. Until
> 0.4 is published, install from source: [Installation](docs/installation.rst#from-source-before-the-pypi-release).

## What it does

**Ducta is the engine, ducta-server is the platform.** Ducta defines, runs and checks
pipelines, and works on its own, from its CLI or from Python. ducta-server adds a web
interface, people and their roles, stored credentials and AI, and runs every pipeline with
Ducta.

- **Bring in your data**: spreadsheets, databases and cloud storage. Your originals are
  never changed.
- **Understand it**: what each table contains, how tables connect, and what your numbers
  mean, approved by a person.
- **Build without code**: say the result you want; agents propose the steps and nothing
  runs until you approve it.
- **Trust the result**: quality checks on every step, a sealed certificate for every run,
  and a person who certifies the result.
- **Ask and analyse**: questions in plain language, answered by code from approved metric
  definitions; dashboards on certified results only, each figure with the run it came from.

## Quick start

Requires Python 3.11 to 3.15, and Java 17 or 21 for pipelines that run on Spark.

```bash
pip install ducta-server "ducta[spark]"    # once 0.4 is on PyPI; until then, see the note above
ducta-server ui                            # opens http://127.0.0.1:8000
ducta-server setup --provider ollama       # optional: a local AI model for Build and Ask
```

Then follow [Getting started](docs/getting_started.rst): from a spreadsheet to a certified
result in about fifteen minutes, without writing code.

## Documentation

| | |
|---|---|
| [Installation](docs/installation.rst) | pip, from source, Docker, choosing a model |
| [Getting started](docs/getting_started.rst) | Your first certified result |
| [A tour of the web app](docs/web_app.rst) | What each section is for |
| [Running ducta-server](docs/server.rst) and [Deployment](docs/deployment_guide.rst) | Accounts, settings, and serving a team |
| [Security](SECURITY.md) | The limits of this alpha, and what to set before others connect |
| [Troubleshooting](docs/troubleshooting.rst) | The usual problems and their fixes |
| [REST API](docs/server_api.rst) | Calling it from your own tools |

The full site: <https://ducta-server.readthedocs.io>. Pipelines, configuration, quality
checks and certificates belong to the engine: <https://ducta.readthedocs.io/en/stable/>.

## A team on one server

By default there are no accounts and the server answers only on your own machine. Before
others connect, turn accounts on and give each person a role:

| Role | Can |
|---|---|
| `admin` | Everything, including users and model settings |
| `developer` | Edit projects and run them, except in protected environments (`prod`) |
| `operator` | Run, including in protected environments; approve metrics and certify results; edits nothing else |
| `viewer` | Read, and ask questions about the data |
| `member` | Nothing until given a role in a project |

> **Give the `developer` role only to people you trust as administrators**, also in a
> single project: their pipeline code runs in the server. Read [SECURITY.md](SECURITY.md)
> and [Running ducta-server](docs/server.rst#accounts) first.

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) explains how to set up both repositories, run the checks,
build the documentation, and the rules for dependency updates.

## License

Apache License 2.0 — see [LICENSE](LICENSE) and [NOTICE](NOTICE).
