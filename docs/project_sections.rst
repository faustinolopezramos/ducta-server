The ``server:`` block of ``ducta.yaml``
=======================================

One block of ``ducta.yaml`` belongs to ducta-server: ``server:``, with ``alerts``,
``sentinel``, ``ai`` and ``protected_environments``. Ducta keeps it in the project file and
never reads it. ducta-server validates it (``ducta_server.project_sections``): when the web
app validates a project, its problems are listed with Ducta's own, and the editor's schema
describes it (``GET /api/projects/{id}/schema``). A key it does not know is an error.

Before Ducta 0.4.0 these were root keys (``alerts:``, ``sentinel:``, ``ai:``) and
``governance.protected_environments``. Written there, the project does not load, and the
error names the key's new place: move each block under ``server:`` as it is.

``server.alerts``
-----------------

A list of rules. Each says ``when`` to alert, for which ``pipelines`` (name globs, default
``["*"]``), and through which ``channels``. Secrets are named by environment variable,
never written in the file:

.. code-block:: yaml

   server:
     alerts:
       - when: [failure, quality_gate]
         pipelines: ["gold.*"]
         channels:
           - {type: slack, webhook_env: SLACK_WEBHOOK_URL}
           - {type: email, to: [data-team@example.com]}

- ``failure``: a run failed. ``quality_gate``: a gate blocked it.
- ``slow``: a successful run took more than 1.5× the pipeline's p95 (after five runs).
- ``sla_miss``: the pipeline is late for its ``metadata.sla``, checked every
  ``SLA_CHECK_MINUTES`` or by ``POST .../alerts/check``.
- ``sentinel``: Sentinel escalated an incident to a person, or saw it recover.
- ``stream_failed`` / ``stream_stalled``: a stream node's query failed (after its automatic
  restarts) or stalled; sent once until the node recovers.
- ``stream_quarantine``: a stream node set rows aside; the first batch at once, then one
  summary at most every ``streaming_quarantine_alert_interval_seconds``.

Channels:

- ``slack`` and ``teams`` (``webhook_env``).
- ``webhook`` (``url_env``). A variable that is one of the server's own secrets is refused.
- ``email`` (``to``). Uses the server's ``DUCTA_SMTP_HOST``, ``DUCTA_SMTP_PORT``,
  ``DUCTA_SMTP_FROM``, ``DUCTA_SMTP_USER`` and ``DUCTA_SMTP_PASSWORD``.

With ``DUCTA_PUBLIC_URL`` set, each alert links to the run's page.

The web server sends alerts for the runs it executes. ``ducta start`` on the command
line sends none. ``POST .../alerts/test`` sends a test message through one rule.

``server.sentinel``
-------------------

Sentinel handles incidents for failed, late and slow runs, and decides which safe
re-runs it may make on its own. It is off by default.

- ``environments``: where it may act. Listing a protected environment is an error.
- ``pipelines``: the pipelines it covers.
- ``retry_infra``: retries after an infrastructure failure.
- ``wait_for_upstream``: waiting for upstream data before acting.
- ``rerun_stale`` and ``catch_up``: re-running stale or missed runs.
- ``max_actions_per_day``: how many actions it may take in a day.
- ``propose``: explanations and fix drafts it proposes for a person to apply.

``server.ai``
-------------

- ``enabled``: whether the AI features may run on this project. Default ``true``.
- ``remote``: whether a remote model may receive the project. Default ``true``; ``false``
  allows only a local model.

A block that cannot be read allows nothing.

``server.protected_environments``
---------------------------------

Environments where running takes the ``pipeline.execute.protected`` permission, whose rows
and data files take ``data.read.protected``, and where Sentinel never acts. Default
``[prod, production]``. It adds to the server's ``DUCTA_PROTECTED_ENVIRONMENTS`` (default
``prod,production``), which a project cannot lower. A name is compared as the
configuration reads it: ``PROD`` and ``Production`` are ``prod``.

.. code-block:: yaml

   server:
     protected_environments: [prod, staging]

See also
--------

- :ref:`AI: drafting, fixing and reviewing <ai-ducta-sentinel-incidents-and-safe-re-runs>`:
  Sentinel's policy in full, and the :ref:`server.ai block <ai-what-a-project-allows-the-ai-block>`.
- :ref:`Running ducta-server <server-settings>`: ``DUCTA_PUBLIC_URL`` and the other server settings.
