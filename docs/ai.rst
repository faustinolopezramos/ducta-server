AI: drafting, fixing and reviewing
==================================

ducta-server uses an AI model to draft pipelines, fix them, review them and explain
failed runs. You choose the model: a **local** one (Ollama, LM Studio, vLLM, llama.cpp),
where nothing leaves your machine, or a **remote** one with an API key (Anthropic, OpenAI,
Gemini or any OpenAI-compatible endpoint). Everything else in ducta-server works without
a model.

- **You decide.** Nothing is written until you accept a draft. A draft is never run or
  committed for you.
- **Drafts are checked first**, with the same validation as ``ducta check``. Problems go
  back to the model before you see the draft.
- **The model never receives your data rows.** It sees names, types, configuration and
  code: see :ref:`What the model sees <ai-what-the-model-sees>`.

In the web app
--------------

Every AI draft works the same way:

1. You watch each attempt. **Stop** ends it; **Run in background** lets you keep working.
2. You see the files and what changes in them.
3. You choose **Apply**, **Ask for changes…** or **Discard**. Apply writes the files; it
   never runs or commits them.

.. list-table::
   :header-rows: 1

   * - You want to
     - Go to
   * - Get a result from your data
     - **Build**: say the result and approve each step (:doc:`Getting started </getting_started>`)
   * - Train a model, design several pipelines, or start from an intent
     - **Build › Other ways to start**. For several pipelines the model designs first: it may ask questions, then shows a map of the datasets and its assumptions before writing code
   * - Describe what has no description
     - **AI › Improve › Write descriptions**, or **Document with AI** in **Pipelines**
   * - Know what to improve in a pipeline
     - **AI › Review pipeline**, at the top of the pipeline. Each finding has **Draft a fix**; each idea, **Add this node**
   * - Add steps to a pipeline
     - **AI › Add nodes with AI**, at the top of the pipeline
   * - Repair a pipeline with errors
     - **Fix with AI**, above its problems
   * - Understand a failed run
     - **Explain with AI** on the run's page. **Fix with AI**, beside it, drafts the fix
   * - Add quality checks to a node
     - **Propose with AI**, in the node's **Quality** tab. They are measured on the data of the environment you pick
   * - Find an earlier draft
     - **AI › Drafts**
   * - Have failures watched and retried
     - **Runs › Reliability**: Sentinel's incidents, with explanation, timeline and drafted fix. **Mark resolved**, **Ignore** or **Re-run** (never in a protected environment)
   * - Choose or compare models
     - **AI › Settings**. It applies to the whole server; everyone with ``ai.use`` sees it, only an admin (``ai.configure``) changes it

Choose a model
--------------

The model belongs to the machine, not the project. It is kept in ``~/.ducta/ai.toml``
(``DUCTA_HOME`` moves it), never in ``ducta.yaml``.

.. code-block:: bash

   # Local: the server's largest code model, or --model to choose
   ducta-server setup --provider ollama
   ducta-server setup --provider lmstudio --model qwen2.5-coder-14b-instruct
   ducta-server setup --provider openai_compatible --base-url http://gpu-box:8000/v1 --model my-model

   # Remote, with an API key
   ducta-server setup --provider anthropic            # claude-opus-5-5 by default
   ducta-server setup --provider openai --model <model>
   ducta-server setup --provider gemini --model <model>

   ducta-server doctor                                # configuration, key source, connection

.. list-table::
   :header-rows: 1

   * - Provider
     - Default endpoint
     - Key
   * - ``ollama``
     - ``http://localhost:11434/v1``
     - none
   * - ``lmstudio``
     - ``http://localhost:1234/v1``
     - none
   * - ``openai_compatible``
     - ``--base-url`` (required)
     - ``--api-key-env``, if it needs one
   * - ``openai``
     - ``https://api.openai.com/v1``
     - ``OPENAI_API_KEY``
   * - ``anthropic``
     - ``https://api.anthropic.com``
     - ``ANTHROPIC_API_KEY``
   * - ``gemini``
     - ``https://generativelanguage.googleapis.com/v1beta/openai``
     - ``GEMINI_API_KEY``

Other settings in ``ai.toml``:

