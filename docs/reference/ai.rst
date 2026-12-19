AI: reference
=============

The details behind :doc:`AI: drafting, fixing and reviewing </ai>`: for whoever runs the
server, calls its API, or wants to know exactly how it works.

API
---

The web app uses the same builder through the server (:doc:`REST API </server_api>`).

.. list-table::
   :header-rows: 1

   * - Route
     - Does
   * - ``GET /api/ai/settings``
     - Provider, model, endpoint, whether it is local, and where the key comes from (masked). Needs ``ai.use``
   * - ``PUT /api/ai/settings``
     - Choose the server's provider and model (``ai.configure``). Fields left out keep their value; ``null`` resets one. ``api_key_env`` may only be the provider's own variable or a ``DUCTA_AI_*`` one; another endpoint for ``openai``/``anthropic`` needs its own key
   * - ``PUT`` / ``DELETE /api/ai/key``
     - Keep or remove an API key in the server's keychain (``ai.configure``). The key is never returned
   * - ``GET /api/ai/models``
     - What the configured provider serves. Also a connection test
   * - ``POST /api/ai/models/test``
     - The same for unsaved settings (the body of ``PUT /api/ai/settings``; ``ai.configure``, since it reaches the endpoint given). Saves nothing
   * - ``POST /api/projects/{id}/ai/jobs``
     - Start a job (see below). Answers ``202`` at once
   * - ``GET /api/projects/{id}/ai/jobs/{job}``
     - Its attempts so far, and ``draft_id`` once done. Seen by who started it and by admins. Jobs are kept in ``.ducta/ai/jobs/``, so any server worker answers
   * - ``DELETE /api/projects/{id}/ai/jobs/{job}``
     - Stop it: it reads ``cancelled`` at once, makes no further model request and saves no draft
   * - ``POST /api/projects/{id}/ai/reviews/{pipeline}/checks``
     - Ducta's own checks of a whole pipeline, at once, without a model
   * - ``GET /api/projects/{id}/ai/reviews/{pipeline}``
     - The pipeline's last review, or ``404``
   * - ``POST /api/projects/{id}/ai/reviews/{pipeline}/{node}/checks``
     - Ducta's own checks of a node, at once, without a model
   * - ``GET /api/projects/{id}/ai/reviews/{pipeline}/{node}``
     - The node's last review, or ``404``
   * - ``GET /api/projects/{id}/ai/explanations/{execution_id}``
     - The kept explanation of a run, or ``404`` (``ai.use`` and ``execution.read``)
   * - ``GET /api/projects/{id}/ai/drafts[/{draft}]``
     - The drafts; one with its files, diff, problems and attempts
   * - ``POST /api/projects/{id}/ai/drafts/{draft}/apply``
     - Write it (``pipeline.write``). ``409`` if a file changed since; ``400`` if it does not validate now, unless ``{"force": true}``
   * - ``DELETE /api/projects/{id}/ai/drafts/{draft}``
     - Discard it

Job kinds
~~~~~~~~~

The body of ``POST /api/projects/{id}/ai/jobs``:

.. list-table::
   :header-rows: 1

   * - Body
     - Does
   * - ``{"request": "..."}``
     - Draft an intent from a description
   * - ``{"kind": "fix", "pipeline": "...", "note": "...", "execution_id": "..."}``
     - Fix a pipeline, from a note or a failed run
   * - ``{"kind": "revise", "draft_id": "...", "note": "..."}``
     - Ask for changes to a draft
   * - ``{"kind": "quality", "pipeline": "...", "node": "...", "env": "dev"}``
     - Propose a node's checks
   * - ``{"kind": "extend", "pipeline": "...", "request": "..."}``
     - Add nodes to a pipeline
   * - ``{"kind": "docs"}``
     - Propose descriptions
   * - ``{"kind": "explain", "execution_id": "..."}``
     - Explain a failed run. The job holds ``explanation``, and no draft
   * - ``{"kind": "review", "pipeline": "...", "node": "...", "env": "dev"}``
     - Review a node. The job holds ``review``
   * - ``{"kind": "review_pipeline", "pipeline": "...", "env": "dev"}``
     - Review a pipeline. The job holds ``review``, with ``ideas``

On a server without a keychain (typically a Linux container), set the provider's variable
(``ANTHROPIC_API_KEY``, ``OPENAI_API_KEY``) in the server's environment.

Measure a model: ``ducta-server eval``
--------------------------------------

