REST API
========

The web app talks to ducta-server through this REST API, and so can your own tools: a
scheduler, CI or a script. The API does everything the web app does, with the same
accounts and permissions.

Basics
------

- **Served by** ``ducta-server ui`` or ``ducta-server server start`` (:doc:`Command line </cli>`),
  on the same port as the web app.
- **Prefix.** Every domain route is under ``/api`` (no ``/v1`` segment). Health probes are not.
- **Interactive docs** at ``/docs`` (Swagger UI) and ``/redoc``; the OpenAPI schema at
  ``/openapi.json``. With ``AUTH_ENABLED=true`` these three are served only when ``DEBUG=true``,
  because the schema lists every route.
- **Storage.** Run history, logs and accounts go to the database ``DATABASE_URL`` names:
  SQLite at ``~/.ducta/executions.db`` when unset, PostgreSQL
  (``postgresql+asyncpg://user:pass@host:5432/ducta``) for a shared server.
  ``DATABASE_URL=""`` (set but empty) keeps history in memory. The app run directly
  (``uvicorn ducta_server.server.main:app``) is in memory unless ``DATABASE_URL`` is set.
- Ducta's own CLI does not serve the API, and has no ``ui`` or ``server`` command: the
  API and the UI are ducta-server's (``ducta-server ui``).

Resources
---------

.. list-table::
   :header-rows: 1

   * - Resource
     - What it does
   * - ``/health``, ``/health/ready``, ``/health/platform``
     - Liveness and readiness probes, platform info. No auth, no ``/api`` prefix
   * - ``/api/auth``
     - Login, logout, token refresh and the current user (JWT). ``GET /api/auth/config`` (no auth) says whether the server asks for credentials. With authentication off, ``POST /api/auth/refresh`` hands out a session for the development admin, so the web app opens without a login page
   * - ``/api/workspace``
     - Connect a workspace (local path or Git URL), auto-detect, browse directories. ``/api/workspace/files`` lists its files
   * - ``/api/projects``
     - Projects and their pipelines: create, import, update, delete; execute, preflight and sweep a pipeline; its datasets, dependencies and node schemas. ``GET .../pipelines/{name}/ml-plan?env=`` says what each ML node is given (as ``ducta config show --ml``) and, for a serving node, ``model_resolution``. The editor endpoints are in :ref:`Editing and inspecting a project <server_api-editing-and-inspecting-a-project>`
   * - ``/api/projects/{id}/sources``
     - Upload files, connect databases, import them as datasets (:doc:`Data sources: reference </reference/connections>`)
   * - ``/api/projects/{id}/understand``, ``/api/projects/{id}/semantic``
     - Profiles, discovered keys and relationships, the data dictionary, the semantic model with revisions and approvals, AI suggestions, writing approved definitions to the project (:doc:`Profiles and the semantic model </reference/understand>`)
   * - ``/api/projects/{id}/analyst``
     - Ask: questions answered from approved metrics (the model writes a plan, never SQL), conversations, a plan without a model (``/analyst/query``) and the audit (:doc:`Ask: how answers are computed </reference/analyst>`)
   * - ``/api/nodes``
     - Nodes of the workspace, their Python code and their run history
   * - ``/api/configs``, ``/api/environments``
     - A project's settings and catalog per environment, and its environments
   * - ``/api/executions``
     - List, inspect, cancel, retry and bulk-cancel runs; their logs and errors. See :ref:`Runs <server_api-runs>`
   * - ``/api/projects/{id}/certificates``, ``/api/certificates/verify``
     - Run certificates: list, show, verify, diff and reproduce; verify an uploaded certificate
   * - ``/api/quality``
     - Checks, reports, trends and scores; run checks; validate a node's quality configuration. ``GET /api/quality/checks`` describes each check (description, default severity, parameters as JSON Schema). ``GET /api/quality/summary`` is the per-dataset overview
   * - ``/api/mlops``
     - Experiments, runs, model registry, promotion and garbage collection. See :ref:`Models <server_api-models>`
   * - ``/api/schedules``
     - Cron schedules for pipelines
   * - ``/api/ingestion``
     - The connections that ``kind: ingest`` nodes read from the project's files: list and test them. New ones go under ``/api/connections`` (:doc:`Data sources: reference </reference/connections>`)
   * - ``/api/templates``
     - List templates and generate a project into ``projects/``
   * - ``/api/git``
     - The workspace repository: status, branches, history, diffs (including the uncommitted diff and a file at any commit), blame, commit, pull/push, revert

.. _server_api-runs:

Runs
~~~~

- Live logs over WebSocket at ``/api/ws/logs/{execution_id}``.
- Given a workspace, the list also includes runs started from the CLI, read from their
  run certificates (``origin: "cli"``; their id is the certificate's ``run_id``; no logs).
- A run left ``pending`` or ``running`` by a server that stopped is ``interrupted``.
- ``GET .../{id}/diagnosis`` says why a run failed: the kind of failure, where, and what
  changed since the last good run.
- ``POST .../{id}/resume`` continues a run paused at a data breakpoint.
- ``GET /api/executions/{id}/streaming`` is the live state of a streaming or hybrid run:
  per pipeline its status and uptime; per node its query state (``active``, ``failed``,
  ``skipped``, ``stopped``), the latest batch's throughput and the model it scores with.
  ``active`` turns false once the run holds no engine.

.. _server_api-models:

Models
~~~~~~

- Each model lists the nodes that serve it (``served_by``); each version its stage,
  metrics, features and artifact hash.
- A run carries its final ``metrics``, its ``parameters`` (hyperparameters) and, apart, the
  ``internal_parameters`` Ducta records for itself.
- ``GET /api/mlops/run-table``: every run of a pipeline in one table, with the model it
  registered and its certificate (``sort_by``, ``ascending``, ``verify_certificates``).
- Each model says which version is in Production (``production_version``) and why the
  policy refused the latest (``latest_refusal``).
- ``GET /api/mlops/models/{name}/history``: the audit log (who, when, why).
- ``GET /api/mlops/models/{name}/versions/{version}/promotion-check``: whether a promotion
  to Production would pass the policy, changing nothing.
- A promotion is recorded as the signed-in user; with ``force`` it needs a ``reason``.
  ``GET /api/mlops/status`` carries the ``promotion_policy``. A run whose pipeline retrained
  records it in ``retrain``.

Projects and configuration
--------------------------

The API reads and writes the same files the CLI runs
(`Ducta's configuration guide <https://ducta.readthedocs.io/en/stable/configuration.html>`__).
A workspace is one project (``ducta.yaml`` at its root) or a folder whose
``projects/<id>/`` sub-folders are projects. A project's description, variables and
timestamps live in its ``ducta.yaml`` (``description`` and ``metadata``).

- **Every write edits the YAML in place**, keeping comments and key order.
- **Every write is validated against every environment** before it is kept. An edit that
  would make any environment invalid is refused with the problems, and the files are left
  untouched.
- **Saving never commits.** Commit from the web app's Changes panel or with Git.
- **Concurrency.** The token is a hash of the file's content (still returned as
  ``commit_sha``). Send back the one you read (``expected_commit_sha`` for nodes and configs,
  ``expected_sha`` for pipelines). If someone else saved in between, the answer is ``409``
  instead of an overwrite.

.. _server_api-editing-and-inspecting-a-project:

Editing and inspecting a project
--------------------------------

What the web app's editor and inspector use, all under ``/api/projects/{id}``. None of them
imports project code unless it says so, and none commits.

.. list-table::
   :header-rows: 1

   * - Endpoint
     - What it does
   * - ``POST .../validate``
     - Validates the project *with unsaved edits*, without writing: the loader in every environment, then each node's ``run:`` against its function's signature. Each problem has file, line, node and, when there is one, a fix
   * - ``GET``/``PUT .../pipelines/{name}/source``
     - A pipeline's YAML as written. Replacing it keeps the file only if the whole project still validates
   * - ``POST .../pipelines/{name}/ops``
     - Canvas edits (connect a dataset, add or remove a node, set a key) applied in place. The response has the inverse operations, for undo
   * - ``POST .../pipelines/{p}/nodes/{n}/extract-template``, ``POST .../pipelines/{p}/extract-subpipeline``
     - Move a node into ``templates/nodes/`` (``use``/``with``), or several nodes into ``templates/pipelines/`` (``use: pipeline:<name>``), in one validated transaction. ``GET .../templates/nodes`` and ``.../templates/pipelines`` list them
   * - ``GET .../schema``, ``.../locations``, ``.../code-index``, ``.../ruff-config``
     - Editor support: the JSON Schema; where each dataset, pipeline and node is written (``file:line``); which function each node runs; the project's Ruff settings
   * - ``GET .../lsp``, ``GET .../debugger``
     - Whether a Python language server is available (``LSP_COMMAND``) and whether a run can be debugged. The editor uses them over WebSockets at ``/api/ws/projects/{id}/lsp`` and ``/api/ws/projects/{id}/debug``
   * - ``GET .../pipelines/{name}/nodes/{node}/effective-config``, ``GET .../environments/compare``
     - A node's settings per environment and where each comes from; every effective value side by side across environments
   * - ``GET .../datasets/{dataset}/preview``
     - Columns and first rows of a dataset in ``env``. See :ref:`Rows and personal data <server_api-rows-and-personal-data>`
   * - ``GET .../pipelines/{p}/nodes/{n}/column-lineage``
     - Source columns of each column an ingest node writes, parsed from its SQL. Python transforms are not analysed
   * - ``POST .../quality/try``, ``POST .../quality/failing-rows``
     - Run a draft quality block on a dataset without saving; the rows a row-level check fails on. SQL rules are interpreted on the sampled rows (columns, literals, comparisons, ``AND``/``OR``/``NOT``, ``IS NULL``, ``IN``, ``BETWEEN``, ``LIKE``/``ILIKE``, arithmetic, ``coalesce``, ``length``, ``upper``, ``lower``, ``trim``, ``abs``). Anything else is "not tried here" and still runs on Spark
   * - ``GET .../nodes/{n}/tests``, ``POST .../nodes/{n}/tests/snapshot``, ``POST .../tests/run``
     - The tests covering a node; write a snapshot test from its inputs; run the tests with pytest (runs project code: needs ``pipeline.execute``)
   * - ``GET .../staleness``, ``GET .../pipelines/{name}/last-success``
     - Nodes changed since their pipeline's last successful run; that run and its commit
   * - ``GET .../metrics``
     - Runs, success rate, p50/p95 duration and SLA freshness per pipeline and node, from the run certificates
   * - ``.../comments``
     - Comment threads on nodes and code lines: list, start, reply, resolve/reopen, delete. Stored in ``.ducta/comments/<id>.json``, to commit with the project
   * - ``GET .../alerts``, ``POST .../alerts/test``, ``POST .../alerts/check``
     - The ``server.alerts`` rules of ``ducta.yaml``; send a test message; alert on pipelines late for their ``metadata.sla`` (call it from a schedule, or set ``SLA_CHECK_MINUTES``)
   * - ``GET .../governance``
     - Protected environments (the server's ``DUCTA_PROTECTED_ENVIRONMENTS``, default ``prod,production``, plus the project's ``server.protected_environments``) and whether the current user may run there (``pipeline.execute.protected``)

Trigger a run from another tool
-------------------------------

A scheduler or CI system (Airflow, Prefect, GitHub Actions…) starts a run per project and
pipeline:

.. code-block:: bash

   curl -X POST "http://localhost:8000/api/projects/<project_id>/pipelines/sales_etl/execute" \
        -H "Content-Type: application/json" \
        -H "Authorization: Bearer <access_token>" \
        -d '{"env": "prod"}'

- **Body:** ``env`` (default ``"base"``), ``node_name``, ``dry_run``, ``validate_only``,
  ``start_date``, ``end_date``, ``scope`` (``pipeline``, ``selected``, ``from``, ``after``, ``until`` or
  ``stale``) with ``nodes``, ``sample_rows``, ``pause_after``, ``hyperparams``, ``model_version``,
  ``sanity_only``, ``reuse_upstream``, ``rerun_all`` and ``debug``. The full schema is
  ``ExecuteRequest`` at ``/docs``.
- **Answer:** ``202 Accepted`` with a run record (``id``, ``status``…). Poll it with
  ``GET /api/executions/{execution_id}``.

Deployment model
----------------

ducta-server is a **single-node service**. Know this before you put it behind a load
balancer:

- **Run state is in memory, per process.** Running runs, their logs, the concurrency
  queue (``MAX_CONCURRENT_EXECUTIONS``, default 5), rate-limit counters and schedules live
  in the worker process. There is no distributed queue.
- **Pipelines run on the API host**, inside the API process or each in its own process
  (``RUN_ISOLATION``). The host needs the pipelines' runtime (Spark, drivers).
- **Several workers split the state.** With ``WORKERS > 1`` each worker has its own runs,
  rate limits and schedules. The scheduler is then disabled, and SQLite is refused.

**Recommended:** one API process (``WORKERS=1``) per node, behind a reverse proxy that
terminates TLS, with PostgreSQL so history survives restarts. To scale, scale the compute
(a Spark cluster, Databricks) and raise ``MAX_CONCURRENT_EXECUTIONS``.

.. _secure-startup-checklist:

Secure startup checklist
------------------------

The defaults are for one person on one machine: bound to ``127.0.0.1``, no authentication,
history in a local SQLite file (in memory when the app is run directly). They are **not**
safe once anyone else can reach the server.

Before exposing it, set ``ENVIRONMENT=production`` (it turns the main checks below into
startup errors) and go through this list:

.. list-table::
   :header-rows: 1

   * - Setting
     - Recommended
     - Why
   * - ``ENVIRONMENT``
     - ``production``
     - Requires ``AUTH_ENABLED=true``, a non-default ``JWT_SECRET_KEY`` and a ``DUCTA_ADMIN_PASSWORD``
   * - ``AUTH_ENABLED``
     - ``true``
     - Requires a valid JWT on every domain route. Off by default; the server logs a ``SECURITY`` warning when it is off on a non-local address
   * - ``JWT_SECRET_KEY``
     - a long random value
     - Signs access tokens. The default ``change-me-in-production`` is refused in production, and with accounts on any address other than ``127.0.0.1``/``localhost``/``::1`` (on loopback it only warns)
   * - ``DUCTA_ADMIN_PASSWORD``
     - a strong password
     - Password of the ``admin`` user created at startup when accounts are on. On loopback outside production, unset means ``admin``. In production, or on an address others reach, unset or ``admin`` stops the server
   * - ``CORS_ORIGINS``
     - an explicit list
     - Avoid ``*``; a wildcard with credentials is always refused. A ``POST``, ``PUT``, ``PATCH`` or ``DELETE`` from an ``Origin`` that is neither the server's nor listed gets ``403``
   * - ``ALLOWED_HOSTS``
     - the names users type
     - Host names it answers to, besides ``localhost``, ``127.0.0.1`` and ``::1`` (comma-separated or JSON; ``*.company.com`` matches subdomains). Any other ``Host`` gets ``400`` (DNS rebinding guard). On ``0.0.0.0`` with no list, no ``Host`` is checked and the server warns
   * - ``DUCTA_PROTECTED_ENVIRONMENTS``
     - ``prod,production``
     - Protected in every project: running there takes ``pipeline.execute.protected``; their rows and data files, ``data.read.protected``. A project's ``server.protected_environments`` adds to this list and cannot remove from it. Empty: only the projects' lists
   * - ``DUCTA_SECRET_REFERENCES``
     - your team's secret prefixes (``vault:secret/data/ducta/``)
     - Where a connection's credential may point in a secret store (``ref:<backend>:<locator>``), read with the server's identity. Unset: only an admin may add a reference; ``*``: anywhere
   * - ``ALLOW_SQLITE_WITH_ACCOUNTS``
     - ``false``
     - With accounts on a server others reach, a SQLite ``DATABASE_URL`` is refused: runs execute as the server's OS user and could rewrite the ``users`` table. ``true`` accepts it, for a team whose developers are all trusted as admins
   * - ``RUN_ISOLATION``
     - ``process`` (``auto`` gives it with accounts)
     - ``process``: each run in its own process, without ``JWT_SECRET_KEY``, ``DUCTA_ADMIN_PASSWORD`` or ``DATABASE_URL`` in its environment and without access to the server's memory; cancel or timeout stops it and its Spark JVM; runs of different pipelines go in parallel up to ``MAX_CONCURRENT_EXECUTIONS``; Spark starts once per run. ``thread``: inside the server, one at a time, Spark kept warm. ``auto``: ``process`` with ``AUTH_ENABLED=true``, else ``thread``. Debug runs always get their own process
   * - ``RATE_LIMIT_ENABLED``
     - ``true``
     - The in-process sliding-window limiter. Also rate-limit in the proxy or WAF
   * - ``LOGIN_MAX_ATTEMPTS`` / ``LOGIN_WINDOW_SECONDS`` / ``LOGIN_LOCKOUT_SECONDS``
     - ``5`` / ``900`` / ``300``
     - That many wrong passwords for one user from one address within the window lock that pair out (``429`` with ``Retry-After``). ``0`` for attempts or lockout turns it off. The count is per process: with several workers, also limit ``/api/auth/login`` in the proxy
   * - ``DATABASE_URL``
     - a PostgreSQL DSN
     - Keeps runs, logs and users. Unset: SQLite at ``~/.ducta/executions.db``; empty: in memory, lost on restart. Use ``postgresql+asyncpg://...`` for anything shared
   * - ``HOST``
     - ``127.0.0.1`` behind a proxy
     - Bind a public interface only on purpose, and terminate TLS in a proxy

Other settings
~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1

   * - Setting
     - Default
     - What it does
   * - ``EXECUTION_TIMEOUT_SECONDS``
     - ``3600``
     - Default run timeout
   * - ``MAX_SWEEP_SIZE``
     - ``50``
     - Most combinations one sweep may expand to
   * - ``MAX_EXECUTIONS_IN_MEMORY`` / ``EXECUTION_RETENTION_SECONDS``
     - ``500`` / ``21600``
     - Run records kept in memory, and for how long after they finish (the database keeps all)
   * - ``EXECUTION_LOG_BUFFER_SIZE`` / ``EXECUTION_LOG_DB_BATCH_SIZE``
     - ``100000`` / ``50``
     - Log lines kept per run, and written per database insert
   * - ``EXECUTION_MAINTENANCE_INTERVAL_SECONDS``
     - ``300``
     - How often finished runs are pruned from memory
   * - ``RATE_LIMIT_REQUESTS`` / ``RATE_LIMIT_WINDOW_SECONDS``
     - ``100`` / ``60``
     - Requests per client per window. ``RATE_LIMIT_REDIS_URL`` shares the counters between workers
   * - ``RATE_LIMIT_MAX_KEYS`` / ``RATE_LIMIT_CLEANUP_INTERVAL_SECONDS``
     - ``10000`` / ``300``
     - Bound and cleanup interval of the in-memory counters
   * - ``REVOCATION_REDIS_URL``
     - unset
     - Redis for logged-out tokens, shared between workers and across restarts. Falls back to ``RATE_LIMIT_REDIS_URL``, then memory
   * - ``JWT_EXPIRATION_HOURS`` / ``JWT_ALGORITHM``
     - ``24`` / ``HS256``
     - Token lifetime and signature algorithm
   * - ``CORS_ALLOW_CREDENTIALS`` / ``CORS_ALLOW_METHODS`` / ``CORS_ALLOW_HEADERS``
     - ``true`` / ``*`` / ``*``
     - The rest of the CORS policy
   * - ``CONFIG_CACHE_TTL_SECONDS``
     - ``300``
     - How long a project's resolved configuration is cached
   * - ``MAX_GIT_LOG``
     - ``500``
     - Commits returned by the Git history routes
   * - ``LOG_LEVEL`` / ``LOG_FORMAT``
     - ``INFO`` / ``auto``
     - Server logs. ``auto`` writes text on a terminal and JSON when piped (containers); ``json`` or ``text`` force one
   * - ``LSP_COMMAND`` / ``LSP_MAX_PROCESSES``
     - first found / ``4``
     - Python language server of the code editor (``off`` disables it), and how many at once
   * - ``SLA_CHECK_MINUTES`` / ``SLA_CHECK_ENV``
     - ``0`` / ``prod``
     - How often late pipelines (``metadata.sla``) are looked for, and where. ``0``: never
   * - ``DUCTA_PUBLIC_URL``
     - unset
     - The address users open; alerts link to runs with it
   * - ``APP_NAME`` / ``RELOAD``
     - ``Ducta API`` / ``false``
     - Name on the OpenAPI page; auto-reload, for development only

.. _roles-and-permissions:

Roles and permissions
---------------------

With ``AUTH_ENABLED=true`` each route checks one permission, granted by the user's roles.
With authentication off, every request runs as a local admin.

- ``GET /api/auth/me`` returns the user's ``roles``, ``permissions`` (``["*"]`` for an admin),
  ``project_roles`` and ``project_permissions_by_id``. The web app hides or disables what
  the user may not do; the server enforces it regardless.
- A project role counts only when everything a request names (source, path, files, runs,
  schedules) is inside that one project.
- Any role but ``admin`` and ``member`` can be given in a single project; it adds to the
  person's global role.

.. list-table::
   :header-rows: 1

   * - Role
     - Permissions
   * - ``admin``
     - ``*`` (everything)
   * - ``developer``
     - Read and write on workspace, configs, pipelines, nodes, datasets, Git, repositories, executions, projects, quality, ingestion and templates; ``pipeline.execute``, ``quality.run``, ``git.revert``, ``model.promote``, ``model.delete``, ``ai.use``, ``sentinel.read``, ``data.read.pii``, ``source.read``/``source.write``, ``understand.read``, ``understand.run``, ``semantic.write``, ``analyst.ask``, ``analyst.query``. **Not:** ``model.promote.production`` or ``data.write.protected`` (admin only)
   * - ``operator``
     - ``pipeline.execute`` and ``pipeline.execute.protected``, ``quality.run``, ``execution.write`` (cancel, resume), ``data.read.protected``, ``sentinel.read``, ``sentinel.manage``, ``understand.run``, ``semantic.approve`` (never its own revision), ``analyst.ask``, ``analyst.query``, ``run.certify``, and everything a viewer reads. Edits nothing else
   * - ``viewer``
     - ``workspace.read``, ``project.read``, ``config.read``, ``pipeline.read``, ``node.read``, ``dataset.read``, ``git.read``, ``repository.read``, ``execution.read``, ``quality.read``, ``ingestion.read``, ``template.read``, ``sentinel.read``, ``source.read``, ``understand.read``, ``analyst.ask``, ``analyst.query``
   * - ``member``
     - ``workspace.read`` only. No project until given a role with ``ducta-server server user grant <name> <project> <role>``

.. warning::

   Whoever can write code and run it (``workspace.write`` and ``pipeline.execute``: the
   ``developer`` role) runs that code on the server.

   - With ``RUN_ISOLATION=thread`` the code runs inside the API process and can read the
     server's settings, ``JWT_SECRET_KEY`` included, and so sign itself any role.
   - With ``process`` (the default with accounts) it cannot read the server's memory or
     secrets, but it runs as the same OS user: it can read and write the files the server
     can (a ``.env`` beside it, a SQLite database). On macOS it can list the server's
     environment (``ps eww``); on Linux the server closes ``/proc/<pid>/environ``.

   Pass secrets as environment variables, use PostgreSQL, keep no ``.env`` the runs can reach,
   or run the server in its own container. The server says which applies at startup.

Routes that need more than their name suggests
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

- **Preflight** (``POST .../pipelines/{name}/preflight``) needs ``pipeline.execute``: its
  deep check imports the project's modules, which runs their top-level code.
- **Stream plan** (``POST .../pipelines/{name}/stream-plan``) needs ``pipeline.execute`` for
  the same reason. It imports the transform modules in a subprocess, starts no Spark, and
  answers what ``ducta stream plan`` prints per node.
- **A protected run's output.** Logs, errors and diagnosis stay readable with
  ``execution.read``, so whoever sees a run can debug it. They may quote data: keep
  ``print(df)`` out of prod code. Reading them is audited.
- **Stream rows** (``GET /api/executions/{id}/streaming/nodes/{node}/rows``) needs
  ``execution.read``. It reads the end of the node's sink (parquet, Delta, json or csv,
  newest first) and refuses a sink outside the project's folders. A kafka, console,
  memory or remote sink answers ``available: false`` with a ``reason``.
