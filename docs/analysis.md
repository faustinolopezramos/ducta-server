# Analysis on certified data products (Horizon 2)

Design and decisions: [ADR 0008](adr/0008-horizon-2-analysis-on-certified-data.md). In the
web app: **Analysis** (`/p/<project>/analysis`).

Analysis reads **data products** only: a dataset whose run a person certified, published
with an owner, approved metrics and dimensions, and a freshness expectation. Every
answer names the certified run it came from. A newer run that is not certified, or that
failed, is reported and never used.

The rules are in `ducta_ai.analyst.products` and `ducta_ai.analyst.dashboards`; the
routes (`server/routes/data_products.py`, `dashboards.py`) are HTTP only. Freshness
comes from Ducta (`ducta.dataset_freshness`): the newest run that wrote the
dataset, and the newest one with a valid certification.

## API

Under `/api/projects/{project_id}`:

| Method and path | Permission | Does |
|---|---|---|
| `GET /data-products` | `pipeline.read` | Published products, with their freshness |
| `POST /data-products` | `pipeline.write` | Publish a dataset that has a certified run (`409` otherwise) |
| `DELETE /data-products/{id}` | `pipeline.write` | Unpublish |
| `POST /data-products/{id}/query` | `analyst.query` | Answer a plan ([analyst.md](analyst.md)) reading that product only (`422` if it reads another dataset) |
| `POST /data-products/{id}/ask` | `analyst.ask` | A question in words, same limits (needs a model; counts against the question quota) |
| `GET /data-products/{id}/insights` | `analyst.query` | Trends and anomalies of its metrics, each with periods, values, SQL and run |
| `GET /dashboards`, `POST /dashboards` | read / `pipeline.write` | Dashboards |
| `POST /dashboards/{id}/tiles` | `pipeline.write` | A tile: a title, a product, a plan |
| `GET /dashboards/{id}` | `pipeline.read` | The tiles with their last certified snapshot and warnings |
| `POST /dashboards/{id}/refresh` | `pipeline.write` | A new snapshot for each tile whose product has a newer certified run |
| `GET /dashboards/{id}/report` | `pipeline.read` | The dashboard as Markdown, with provenance |
| `POST /certifications` | `run.certify` | A person certifies a run (signed by Ducta); dashboards then refresh |
| `GET /horizon2/gate` | `pipeline.read` | Whether the gate of ADR 0008 is met |

Approving the **certified** gate of a goal (Build) also refreshes the dashboards.

## Insights

Computed by code, never guessed by a model (`ducta_ai.analyst.insights`): a **trend**
is the least-squares slope over the months, reported when the fitted change is at
least 5 %; an **anomaly** is the last month at least two standard deviations from the
earlier ones (four months at least).

## The gate

ADR 0008 opens Horizon 2 once a person without programming knowledge has built, run and
certified a project in the builder. Only people can run that test. Record it with
`DUCTA_H2_USABILITY_PASSED=true`; until then `GET /horizon2/gate` answers `"met": false`.