.. code-block:: bash

   ducta-server eval                                  # every case, once
   ducta-server eval --repeat 3                       # every case three times
   ducta-server eval --case fix-wrong-dataset --case new-spanish
   ducta-server eval --list                           # the kept reports
   ducta-server eval --compare 20261024T101500Z-qwen2.5-coder-14b   # with its previous one
   ducta-server eval --out qwen14b.json --output-format json  # also a copy, as JSON

**What it runs.** Fixed cases, each on a fresh copy of the ``medallion_basic`` (or
``streaming_basic``) template in a temporary folder, with the configured model:

- three intents drafted from a request (one asked in Spanish);
- fixes of a broken pipeline (among them a stream setting in the wrong block and a
  misspelt check in a quality file);
- new nodes for an existing pipeline (``extend``, batch and stream);
- a draft revised with a note, and an Architect blueprint;
- intents compiled to code (batch, streaming and ML features);
- a pipeline review and an explanation of a failed run.

**How a case passes.** On Ducta's checks alone: the draft validates and reads what the
case asks for (an extension adds a node and changes no other), and a review or
explanation comes back readable and complete.

- A run the model never answered (unreachable, timed out, rate-limited) is marked *no*
  *answer* and left out of the pass rate.
- When Architect asks questions, the case answers once ("use your best judgement"), as a
  person would. Asking again fails it.
- With ``--repeat N`` (1–10) each case runs N times, each on its own copy. It passes only
  when every run does (``2/3`` otherwise); one that passes some runs and fails others is
  *flaky*.

**The report** gives the pass rate, attempts per draft, time, tokens and each result's
``prompt_version``, so two models, or two versions of Ducta's prompts, can be compared.
Reports are kept in ``~/.ducta/ai/evals/`` (``$DUCTA_HOME``; the last 50), named by time and
model. After a run, the command compares it with the same model's previous report: cases
gained or lost, and the change in pass rate, attempts, tokens and time. ``--list`` and
``--compare A [B]`` (ids from ``--list``, or files from ``--out``) read reports without calling
a model.

Nothing of yours is read or changed. With a remote model the template projects are sent
to it, so the command asks first (``--yes`` skips the question).

From the server
~~~~~~~~~~~~~~~

Admins (``ai.configure``) can measure the server's model:

- ``POST /api/ai/evals`` with ``{"cases": [...], "repeat": 3, "confirm_remote": true}``
  starts a job. ``confirm_remote`` is required with a remote model; without it the answer is
  ``409`` and says what would be sent.
- ``GET /api/ai/evals/jobs/{id}`` shows each case as it ends; ``DELETE`` stops it.
- ``GET /api/ai/evals``, ``/api/ai/evals/{id}`` and ``/api/ai/evals/compare?a=…&b=…`` read the
  same reports as the CLI.
- The evaluation reads no project, so a project's ``ai:`` block does not apply.

In the web app this is **AI › Settings › Measure this model** (admins only): tick the
cases, choose 1, 3 or 5 runs per case, and run. With a remote model a dialog says what is
sent where and asks first. Each case shows up as it ends, with its first reason for
failing; **Stop** ends it and keeps nothing. **Download JSON** saves the report. Every
kept report, the CLI's included (marked CLI or server), is listed below; **Open** shows
it.

Tokens and retries
------------------

- ``ducta-server new``, ``fix``, ``review``, ``explain`` and ``eval`` end with the tokens used:
  ``Model usage: 12,345 tokens in (8,000 cached) · 2,345 out``.
- Drafts, reviews and explanations keep them (``usage``) with the ``prompt_version`` that made
  them. The API returns both, and the web app shows them.
- A hosted OpenAI-compatible endpoint that answers ``429`` or
  ``500``/``502``/``503``/``504``/``529`` is asked again up to twice, after its ``Retry-After`` (up
  to 60 s) or after 2 s and then 4 s. Claude's SDK retries on its own.
- A review or explanation whose answer cannot be read, or was cut off by the output
  limit, is asked once more.

Exit codes
----------

.. list-table::
   :header-rows: 1

   * - Code
     - Meaning
   * - ``0``
     - It worked
   * - ``2``
     - The configuration or the request is wrong (no provider, no key, no project)
   * - ``3``
     - A draft does not validate
   * - ``5``
     - The model could not be reached or understood

See also
--------

- :doc:`AI: drafting, fixing and reviewing </ai>`: the guide.
- :doc:`Command line </cli>`: every command and option.
