# ducta_ai documentation

| Page | What it covers |
|---|---|
| [adr/0001-product-boundary-and-engine.md](adr/0001-product-boundary-and-engine.md) | Why ducta_ai is a separate product on top of Ducta, and what moved |
| [adr/0002-ai-analyst-safe-query-contract.md](adr/0002-ai-analyst-safe-query-contract.md) | The contract for the future AI ANALYST: the model plans, ducta_ai executes read-only |
| [plan/M-migration-from-ducta.md](plan/M-migration-from-ducta.md) | The move of the AI layer, the API and the web app out of Ducta (done 2026-11-27) |
| [server.md](server.md) | Installing and running the web app |
| [ai.rst](ai.rst) | Drafting, fixing and reviewing pipelines with a model; Architect and Sentinel |
| [server_api.rst](server_api.rst) | The REST API, authentication, roles and the secure startup checklist |
| [deployment_guide.rst](deployment_guide.rst) | Deploying the web app (cloud server, local workstation) |
| [tutorials/fastapi_integration.rst](tutorials/fastapi_integration.rst) | Reusing the server's managers in your own FastAPI app |

The `.rst` pages came from Ducta's Sphinx site on 2026-11-27 and are not built
into a site of their own yet. Their `:doc:` links to `configuration`, `intents`
and other engine pages refer to Ducta's documentation:
<https://ducta.readthedocs.io/en/stable/>.