.. list-table::
   :header-rows: 1

   * - Key
     - Default
     - Meaning
   * - ``timeout_seconds``
     - ``300``
     - Time per request. Raise it for a slow local model
   * - ``max_attempts``
     - ``3``
     - Attempts to fix validation problems
   * - ``context_tokens``
     - ``16384``
     - Ollama's context window
   * - ``max_output_tokens``
     - the provider's (Anthropic: 64000)
     - Longest answer. Some OpenAI-compatible servers (Groq) stop a reasoning model at 4096 and cut a review off: raise it when a message says the answer was cut off
   * - ``effort``
     - ``high``
     - Anthropic only: ``low`` … ``max``, on the models that take it

- ``DUCTA_AI_PROVIDER``, ``DUCTA_AI_MODEL`` and ``DUCTA_AI_BASE_URL`` override the file for one
  shell.
- Running ``ducta-server setup`` again, or saving **AI › Settings**, changes only the keys
  it is given. Switching provider drops the old provider's model, URL, key variable and
  effort.
- With Anthropic, instructions and project context are sent with prompt caching: later
  attempts and revisions of a draft pay a fraction for them.
- OpenAI's reasoning models take no ``temperature``; the request is retried once without it.

API keys
~~~~~~~~

A key is read from the provider's variable (``ANTHROPIC_API_KEY``, ``OPENAI_API_KEY``, or the
one named with ``--api-key-env``) and, failing that, from the system keychain (macOS
Keychain, Windows Credential Locker, Secret Service):

.. code-block:: bash

   ducta-server login      # asks for the key, hidden, and keeps it in the keychain
   ducta-server logout

- Ducta never writes a key to a file. ``ducta-server doctor`` shows it masked.
- A key goes only to the endpoint it belongs to. A keychain key is bound to the endpoint
  it was stored for (kept for ``openai``, it is sent only to ``api.openai.com``), and
  ``ANTHROPIC_API_KEY``/``OPENAI_API_KEY`` go only to their provider's API.
- If ``--base-url`` points elsewhere (a gateway, a proxy), name a variable of its own with
  ``--api-key-env NAME``, or run ``ducta-server login`` after ``ducta-server setup --base-url …``.

.. _choosing-a-local-model:

Choosing a local model
~~~~~~~~~~~~~~~~~~~~~~

Valid YAML and matching code need a code model of about 7B parameters or more, for
example ``qwen2.5-coder:7b`` or ``:14b``. A small general model such as ``llama3.2`` (3B)
usually runs out of attempts: the draft is saved with its problems and does not validate.
Without ``--model``, ``ducta-server setup`` picks the largest code model the server has, and
says so when it has none.

Draft an intent
---------------

``ducta-server new`` turns a description into an **intent**: what one dataset must be,
with example input rows and the exact rows out (:doc:`Intents </intents>`). The model writes
**no code** here.

.. code-block:: bash

   cd my_project
   ducta-server new "paid amount per store; cancelled orders do not count"

Each attempt is checked without a model, and problems go back to it: the intent's shape,
that its inputs are in the catalog, that the name is free, and that the example rows use
the inputs' **real columns** (names and types only, read from the files here). A new
output dataset gets a catalog entry; its format comes from ``defaults.catalog``, otherwise
Parquet.

.. important::

   The model proposed the examples, and the code is written until those rows come out. A
   wrong example becomes wrong code that passes. Check every row before you compile.

.. code-block:: bash

   ducta-server apply 20261121-043147-f36e0f   # writes intents/<name>.intent.yaml and its catalog entry
   ducta-server compile store_totals --env dev  # the model writes the function; Ducta proves it
   ducta-server new "..." --write              # write the intent at once (not compiled)
   ducta-server new "..." --output-format json

You can also write the intent yourself (``ducta-server intent new``) and compile it.

Drafts and ``apply``
--------------------

- Drafts are kept in ``.ducta/ai/drafts/`` (ignored by Git). Drafts made with Ducta's
  ``ai new`` before 0.3.0 can still be applied and revised.
- ``apply`` refuses when a file the draft touches changed after the draft was made, and
  validates the draft again against the project as it is now. ``--force`` writes it anyway.
- A draft may not point a new catalog entry (``path``, ``table``) at data another dataset
  already names, write outside the project (no absolute path, ``..`` or URI), or give a new
  module the name of a standard-library module or an installed package.
- After applying, check and run it like any pipeline: ``ducta config validate``, a run in
  ``dev``, and your own commit.

Add nodes to a pipeline
-----------------------

``ducta-server extend`` adds what you describe to an existing pipeline: new nodes, new
functions (in a module the pipeline already runs, or a new one) and new datasets. The
model reads the pipeline file and its code whole, and answers with only what it adds.

