# ducta_ai

**Build trusted data projects from your own sources — then analyse them.** A
platform for people who know their business, not Python, SQL or Spark: connect your
sources, let DUCTA understand them, say what result you need, review the pipeline
the AI proposes, run it on the Ducta engine and certify the results. Once results
are certified, analyse them in the same place.

> **Status (2026-11-29):** the vision was reset to **pipelines first, BI later**
> ([vision](docs/vision.md), [ADR 0001](docs/adr/0001-product-vision-and-engine.md), [roadmap](docs/plan/roadmap.md)).
> What exists: drafting, fixing and reviewing pipelines with a model (Architect,
> Sentinel), the REST API and the web app (`ducta-ai ui`), **CONNECT** (files and
> databases as sources), **UNDERSTAND** (profiles, keys, relationships, a data
> dictionary and an approved semantic model) and the **AI ANALYST** (questions
> answered by validated, read-only queries). Pre-alpha: nothing is released yet.

## Two horizons

| | Horizon 1 — Build | Horizon 2 — Analyse |
|---|---|---|
| The person | Builds a data project from their sources | Asks questions, builds charts, dashboards, reports |
| DUCTA produces | Pipelines run by Ducta, and certified data products | Analyses traced to a certified run |
| Reads from | Connected sources | Only certified data products |

Horizon 2 starts when a person without programming knowledge can build, run and
certify a real project end to end through the UI.

## The Horizon 1 journey

1. Create a project.
2. Connect the data sources.
3. DUCTA explores and understands them.
4. Choose the information needed and the result wanted.
5. DUCTA proposes the pipeline's structure.
6. The AI helps design, configure and improve its stages.
7. Review and approve the design.
8. DUCTA runs the pipeline.
9. Monitor, validate and certify the results.

## Architecture

| Layer | Horizon | Ducta — the engine | ducta_ai — the platform |
|---|---|---|---|
| CONNECT | 1 | Connection format and validation, network guard, landing files and tables as datasets, live reads at run time | Connection registry, secrets, grants, project bindings, uploads, browsing and previewing sources |
| UNDERSTAND | 1 | Profiles (`profile_dataset`) | Column roles, keys, relationships, dictionary, semantic model and its approval |
| DESIGN | 1 | Intents without a model, declarative stages, validation, proof against examples | Agents (the Director and specialists) that draft intents and configure stages |
| RUN | 1 | Execution on pandas, Spark or Databricks; which engine fits | Starting, scheduling and watching runs; Sentinel |
| VALIDATE & CERTIFY | 1 | Quality gates, run certificates and their signatures | Checks and questions on results; human certification workflow |
| TRUST | 1 → 2 | SQL safety rules, locked read-only queries, certificate verification | Accounts, per-project roles, audit, what a model may see |
| ANALYSE | 2 | Read-only queries over certified data products | Analysts, charts, dashboards, reports, insights |

**Ducta is the engine, ducta_ai is the platform** ([ADR 0001](docs/adr/0001-product-vision-and-engine.md)).
Ducta defines, reads, writes, runs, checks and certifies data and project files, and
works without ducta_ai. ducta_ai adds people, a server, stored secrets and models, and
reaches data only through Ducta's public API. A capability has one owner: nothing is
implemented in both.

## Principles

- The engine is the asset: the AI makes Ducta easy to use, never replaces or duplicates it.
- The AI configures, it does not program: models return structured plans that code validates and compiles. Code written by a model is never run on the main path.
- A person approves every change to a project; every output carries a run certificate.
- Analysis (Horizon 2) reads only certified data products, read-only, validated, resource-limited and permission-checked.
- No single AI provider: OpenAI, Anthropic, Google Gemini, open-source and private models.
- Simple for a small business, sound for a large company; cloud and private deployments.

## Phases

Full plan: [docs/plan/roadmap.md](docs/plan/roadmap.md). Decisions: [docs/adr/](docs/adr/).

| Phase | Scope | Status |
|---|---|---|
| — | Engine, migration from Ducta, CONNECT, UNDERSTAND, safe-query engine and analyst | done 2026-11-29 |
| P0 | Stabilise: commit pending work, CI green, Docker images | code ready; commits and images wait for the owner |
| P1 | Declarative stages in the Ducta engine ([ADR 0005](docs/adr/0005-declarative-stages.md)) | done 2026-11-30 |
| P2 | Agent runtime: specialists, task ledger, gates ([ADR 0006](docs/adr/0006-agent-system-director.md)) | done 2026-11-30 |
| P3 | Director and stage configurator: the AI configures, never programs | done 2026-11-30 |
| P4 | Guided builder and engineering mode ([ADR 0007](docs/adr/0007-guided-builder-ux.md)) | done 2026-11-30; usability test pending |
| P5 | Trust: per-project roles, Ed25519, human certification ([ADR 0004](docs/adr/0004-trust-access-and-signing.md)) | done 2026-11-30 (with SSO and quotas) |
| P6 | Connections and sources: organization connections, scoped project bindings, live mode, storage, Databricks ([design](docs/design/connections.md)) | done 2026-11-30 |
| H2 | Analysis on certified data products ([ADR 0008](docs/adr/0008-horizon-2-analysis-on-certified-data.md)) | built 2026-11-30; its gate (usability test) pending |

**Until P5:** permissions are global: a role applies to every project of a server, so
anyone who reads one project's sources reads them all. Run one server per team when
teams must not see each other's data ([deployment guide](docs/deployment_guide.rst)).

## Use it

```bash
pip install ducta-ai                 # once published; installs Ducta, the engine
ducta-ai setup --provider ollama     # choose a model (local or remote)
ducta-ai new "net sales per store and day"   # draft an intent for a Ducta project
ducta-ai ui                          # the web app and its API on http://localhost:8000
ducta-ai --help                      # every command
```

## Develop

ducta_ai is pinned to one Ducta minor release (`~0.4.0`: its patches) and imports some of its internals
([ADR 0001](docs/adr/0001-product-vision-and-engine.md)), so develop both side by
side, with Ducta checked out next to this repository:

```bash
conda create -n ducta-ai python=3.13 && conda activate ducta-ai
pip install -e "../ducta[spark,mlops,delta]"   # first: it satisfies ducta_ai's pin
pip install -e . pytest pytest-cov mypy "ruff>=0.4,<0.5" types-PyYAML types-toml
pytest                                         # Python tests
(cd ui && npm ci && npx vitest run && npm run build)   # the web app; the build lands in src/ducta_ai/server/ui_dist
```

Docker: `docker compose up --build` (needs `../ducta`; see `docker-compose.yml`).

## Coming from `ducta-server`

`ducta-server` no longer exists: it is part of ducta-ai (whose versions start at
0.1.0). Install `ducta-ai` instead. The same folders and settings are used, so
history and configuration carry over; the commands are `ducta-ai ui` and
`ducta-ai server start|user`.

## License

Apache License 2.0 — see [LICENSE](LICENSE) and [NOTICE](NOTICE).