- **A Git URL as source** (``?source=``, ``X-Source-Path``, or ``POST /api/workspace/select``)
  needs ``repository.write``, because the server clones it. The operator's
  ``DUCTA_WORKSPACE`` is not checked.
- **Models.** Promoting a version needs ``model.promote``; deleting versions, and the
  garbage collection that does it, ``model.delete``.
- **AI** (:doc:`AI </ai>`). Drafting needs ``ai.use``; applying a draft, also ``pipeline.write``.
  Choosing the server's model and keeping its key need ``ai.configure`` (admin): a remote
  provider receives project configuration. Architect runs as two more job kinds
  (``architect_plan``, ``architect_build``).
- **Sentinel.** Status and incidents need ``sentinel.read``. Pausing, resolving, ignoring
  or asking for a re-run needs ``sentinel.manage`` (operator, admin); the re-run is the
  person's, and refused in a protected environment. Asking the model for a proposal is
  the AI job ``kind: sentinel_propose`` (``ai.use`` and ``sentinel.read``).
- **Testing an unsaved ingestion connection** needs ``ingestion.write``: the server
  connects to whatever host and port the caller sends.

.. _server_api-rows-and-personal-data:

Rows and personal data
~~~~~~~~~~~~~~~~~~~~~~

- **Protected environments.** Routes that return a dataset's rows (preview, failing rows,
  stream rows, trying checks) refuse a protected environment's rows without
  ``data.read.protected`` (operator, admin). Developers do not see prod rows, as they
  cannot run there.
