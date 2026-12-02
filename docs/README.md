# ducta_ai documentation

| Page | What it covers |
|---|---|
| [plan/roadmap.md](plan/roadmap.md) | The phases, their ADRs and acceptance criteria |
| [adr/0001-product-vision-and-engine.md](adr/0001-product-vision-and-engine.md) | Ducta is the engine, ducta_ai is the platform: the vision, who owns each capability, where a new feature goes |
| [adr/0002-ai-safety-contract.md](adr/0002-ai-safety-contract.md) | Models plan, code executes: queries and pipelines |
| [adr/0003-data-foundation-connect-understand.md](adr/0003-data-foundation-connect-understand.md) | Connections (personal, organization), project sources with scope, live or import, exploration |
| [design/connections.md](design/connections.md) | Research and design behind ADR 0003: today's two connection systems, engines, life cycle, data model, API, plan |
| [adr/0004-trust-access-and-signing.md](adr/0004-trust-access-and-signing.md) | Per-project roles, Ed25519, human certification |
| [adr/0005-declarative-stages.md](adr/0005-declarative-stages.md) | Declarative stages in the engine |
| [adr/0006-agent-system-director.md](adr/0006-agent-system-director.md) | Specialist agents, the Director, the task ledger |
| [adr/0007-guided-builder-ux.md](adr/0007-guided-builder-ux.md) | Builder mode and engineering mode |
| [adr/0008-horizon-2-analysis-on-certified-data.md](adr/0008-horizon-2-analysis-on-certified-data.md) | Horizon 2: analysis on certified data products |
| [vision.md](vision.md) | **The product vision**: pipelines first (Horizon 1), BI on certified data later (Horizon 2) |
| [connect.md](connect.md) | Bringing files and databases into a project (Sources) |
| [understand.md](understand.md) | Profiles, relationships, the data dictionary and business definitions |
| [analyst.md](analyst.md) | Questions in plain language: how they are answered, what the model sees, the API, the audit |
| [project_sections.md](project_sections.md) | The platform's sections of ducta.yaml: alerts, sentinel, ai |
| [analysis.md](analysis.md) | Horizon 2: data products, dashboards, reports and insights over certified data |
| [server.md](server.md) | Installing and running the web app |
| [ai.rst](ai.rst) | Drafting, fixing and reviewing pipelines with a model; Architect and Sentinel |
| [server_api.rst](server_api.rst) | The REST API, authentication, roles and the secure startup checklist |
| [deployment_guide.rst](deployment_guide.rst) | Deploying the web app (cloud server, local workstation) |
| [tutorials/fastapi_integration.rst](tutorials/fastapi_integration.rst) | Reusing the server's managers in your own FastAPI app |

The `.rst` pages came from Ducta's Sphinx site on 2026-11-27 and are not built
into a site of their own yet. Their `:doc:` links to `configuration`, `intents`
and other engine pages refer to Ducta's documentation:
<https://ducta.readthedocs.io/en/stable/>.
