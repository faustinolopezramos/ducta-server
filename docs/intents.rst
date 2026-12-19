Intents
=======

An **intent** says what one dataset must be: its inputs, its columns, its rules, and
examples of rows in with the exact rows out. A model writes the code for it **once**
(``ducta-server compile``). Ducta then **proves** that code against the intent, without a
model, and records the proof in a lock. Runs never call a model: they run ordinary code
you can review.

.. code-block:: text

   intents/x.intent.yaml ──(model, once)──▶ pipelines/x.yaml (Ducta) + pipelines/x.py (model)
            │                                         │
            └── Ducta, no model: examples · types · rules on a sample ──▶ intents/x.lock.json
                                                                              │
                                 a run ducta-server launches ◀── checks the lock (no model)

Intents belong to ducta-server; Ducta, the engine, does not read them. The result you
approve in **Build** is an intent. This page is for writing and checking them yourself.

Why it is built this way
------------------------

- **The model writes one function body.** Ducta writes the pipeline YAML and its quality
  checks, so they are the same every time.
- **The code is proved** on your examples and on a sample of the real inputs, in a
  separate process over a copy of the project. A failed example goes back to the model
  with its rows (yours). A rule that fails on real data goes back by name only: **real**
  **rows never reach the model**.
- **The code is yours.** Edit it, then prove it again without a model
  (``ducta-server compile --verify``).

In the web app
--------------

**Quality › Intents** lists every intent with its state, and tags streaming (``stream``)
and ML (``ml``) ones. To create one, go to **Build › Start from an intent**: **Draft with**
**AI** writes it from a description, **Write it** gives you a file to fill in.

Open an intent to compare what it asks for (want, inputs, columns, examples) with what
was proved (passing examples, rules, sample, and the model that compiled it).

- **Compile**: a model writes the code; you review it before it is saved.
- **Verify**: proves the code again, without a model. Use it after editing the code by
  hand (needs ``pipeline.write``).

From the API: ``GET /api/projects/{id}/intents``, ``GET …/intents/{name}``,
``POST …/intents/{name}/verify`` and the AI job ``kind: intent_compile``.

Write an intent
---------------

Create it by hand:

.. code-block:: bash

   ducta-server intent new daily_store_sales --from raw_sales raw_returns --produces gold.sales.daily_store_sales

Both ends must be catalog datasets: the intent says *what*, the catalog says *where*
(format, path).

Or let a model draft it from a description (it writes only the intent and the catalog
entry of a new output, never code), then check its examples:

.. code-block:: bash

   ducta-server new "net sales per store and day; a return counts on its sale day"

.. code-block:: yaml

   # intents/daily_store_sales.intent.yaml
   intent: 1
   want: >
     Net sales per store and calendar day of the sale. A return subtracts
     from the day of its original sale, not the day it was returned.
     Cancelled orders do not count.
   from: [raw_sales, raw_returns]
   produces: gold.sales.daily_store_sales
   grain: [store_id, sale_date]

   columns:
     store_id:   {type: string, not_null: true}
     sale_date:  {type: date,   not_null: true}
     net_amount: {type: "decimal(12,2)", min: 0, tolerance: 0.01}
     orders:     {type: bigint, min: 0}

   rules:
     freshness: {column: sale_date, max_age_hours: 30}
     row_count: {min: 1}

   examples:
     - name: a return subtracts from its sale day
       given:
         raw_sales:   [{order_id: o1, store_id: s1, ts: "2026-11-18 10:00:00", amount: 100.00, status: paid}]
         raw_returns: [{order_id: o1, ts: "2026-11-19 09:00:00", amount: 20.00}]
       expect:
         - {store_id: s1, sale_date: 2026-11-18, net_amount: 80.00, orders: 1}
     - name: cancelled orders are ignored
       given:
         raw_sales:   [{order_id: o2, store_id: s1, ts: "2026-11-18 12:00:00", amount: 50.00, status: cancelled}]
         raw_returns: []
       expect: []

