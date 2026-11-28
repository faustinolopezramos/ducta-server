# ducta_ai

**Asistente de inteligencia empresarial** — an AI-assisted business intelligence
platform for people who know their business, not Python, SQL or Spark.

> **Status (2026-11-27):** what exists today is what moved here from Ducta: drafting,
> fixing and reviewing pipelines with a model (`ducta-ai`), the agents Architect and
> Sentinel, the REST API and the web app (`ducta-ai ui`). The business-intelligence
> capabilities below (connect, understand, ask, insights) are **goals, not features
> yet**. Work proceeds in phases, each approved before it starts.

## What it is meant to do

1. Connect data sources.
2. Understand their structure automatically.
3. Identify relationships and business metrics.
4. Answer questions asked in natural language.
5. Run the analysis in a controlled, read-only way.
6. Produce charts and reports.
7. Surface trends, anomalies and opportunities.
8. Give recommendations backed by evidence.

## Architecture (target)

| Layer | Responsibility | Owned by |
|---|---|---|
| CONNECT | Data source connection and integration | ducta_ai |
| UNDERSTAND | Profiling, discovery, data dictionary, semantic model | ducta_ai |
| AI ANALYST | Interpreting questions and planning the analysis | ducta_ai |
| ENGINE | Preparation pipelines, quality checks, run certificates | [Ducta](https://github.com/faustinolopezramos/ducta) |
| ENGINE | Interactive read-only queries | ducta_ai |
| INSIGHTS | Charts, dashboards, reports, recommendations | ducta_ai |
| TRUST | Security, permissions, audit, validation, traceability | both |

**Relationship with Ducta:** ducta_ai is a separate product that uses Ducta as
its pipeline execution engine. Ducta remains a data-pipeline framework. See
[ADR 0001](docs/adr/0001-product-boundary-and-engine.md) and
[ADR 0002](docs/adr/0002-ai-analyst-safe-query-contract.md).

## Principles

- The AI plans; ducta_ai validates and executes. Code written by a model is never run.
- Analytic queries are read-only by default, validated, resource-limited and permission-checked.
- No single AI provider: OpenAI, Anthropic, Google Gemini, open-source and private models.
- Simple for a small business, sound for a large company; cloud and private deployments.

## Phases

| Phase | Scope | Status |
|---|---|---|
| F0 | Founding decisions (ADRs), safe-query contract, migration plan, UX mockup | in progress — ADRs written, UX mockup pending |
| M | Move AI, API and UI from Ducta ([plan](docs/plan/M-migration-from-ducta.md)) | done 2026-11-27 (Docker images not built yet) |
| F1 | Read-only query engine | not started |
| F2 | CONNECT | not started |
| F3 | UNDERSTAND | not started |
| F4 | AI ANALYST | not started |
| F5 | INSIGHTS | not started |
| F6 | Multi-user TRUST (per-workspace roles, SSO, quotas) | not started |

## Use it

```bash
pip install ducta-ai                 # once published; installs Ducta, the engine
ducta-ai setup --provider ollama     # choose a model (local or remote)
ducta-ai new "net sales per store and day"   # draft an intent for a Ducta project
ducta-ai ui                          # the web app and its API on http://localhost:8000
ducta-ai --help                      # every command
```

## Develop

ducta_ai is pinned to one Ducta release and imports some of its internals
([ADR 0001](docs/adr/0001-product-boundary-and-engine.md)), so develop both side by
side, with Ducta checked out next to this repository:

```bash
conda create -n ducta-ai python=3.13 && conda activate ducta-ai
pip install -e "../ducta[spark,mlops,delta]"   # first: it satisfies ducta_ai's pin
pip install -e . pytest pytest-cov mypy "ruff>=0.4,<0.5" types-PyYAML types-toml
pytest                                         # Python tests
(cd ui && npm ci && npx vitest run && npm run build)   # the web app; the build lands in src/ducta_ai/server/ui_dist
```

Docker: `docker compose up --build` (needs `../ducta`; see `docker-compose.yml`).

## License

Apache License 2.0 — see [LICENSE](LICENSE) and [NOTICE](NOTICE).