.. code-block:: bash

   ducta-server extend silver.sales "after clean_orders, one row per customer (latest order wins)"
   ducta-server apply <draft>

**Existing nodes stay as they are.** Ducta checks, without a model, that:

- every existing node, pipeline key and function and import comes back unchanged
  (``depends_on`` may only grow);
- nothing added rebinds a name the module already has;
- at least one node is new.

Added code is held to the review's rules: no I/O of its own, no ``collect()``, no
credentials, no commands, network calls or file deletions (``import os as o`` and
``from os import system`` are followed). The same rules apply to code added by ``new`` and
``fix``; lines a file already had are not the draft's.

.. warning::

   That review catches the obvious. It is **not a sandbox**: applied code runs with the
   pipeline's own access. Read the diff before you apply. ``apply`` asks again, even with
   ``--force``.

Comments and layout of the pipeline file are kept, so the diff shows only what is new.
Problems the pipeline already had do not block an extension. A file holding a credential
is never sent to a remote model.

Fix a pipeline
--------------

``ducta-server fix`` drafts a fix for a pipeline's validation problems, a run's error, or
what you say is wrong.

.. code-block:: bash

   ducta-server fix silver.clean                                  # its validation problems
   ducta-server fix silver.clean --error-file failure.log         # a run's traceback
   ducta-server fix silver.clean --note "Tuition comes in cents"  # what you know
   ducta-server drafts                                            # every draft, newest first

- A fix may rewrite the pipeline file, the modules its nodes run (a stream transform's
  ``module`` too), its nodes' files in ``quality/pipelines/``, and the catalog entries of the
  datasets the pipeline **writes**. Nothing else.
- A fix is good when no error is left on its pipeline. Problems elsewhere do not block it.
- A warning the draft adds that is usually a mistake (a dataset no node writes, a required
  parameter no input fills) goes back to the model once. The draft is kept either way.
- A fix is checked without running anything. Run the pipeline in ``dev`` to confirm it.
- A fix or extension of a streaming, hybrid or ML pipeline is told that type's format.

When ``ducta check`` finds errors and a model is configured (and the project's ``server.ai`` block
allows it), it ends with the command to run: ``Draft a fix with AI: ducta-server fix <pipeline>``.

Ask for changes
---------------

``revise`` sends the model its own answer and what to change, and makes a new draft linked
to the first:

.. code-block:: bash

   ducta-server revise 20261010-172522 --note "group by school and year"

Propose a node's quality checks
-------------------------------

.. code-block:: bash

   ducta-server quality etl transform                    # the node's output, measured in dev
   ducta-server quality etl transform --note "order_id is the key" --env staging

1. Ducta reads the node's output in ``--env`` (up to 50,000 rows) and measures each column:
   type, share of nulls, distinct values and, for numbers, minimum and maximum. Only
   those figures are sent, never a row or a text value.
2. The model proposes the node's ``quality`` block with checks Ducta can prove (``schema``,
   ``row_count``, ``empty_dataset``, ``null_rate``, ``duplicates``, ``range``) and a gate.
3. **Ducta runs the block on the measured data.** A check that would fail today goes
   back to the model, so the draft passes on current data.

Ducta puts the block where the node's checks live (the pipeline file, or its
``quality/pipelines/`` file), keeping comments and layout. If the output has not been
written in that environment yet, the draft says it was not checked against data.

Document the project
--------------------

.. code-block:: bash

   ducta-server document

Proposes a one-line ``description`` for every dataset, pipeline and node without one, and
lists personal-data columns (names, emails, phones, addresses, ids) in ``metadata.pii``. It
only adds what is missing. Column names come from a dataset's ``schema``, or the header of
its local data in ``--env``.

Explain a failed run
--------------------

.. code-block:: bash

   ducta-server explain --error-file failure.log
   ducta start --pipeline etl --env dev 2>&1 | ducta-server explain --error-file -

