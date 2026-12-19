Analysis: reference
===================

The details behind :doc:`Analysis: dashboards on certified data </analysis>`: for whoever runs the server, calls its API, or wants
to know exactly how it works.

API
---

Under ``/api/projects/{project_id}``:

.. list-table::
   :header-rows: 1

   * - Method and path
     - Permission
     - Does
   * - ``GET /data-products``
     - ``pipeline.read``
     - Published products, with their freshness
   * - ``POST /data-products``
     - ``pipeline.write``
     - Publish a dataset that has a certified run (``409`` otherwise)
   * - ``DELETE /data-products/{id}``
     - ``pipeline.write``
     - Unpublish
   * - ``POST /data-products/{id}/query``
     - ``analyst.query``
     - Answer a plan (:doc:`how plans work </reference/analyst>`) reading that product only (``422`` if it reads another dataset)
   * - ``POST /data-products/{id}/ask``
     - ``analyst.ask``
     - A question in words, same limits (needs a model; counts against the question quota)
   * - ``GET /data-products/{id}/insights``
     - ``analyst.query``
     - Trends and anomalies of its metrics, each with periods, values, SQL and run
   * - ``GET /dashboards``, ``POST /dashboards``
     - read / ``pipeline.write``
     - Dashboards
   * - ``POST /dashboards/{id}/tiles``
     - ``pipeline.write``
     - A tile: a title, a product, a plan
   * - ``GET /dashboards/{id}``
     - ``pipeline.read``
     - The tiles with their last certified snapshot in ``?env=`` (default ``dev``) and warnings
   * - ``POST /dashboards/{id}/refresh``
     - ``pipeline.write``
     - A new snapshot for each tile whose product has a newer certified run
   * - ``GET /dashboards/{id}/report``
     - ``pipeline.read``
     - The dashboard as Markdown, with provenance
   * - ``POST /certifications``
     - ``run.certify``
     - A person certifies a run (signed by Ducta); dashboards then refresh
   * - ``GET /horizon2/gate``
     - ``pipeline.read``
     - Whether ``DUCTA_H2_USABILITY_PASSED=true`` is set: the record that a person without programming knowledge completed Build on their own. Informative: it blocks nothing

Approving the **certified** gate of a goal (Build) also refreshes the dashboards.

A protected environment (``prod``) takes ``data.read.protected`` in every route above that
shows data (query, ask, insights, a dashboard, its report and refresh). Each snapshot
belongs to the environment it was computed in and holds no personal data, whoever
refreshed it: a tile that groups or filters by a personal column stays empty. Snapshots
taken before 0.4.0's migration ``0012`` name no environment and are not shown: refresh.

**Certified** means:

- the certification verifies; with a signing key (``DUCTA_CERTIFICATE_KEY`` or
  ``DUCTA_CERTIFICATE_PRIVATE_KEY``), the run certificate and the certification must both
  be signed by it: an unsigned one is a file anyone who can write the runs folder can make;
- the run wrote exactly that dataset (``sales`` is not ``gold.my_sales``);
- the files there now are the ones it wrote (their size on disk). Otherwise query, ask and
  insights answer ``409`` ("changed after its certified run"): certify the newer run. For a
  remote path the size is not checked, and any newer run that wrote the dataset counts
  as a change.

How insights are computed
-------------------------

Computed by code, never guessed by a model (``ducta_server.analyst.insights``): a **trend**
is the least-squares slope over the months, reported when the fitted change is at
least 5 %; an **anomaly** is the last month at least two standard deviations from the
earlier ones (four months at least).

Where the code is
-----------------

The rules are in ``ducta_server.analyst.products`` and ``ducta_server.analyst.dashboards``; the
routes (``server/routes/data_products.py``, ``dashboards.py``) are HTTP only. Freshness comes
from ``ducta_server.trust.freshness``: the newest run that wrote the dataset, and the newest
one with a valid certification.

See also
--------

- :doc:`Analysis: dashboards on certified data </analysis>`: the guide.
- :doc:`Ask: how answers are computed </reference/analyst>`: the plans a tile runs.