.. list-table::
   :header-rows: 1

   * - Key
     - Meaning
   * - ``want``
     - What the dataset is, in words. The only free text, and only the model reads it
   * - ``from``
     - Input catalog datasets. A list names the function's parameters after them (``raw_sales``); a mapping ``{param: dataset}`` names them yourself
   * - ``produces``
     - The catalog dataset it writes. Nobody else may write it
   * - ``grain``
     - The columns that identify one row, checked as ``duplicates`` with none allowed. In a streaming intent, within each micro-batch only
   * - ``columns``
     - Every output column, with a Spark ``type`` (``string``, ``bigint``, ``decimal(12,2)``, ``date``…). ``not_null`` becomes ``null_rate``, ``min``/``max`` a ``range`` check. ``tolerance`` bounds a numeric difference when examples are compared
   * - ``rules``
     - Any Ducta check, in the syntax of a node's ``quality.checks``. Clock-bound checks (``freshness``, ``anomaly_detection``…) run with the pipeline, not while compiling
   * - ``examples``
     - Rows in (``given``, by dataset name as in ``from``) and the exact rows out (``expect``). Row order does not count; only the columns an expected row names are compared. ``expect: []`` means no rows. ``start_date``/``end_date`` set the run window when ``requires_dates: true``
   * - ``requires_dates``
     - ``true``: the function receives ``start_date`` and ``end_date``, and every example sets both
   * - ``type``
     - ``batch`` (default), ``streaming`` or ``ml``: the pipeline type it compiles into. See :ref:`Streaming, ML and hybrid <intents-streaming-ml-and-hybrid>`
   * - ``stream``
     - ``type: streaming`` only: ``output_mode`` (``append`` by default, ``update``, ``complete``) and ``trigger``
   * - ``ml_stage``
     - ``type: ml`` only: ``feature_engineering``, the default and for now the only stage an intent compiles

Example rows are typed like the real inputs when those can be read here (their schema
wins): ``ts: "2026-11-18 10:00:00"`` arrives as a timestamp if the source column is one.

.. _intents-streaming-ml-and-hybrid:

Streaming, ML and hybrid
------------------------

Streaming
~~~~~~~~~

``type: streaming`` compiles into a ``kind: stream`` node. The first ``from`` dataset is the
stream (json/csv/parquet with a ``schema``, or Delta). Every other one is a lookup table
(``stream.lookups``). The model writes a transform ``def <name>(df, params)``; Ducta
registers it.

.. code-block:: yaml

   intent: 1
   type: streaming
   want: Valid events (amount zero or more) with the segment of their customer.
   from: [raw.shop.events, silver.crm.customers]   # the stream, then a lookup
   produces: bronze.shop.events_clean
   columns:
     event_id: {type: string, not_null: true}
     amount:   {type: double, min: 0}
     segment:  {type: string}
   examples:
     - name: negative amounts are dropped and the segment is added
       given:
         raw.shop.events:
           - {event_id: e1, customer_id: c1, amount: 5.0, ts: "2026-11-20 10:00:00"}
           - {event_id: e2, customer_id: c1, amount: -1.0, ts: "2026-11-20 10:01:00"}
         silver.crm.customers:
           - {customer_id: c1, segment: gold}
       expect:
         - {event_id: e1, amount: 5.0, segment: gold}

- Each example runs as a **real micro-batch**: read with ``readStream``, through the
  transform, into a memory sink with the intent's output mode and an ``availableNow``
  trigger. What a streaming query refuses (an aggregation without a watermark in append
  mode) fails the example as it would fail the pipeline. Only what the micro-batch emits
  is compared (with a watermark, only closed windows).
- Lookups reach the transform as the engine gives them:
  ``read_lookup(df.sparkSession, params["customers"])``. The static step also runs
  ``ducta stream plan``.
- Rules run on a static sample of the real inputs, and with the pipeline on every
  micro-batch (a blocking gate quarantines the batch). The ``grain`` therefore holds within
  a micro-batch only; deduplicate in the transform when that matters.
- A streaming intent has no ``requires_dates``.

ML
~~~

``type: ml`` compiles a feature-engineering node (``ml_stage: feature_engineering``), proved
like a batch one. Training and evaluation depend on the model, so an intent does not
compile them: write those nodes yourself
(`Ducta's MLOps guide <https://ducta.readthedocs.io/en/stable/mlops.html>`__).

Hybrid
~~~~~~

A hybrid flow is two intents: a batch one producing a table, and a streaming one listing
that table in ``from`` after its stream. Ducta writes ``depends_on`` with the pipelines that
produce a streaming intent's lookups, so a chained run builds the table before the stream
starts. ``type: hybrid`` is refused with this explanation.

Compile it with a model
-----------------------

Choose a model once (``ducta-server setup``, or **AI › Settings**), then:

.. code-block:: bash

   ducta-server compile daily_store_sales --env dev

