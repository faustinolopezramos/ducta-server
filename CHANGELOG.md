# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html). ducta-server is pre-alpha.

## [0.4.0] - Unreleased

First version as a project of its own: the REST API, the web app and the AI layer, moved
out of Ducta. It was briefly named `ducta-ai`; `DUCTA_AI_*` variables and `~/.ducta/ai.toml`
keep their names.

### Added

- Documentation site (Sphinx, Ducta's theme, Read the Docs; built with `-W` in CI): new Installation, Command line and Troubleshooting pages, reference pages split from the user guides, and `CONTRIBUTING.md`.
- Python 3.15 supported, with pandas 3 (Ducta's range).
- Weekly compatibility workflow, Dependabot, and a test that keeps the ranges shared with Ducta identical; CI on Python 3.11 and 3.15 (was 3.13).
- **Pipelines**: create, run and follow batch, streaming, ML and hybrid pipelines.
- **Build**: from a goal to a certified result, with agents that propose and a person who
  approves each step.
- **Data**: files, databases and cloud storage as sources, shared connections, profiles,
  relationships and a semantic model ([connect](https://github.com/faustinolopezramos/ducta-server/blob/main/docs/connect.rst),
  [understand](https://github.com/faustinolopezramos/ducta-server/blob/main/docs/understand.rst)).
- **Analysis**: questions, dashboards and reports over certified data
  ([analyst](https://github.com/faustinolopezramos/ducta-server/blob/main/docs/analyst.rst)).
- **Quality and Models**: scores by dataset and run, metrics against the baseline.
- **Trust**: roles per project, SSO (OIDC), quotas and signed certificates.

### Upgrade notes

- `ExecutionManager.execute` and `execute_from_thread` take one `RunSpec` (`ducta_server.server.execution.runner`) instead of a keyword per option; the run's owner is `RunSpec.started_by` (was `user_id=`).
- `ducta.yaml`: `alerts`, `sentinel`, `ai` and `governance.protected_environments` go under `server:` (`server.alerts`…).
- A run's relative paths resolve from the project root, as for `ducta run`: a `<project>/<env>/` folder is no longer used.

### Changed

- Ducta is installed from PyPI (`~0.4.0`) and used only through its public API.
- Engine rules come from Ducta instead of copies: node checks, code hash, run scope, signing, dataset paths, and the dependency map (`ducta.project_graph`; an edge Ducta deduces from a dataset is now `kind: dataset`, with its dataset).
- `ducta-server intent` and `ducta-server compile --stub|--verify` replace the `ducta` ones.

### Fixed

- A project member can open their project's runs by id (`/executions/{id}` gave 403), and
  the web app offers what their project role allows.
- Build reads the examples of datasets with a dotted name, such as an uploaded file
  (`sources.orders`): "Try with real data" gave no result and the steps were rejected.
- `ducta-server server import-env-credentials` runs, and `server --help` lists it.
- `docker-compose.yml` passes the account and model settings of `.env` to the server.
- A node whose function ends in a comment no longer shows as stale forever.
- Validation: a parameter no input fills is an error (the run refuses it), and `spark`/`context` are not taken as injected.
- Validation reports a project that does not load instead of skipping its checks.

### Removed

- `POST` and `DELETE /api/ingestion/connections` answer 410: use `/api/connections`.

### Security

- A project role counts only for requests wholly inside that project; `?project=<mine>`
  no longer reaches other projects, and Git and members never come from a project role.
- Single sign-on binds an account to the provider's `sub` and never signs in to a local
  account of the same name.
- Secret references are limited to `DUCTA_SECRET_REFERENCES` (unset: admins only).
- Certified data: signatures required when the project has a key, exact dataset names,
  and `409` when the files changed after the certified run.
- Data products and dashboards take `data.read.protected` in `prod`; snapshots are kept
  per environment (migration `0012`) and hold no personal data.
- The step preview masks personal columns before the steps run (a rename or a derived
  column showed them).
- Credentials are encrypted with keys that can be rotated (`DUCTA_SECRETS_KEY`), database
  access is read-only, and cloud metadata addresses are refused.
