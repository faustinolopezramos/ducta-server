Profiles and the semantic model: reference
==========================================

The details behind :doc:`Understand your data </understand>`: for whoever runs the server, calls its API, or wants
to know exactly how it works.

Every dataset is read through an embedded DuckDB that can open only that dataset's files,
with a memory limit, two threads and a time limit.

Profiles
--------

``POST /api/projects/{id}/understand/datasets/{dataset}/profile?env=dev`` measures a
dataset of the catalog (Parquet, CSV, JSON or Excel on this machine) with Ducta's
``profile_dataset``. It reports:

- **Dataset:** rows (always exact), columns, duplicate rows.

- **Each column:**

  - type, missing values and distinct values;
  - whether it could be a key;
  - the most frequent values;
  - numbers: min, max, percentiles, mean, standard deviation and a histogram;
  - dates: first and last;
  - text: the lengths.

- **Findings:** a constant column, a column almost all missing, far outliers, and
  numbers or dates stored as text.

.. list-table::
   :header-rows: 1

   * - Setting
     - Default
     - Effect
   * - ``sample_rows`` (query)
     - 100 000
     - Statistics come from a random sample above this size; the profile says so
   * - ``DUCTA_UNDERSTAND_MEMORY_MB``
     - 1024
     - Memory a profile or discovery may use
   * - ``DUCTA_UNDERSTAND_TIMEOUT_SECONDS``
     - 120
     - A longer read is stopped and reported

- **History.** Every profile is kept (``GET …/profiles``, ``GET …/profile?version=``).
  Profiling data that has not changed returns the last profile, unless ``force=true``.

- **Personal data.** The frequent values, extremes and histogram of personal-data columns
  are dropped before a profile is stored. Nobody can see them in a profile.

  - Personal-data columns are those ``metadata.pii`` lists, and those an approved definition
    classifies as ``pii``, from its approval on.
  - An older profile hides those columns when it is read.

- **Not profiled here:** Delta tables (they need Spark; use ``ducta profile`` where
  Spark runs) and remote storage.

Discovery
---------

``POST /api/projects/{id}/understand/discover`` works from the profiles and returns
four things:

- **Roles:** identifier, date, category, metric, text or boolean, each with its
  reasons.

- **Keys:** a column, or a pair of columns, that is unique and complete over the
  **whole** dataset.

- **Relationships** ``A.x → B.k``, where ``k`` is a key of ``B``. When ``B``'s key is a pair
  of columns, ``A``'s columns with the same names are matched together
  (``devoluciones.(pedido, linea) → lineas.(pedido, linea)``).

  - **Confidence** = ``0.6 · inclusion + 0.3 · name + 0.1 · type``. Inclusion is the
    share of ``x``'s distinct values found in ``k``.
  - **Evidence** comes in sentences, for example "100.0% of the 40 distinct values
    of cliente_id exist in sources.clientes.id".
  - Candidates under 0.5 are dropped.
  - Columns holding personal data are never matched.

- **Similar columns:** close names in different tables, with the same role.

A relationship stays ``suggested`` until someone with ``semantic.approve`` confirms or
rejects it. Running discovery again keeps those decisions.

The semantic model
------------------

Each definition has a kind:

.. list-table::
   :header-rows: 1

   * - Kind
     - What it holds
   * - ``column``
     - The dictionary entry: description, classification (``public``, ``internal``, ``sensitive``, ``pii``), role, rules
   * - ``entity``
     - A business entity: its dataset and key
   * - ``dimension``
     - A column to slice by, or a hierarchy (``levels``: year › quarter › month)
   * - ``metric``
     - ``aggregation`` (``sum``, ``count``, ``count_distinct``, ``avg``, ``min``, ``max``) of ``dataset.column`` with ``filters``, and ``time_column``, the date that places a row in time (the :doc:`analyst </analyst>` needs it for "this month"); or ``expression`` over other metrics, ``[Net sales] / [Orders]``
   * - ``kpi``
     - A metric, a target, ``up`` or ``down``, a period
   * - ``rule``
     - A business rule in words, optionally a Ducta quality check (``{"range": {"column": "importe", "min": 0}}``)
   * - ``synonym``
     - A term and the definitions it may mean
   * - ``context``
     - Business notes

- **Formulas are data, not code.** A filter uses one of ``= != < <= > >= in not_in is_null not_null``. An expression accepts only numbers, ``[metric names]``,
  ``+ - * /`` and parentheses. Nothing is evaluated or turned into SQL here.

- **Checked against the data:**

  - the columns must exist in the latest profile;
  - ``sum`` and ``avg`` take numbers;
  - an expression names existing metrics and does not loop back.
  - A metric's **value** is computed by the analyst's read-only engine
    (``POST /analyst/query``, :doc:`how a question is answered </reference/analyst>`).

- **Ambiguity.** Two metrics can share a word. Example "ventas":

  .. code-block:: json

     {"kind": "metric", "name": "Total facturado",
      "body": {"aggregation": "sum", "dataset": "sources.pedidos", "column": "importe",
               "unit": "EUR", "synonyms": ["ventas"]}}
     {"kind": "metric", "name": "Ventas netas",
      "body": {"aggregation": "sum", "dataset": "sources.pedidos", "column": "importe_sin_iva",
               "filters": [{"column": "estado", "op": "!=", "value": "devuelto"}]}}
     {"kind": "synonym", "name": "ventas", "body": {"targets": ["Ventas netas"]}}

  ``GET /api/projects/{id}/semantic`` then answers
  ``"ambiguous": {"ventas": ["Total facturado", "Ventas netas"]}``. Ducta does not pick
  one.