.. code-block:: text

   Compiling intents/daily_store_sales.intent.yaml  · ollama/qwen2.5-coder:14b locally

     attempt 1  2 problem(s)
       Example 'a return subtracts from its sale day' failed: expected 1 row(s), got 2 ...
       The rule `range_net_amount` failed on a sample of the real inputs (870 rows) ...

     attempt 2  proved

       ✓ static   check + preflight
       ✓ examples 2/2
       ✓ rules    schema · null_rate · duplicates · range_net_amount · range_orders · row_count
                  on a sample: 870 input rows → 90 rows
       · freshness: checked when the pipeline runs

     Coverage  columns 4/4 have an expected value

     Draft 20261120-172640-2ef8fa · 2 file(s)
       + pipelines/daily_store_sales.yaml
       + pipelines/daily_store_sales.py

     [d]iff  [a]pply  [r]evise with a note  [q]uit  › a

   ✓ Applied. Lock written: intents/daily_store_sales.lock.json

.. list-table::
   :header-rows: 1

   * - Option
     - Effect
   * - ``--yes``
     - Apply without asking (CI). Without a terminal and without ``--yes``, nothing is written (exit 3)
   * - ``--env``
     - Environment the real-data sample is read from. If the inputs cannot be read there, the rules are reported as not checked on real data, and the lock says so
   * - ``--sample-rows``
     - Size of that sample (default 5000)
   * - ``--start-date``, ``--end-date``
     - Run window for ``requires_dates: true`` (also with ``--verify``). By default, the window the examples span. The lock keeps the window used
   * - ``--force``
     - Apply a draft that is not proved, to finish by hand. It gets no lock until ``ducta-server compile --verify`` proves it

A draft that is not proved can also be revised: ``ducta-server revise <draft> --note "…"``.

The proof runs in a copy of the project: configuration and the folders the draft writes
into are copied; every other folder (``data/``, ``lib/`` helpers, models) is linked, so large
data costs nothing. The web server proves at most as many intents at once as it runs AI
jobs (2); more answer ``429``.

Write the code yourself
-----------------------

A model is optional. ``--stub`` writes the pipeline YAML and an empty function; you write
the body:

.. code-block:: bash

   ducta-server compile daily_store_sales --stub      # pipelines/daily_store_sales.{yaml,py}
   ducta-server compile --verify daily_store_sales    # prove it, write the lock (edited_by: human)

Run ``--verify`` after editing compiled code too. It never calls a model, and exits 3 when
the code is not proved (the lock is left as it was).

Keep code and intent in step
----------------------------

.. code-block:: bash

   ducta-server intent status          # add --deep to read the inputs' real schemas (starts Spark)

.. code-block:: text

   INTENT             STATE             SINCE LOCK                  DO
   daily_store_sales  ● in sync         —                           —
   customer_ltv       ● intent changed  want, examples              ducta-server compile customer_ltv
   returns_by_reason  ● code edited     pipelines/returns_by_…      ducta-server compile --verify returns_by_reason
   stock_snapshot     ● source changed  raw_stock: catalog entry…   ducta-server compile stock_snapshot

Before every run it launches (web app, schedule or Sentinel), ducta-server makes the same
check, in milliseconds and without a model. In a **protected environment** (``prod`` by
default; see ``server.protected_environments``) it refuses code that no longer answers
its intent. Elsewhere it warns and runs:

.. code-block:: text

   ✗ customer_ltv was compiled from an older intent.
     since the lock: want, examples
     prod is protected, so Ducta will not run code that no longer matches its intent.
     fix:  ducta-server compile customer_ltv

In a chain, a protected environment refuses before the chain's **first** step.

.. warning::

   A run started with ``ducta start`` is **not** checked: the engine knows nothing about
   intents. Where that matters, run ``ducta-server intent status`` in CI and fail the build
   unless every intent is in sync.

When only an intent's checks changed (``rules``, ``min``/``max``, ``not_null``, ``grain``), the
code may still answer it. ``ducta-server compile --verify`` regenerates
``pipelines/<name>.yaml`` from the intent, keeps your function and proves it against the
new checks, without a model.

An intent owns its files
------------------------

``pipelines/<name>.yaml`` and the intent's module change only through the intent:

- ``ducta-server fix``, ``ducta-server extend``, quality proposals and Sentinel's fix drafts
  refuse an intent's pipeline and point at ``ducta-server compile <name>``. A new check is a
  rule in the intent.
- Documentation proposals leave its file out, and no other draft may write those files.
- Editing the code by hand is allowed: prove it with ``ducta-server compile --verify <name>``.

Not covered yet
---------------

- One intent compiles into one node. Several datasets are several intents; a hybrid flow
  is a batch intent plus a streaming one.
- A streaming intent reads one stream (no stream-stream joins). ML intents compile
  features only, not training or evaluation.
- Sentinel does not yet propose a recompile when a source changes;
  ``ducta-server intent status --deep`` shows it.

See also
--------

- :doc:`AI: drafting, fixing and reviewing </ai>`: choosing the model and the other drafts.
- :doc:`Command line </cli>`: ``intent``, ``compile`` and their options.