Ducta diagnoses the error first: the kind of failure and the line of your code it came
from (or, for a Spark error without a line, the failing node's function). The model then
explains *what happened*, *why* and *what to do*. Nothing is changed.

In the web app, **Explain with AI** also knows what changed since the last good run. The
explanation is kept with the run (``.ducta/ai/explanations/``), so reading it again is free.

Review a node or a pipeline
---------------------------

.. code-block:: bash

   ducta-server review etl load                     # Ducta's checks, then the model's view
   ducta-server review etl load --no-ai             # Ducta's checks only: no model, nothing sent
   ducta-server review etl load --fail-on high      # exit 3 when something high is found (CI)
   ducta-server review silver.sales                 # the whole pipeline

A review has two passes:

1. **Ducta's checks, without a model.** For a node: a retried node whose output is
   appended (a retry duplicates rows), runs within 20% of the node's timeout,
   ``collect()``/``toPandas()`` or row-by-row loops, files read or written inside the
   function, a credential in the code, ``requires_dates`` the function cannot receive, an
   output others read with no checks, and the validator's problems. For a pipeline, also:
   no ``metadata.owner``, missing descriptions, nothing checking its data.
2. **The model's findings.** It reads the code (numbered), the effective settings in
   ``--env`` and recent run times. **Each finding must quote a line of the function, or a**
   **setting the node has**; one that does not is dropped, and the review says how many
   were. A pipeline review may add up to three **ideas for new nodes**, each a request
   for ``ducta-server extend``.

A review changes nothing. It is kept in ``.ducta/ai/reviews/`` (pipelines in
``.ducta/ai/reviews/pipelines/``). A pipeline too large for the model's window is refused
before anything is sent: review its nodes one by one. To act on a finding:
``ducta-server fix PIPELINE --note "<the finding>"``.

Ducta Architect: several pipelines at once
------------------------------------------

Architect designs first and builds after.

1. The model writes a **blueprint**: new datasets (keys, write mode, columns, contract,
   PII), pipelines and nodes, and each node's logic in words.
2. Ducta checks it without a model: free names, existing inputs, one writer per dataset,
   data flowing bronze → silver → gold, ``merge`` only on Delta with keys, declared sources.
3. Ducta writes every YAML file itself (with a quality block per output). The model
   writes only each pipeline's module, accepted only with exactly the functions the
   blueprint implies and no I/O of its own.

.. code-block:: bash

   ducta-server architect plan "revenue per store and day"   # a blueprint draft
   ducta-server revise <draft> --note "keep refunds out"      # ask for changes
   ducta-server architect build <draft>                       # one draft with every file
   ducta-server apply <built-draft>
   ducta-server architect verify silver.stores gold.stores --run --tests   # dev only

- When the request leaves something open, ``plan`` prints the model's questions. Answer
  them with ``--note``.
- Without a model, ``ducta-server architect check <file>`` judges a hand-written blueprint
  and ``ducta-server architect scaffold <file>`` turns it into a draft with stub functions.
- A blueprint draft is never applied. ``verify`` never runs in a protected environment.

.. _ai-ducta-sentinel-incidents-and-safe-re-runs:

Ducta Sentinel: incidents and safe re-runs
------------------------------------------

Sentinel watches a project's runs once the project turns it on:

.. code-block:: yaml

   server:
     sentinel:
       enabled: true
       environments: [dev]        # where it may re-run, never a protected one
       retry_infra: {max_attempts: 2, backoff_seconds: [60, 300]}
       wait_for_upstream: {max_wait_minutes: 60}   # how long a run lacking upstream data waits
       rerun_stale: false         # re-run nodes whose code changed since their last success
       catch_up: false            # run a pipeline late for its SLA, instead of escalating
       max_actions_per_day: 10
       propose: {explain: true, fix_draft: true, remote: false}

A failed run opens an incident (one per pipeline, environment and kind, until a
successful run resolves it). A fixed table, not the model, decides what to do:

.. list-table::
   :header-rows: 1

   * - Failure
     - What Sentinel does
   * - Transient infrastructure (not missing credentials, a missing driver or a full disk)
     - Re-runs after the backoff, only if every output it re-writes is overwritten or merged (never appended: rows would be written twice)
   * - Upstream data missing
     - Waits for that pipeline (at most ``wait_for_upstream.max_wait_minutes``) and re-runs when it succeeds
   * - Code, configuration or quality gate
     - Escalates to a person, with an explanation and a fix draft when a model is configured. Never applied
   * - Late (``metadata.sla``)
     - Runs it now with ``catch_up``; escalates otherwise
   * - Slow (over 1.5× the pipeline's p95, after five runs)
     - Opens an incident

- A re-run covers the failed nodes and everything downstream of them. It happens only if
  the policy allows it at that moment (enabled, environment listed and not protected,
  pipeline matching, not paused, budget left). Otherwise the incident is escalated with
  the reason.
- Unasked, only a **local** model proposes. A remote one would receive the failing code
  and error without anyone deciding to send them: that takes ``propose: {remote: true}``.
- An alert rule with ``when: [sentinel]`` hears about escalations and recoveries.

It runs inside the server (on each finished run, and a pass every ``SENTINEL_SCAN_MINUTES``
when ``DUCTA_WORKSPACE`` is set) or as a daemon:

.. code-block:: bash

   ducta-server sentinel watch --env dev           # a pass every 60 s; --once for cron
   ducta-server sentinel status
   ducta-server sentinel incidents                 # --output-format json
   ducta-server sentinel triage <run-id>           # what it would do, without acting
   ducta-server sentinel pause --reason "db maintenance"   # and: resume
   ducta-server sentinel resolve <incident> --note "fixed upstream"

- State and an audit log of every action are in ``.ducta/ai/sentinel/``. Incidents resolved
  or ignored more than 90 days ago move to ``incidents/archive/``, still readable by id.
- Each run is triaged once. The lock covers deciding, never a re-run or a model call.
  ``watch`` stops a re-run after ``--rerun-timeout`` seconds (4 hours).
- A person may resolve, ignore or re-run an incident (``sentinel.manage``; the re-run is
  that person's) and ask the model for a proposal: the AI job
  ``{"kind": "sentinel_propose", "incident_id": …}``, which needs ``ai.use``.

Agents for your assistant
~~~~~~~~~~~~~~~~~~~~~~~~~

Architect and Sentinel are also assistant agents, in ``skill/agents/`` of this repository
(``ducta-architect``, ``ducta-sentinel``): copy them to ``.claude/agents/``. They use the
commands that need no model (``architect check``/``scaffold``, ``sentinel triage``,
``incidents --output-format json``): the assistant reasons, Ducta enforces the rules.
``ducta-sentinel`` reads and never edits.

.. _ai-what-the-model-sees:

What the model sees
-------------------

**Sent:** what a reviewer sees in a pull request. Dataset names, formats, descriptions
and declared schemas; pipelines and nodes; the *names* of ingestion sources; function
signatures; one pipeline file and one node function as examples of house style.

**Never sent:** data rows, connection settings, catalog paths or ``.env``.

**Masked:** credentials in those files (a password or key, a connection string's
``password=``, a URL's password, a bearer token, a private key, a JWT) and in settings
(an ingest node's ``options``, ``spark_config``) are sent as ``***``. ``${VAR}`` placeholders go
as they are.

A fix also sends the files it may change, whole, and the run's error with credentials
replaced by ``***``:

- A file that holds a credential is not sent to a remote provider at all. Move the value
  to a variable, or use a local model. (A password with spaces is the one shape not
  recognised.)
- A pipeline whose files exceed 60,000 characters is refused.
- ``ducta-server revise`` checks those files again against the provider it sends them to.
- With Ollama, a request too large for ``context_tokens`` is refused before it is sent.

With a remote provider, ``ducta-server new``, ``fix`` and the web app say where the
configuration and code are going before they send them.

.. _ai-what-a-project-allows-the-ai-block:

What a project allows: the ``server.ai`` block
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The machine chooses the model (``~/.ducta/ai.toml``). The project decides whether it may
be sent to one, in ``ducta.yaml`` (or the ``[server.ai]`` table of ``ducta.toml``, the
``"server": {"ai": ...}`` key of ``ducta.json``):

.. code-block:: yaml

   server:
     ai:
       enabled: true    # false: no AI feature runs on this project
       remote: false    # only a local model (Ollama, LM Studio, a server on this machine)

- Both default to ``true``, and the block is the same in every environment.
- Every AI feature checks it before its first request and refuses with a message naming
  the key (HTTP ``403`` from the API).
- Only this block is read, so it holds even if the project does not validate. A block
  that cannot be read allows nothing.
- ``server.sentinel.propose.remote`` still decides whether Sentinel proposes *on its own* with a
  remote model.

Where new code goes
-------------------

New modules go where the project already keeps its node code: the folder most ``run:``
references use. That is ``pipelines/`` in projects made by ``ducta init project``, and ``src/`` in
others or when there is none yet.

See also
--------

- :doc:`AI: reference </reference/ai>`: the API, measuring a model with ``ducta-server eval``,
  tokens, retries and exit codes.
- :doc:`Intents </intents>`: what one dataset must be, proved without a model.
- :doc:`Command line </cli>`: every command and option.