- **Protected files.** The same goes for the files those rows live in (``<output>/<env>/``
  and every catalog path of a protected environment): the file API, Git diffs, blame and
  ``file-at`` refuse them without ``data.read.protected``, and whole-commit diffs leave them
  out. Writing or deleting them takes ``data.write.protected`` (admin).
- **Personal data.** Columns listed in ``metadata.pii`` read ``••••`` without ``data.read.pii``
  (developer, admin). A check or rule that names one is refused (``403``): its failing-row
  count would reveal the values one guess at a time. This also applies to
  ``POST /api/quality/run`` on a workspace file, to snapshot tests (``metadata.pii`` columns
  are written as stand-ins for everyone) and to AI ``quality``/``docs`` proposals.
- Deleting a protected environment's quality reports takes ``pipeline.execute.protected``.
- Environment names are compared as the configuration reads them: ``PROD`` and
  ``Production`` are ``prod``.
- **Audit.** Every write is recorded in ``.ducta/audit.log``. With accounts on, so is every
  request that read a protected environment's rows, files or run output, or unmasked
  ``metadata.pii`` columns, under ``data_reads`` (``protected_rows``, ``protected_file``,
  ``protected_run_output``, ``pii``).

A test (``tests/server/test_rbac.py``) walks every route and fails if a viewer can reach
one that writes, so no route ships without a permission.

See also
--------

- :doc:`Running ducta-server </server>`: accounts and the main settings.
- :doc:`Security </security>`: how to report a vulnerability, and the threat model.
- :doc:`FastAPI integration </tutorials/fastapi_integration>`: build your own API on the
  server's classes.