Versions and approval
~~~~~~~~~~~~~~~~~~~~~

- **Revisions.** A definition has numbered revisions that are never changed. A
  person's revision is a ``draft``; a model's or discovery's is ``suggested``.

- **Approval.** Someone with ``semantic.approve`` approves or rejects a revision.

  - The approved revision is the **official** one.
  - A newer draft does not replace it until that draft is approved too.

- **Separation of duties.** Nobody approves a revision they wrote, except an admin.

- **Stale and deprecated.** If a column a definition uses disappears, the
  definition becomes ``stale``; it is not deleted. ``deprecate`` retires a definition.

.. list-table::
   :header-rows: 1

   * - Method and path (under ``/api/projects/{id}``)
     - Permission
     - Does
   * - ``GET /understand/datasets``
     - ``understand.read``
     - Datasets, whether they can be read, their last profile
   * - ``POST /understand/datasets/{d}/profile``
     - ``understand.run``
     - Profile a dataset
   * - ``GET /understand/datasets/{d}/profile``, ``…/profiles``
     - ``understand.read``
     - A profile, the history
   * - ``POST /understand/discover``
     - ``understand.run``
     - Roles, keys, relationships, similar columns
   * - ``GET /understand/relationships``
     - ``understand.read``
     - Relationships (``status=`` to filter)
   * - ``POST /understand/relationships``
     - ``semantic.write``
     - Propose one by hand
   * - ``POST /understand/relationships/{r}/confirm`` or ``/reject``
     - ``semantic.approve``
     - Decide
   * - ``GET /understand/dictionary?format=json|csv|md``
     - ``understand.read``
     - The data dictionary
   * - ``GET /semantic``, ``GET /semantic/{o}``
     - ``understand.read``
     - Definitions, ambiguous terms; one with its revisions
   * - ``POST /semantic``, ``PUT /semantic/{o}``
     - ``semantic.write``
     - A new definition or a new revision (a draft)
   * - ``POST /semantic/{o}/revisions/{n}/approve`` or ``/reject``, ``POST /semantic/{o}/deprecate``
     - ``semantic.approve``
     - Decide
   * - ``GET /understand/review``
     - ``understand.read``
     - Everything waiting for a decision
   * - ``POST /understand/suggest``
     - ``understand.run`` + ``ai.use``
     - Ask the AI model for suggestions
   * - ``POST /semantic/export?dry_run=true|false``
     - ``semantic.write``
     - What approved definitions would change in the project; write them

Roles:

- **developer:** profiles and proposes;
- **operator:** profiles and approves;
- **viewer:** reads;
- **admin:** everything.

Reading a protected environment (``prod``) takes ``data.read.protected``, as in the rest
of the API.

The data dictionary
-------------------

One row per column of every profiled dataset. Each row combines:

- **from the profile:** type, role, missing values, distinct values, and up to three
  examples (never those of personal data);
- **from the approved definitions:** the description (or ``pending``, while only a draft
  exists) and the classification;
- **from the catalog:** the quality checks on the column;
- **from discovery:** the confirmed relationships.

It exports as CSV (cells are never spreadsheet formulas) or Markdown.

AI suggestions
--------------

``POST /understand/suggest`` asks the server's model (``ducta-server setup``) for:

- column descriptions and classifications;
- relationships;
- metrics, rules and KPIs.

What the model receives:

- dataset and column names, types, roles and profile statistics;
- the relationships found and the catalog's descriptions;
- the values of non-personal category columns with at most 20 values, because a
  metric filters on them.

It never receives rows, any value of a personal-data column, or credentials. The
response includes ``sent``, exactly what was sent. The project's ``ai:`` block applies:
``ai.enabled: false`` refuses, and ``ai.remote: false`` allows only a local model.

How the answer is handled:

- The answer must be JSON in the model's shape.
- Each item is checked like a person's draft. What does not fit is dropped and
  listed in ``dropped``.
- What remains is stored as ``suggested`` revisions and relationships, with the
  provider and model. **Nothing a model proposes is official until a person**
  **approves it**; the code has no path that lets it.

Writing approved definitions to the project
-------------------------------------------

``POST /semantic/export`` first answers what would change (``dry_run=true``, the default).
With ``dry_run=false``, it writes into the catalog through Ducta's project store, which
validates the whole project before keeping anything. It writes:

- column descriptions → ``metadata.columns: {column: description}``;
- columns classified ``pii`` → added to ``metadata.pii``;
- an entity → ``metadata.entity``;
- a rule's check → ``quality.checks.rule_<name>``, run by Ducta with the pipeline.

Only approved, active definitions are written.

Not yet
-------

- **Delta and remote datasets** are not profiled by ducta-server.

See also
--------

- :doc:`Understand your data </understand>`: the guide.
- :doc:`Ask: how answers are computed </reference/analyst>`: how approved metrics answer questions.
