DUCTA — Product vision
======================

- Adopted: 2026-11-29

In one sentence
---------------

DUCTA lets a person who knows their business and their data turn the sources they
have into **trusted, certified data projects**, without writing Python, SQL or Spark,
and then **analyse those certified results** in the same place.

Two horizons, in this order
---------------------------

.. list-table::
   :header-rows: 1

   * -
     - Horizon 1 — Build (now)
     - Horizon 2 — Analyse (later)
   * - What the person does
     - Builds a data project from their sources: integrate, transform, validate
     - Asks questions, builds charts, dashboards and reports
   * - What DUCTA produces
     - Pipelines run by the Ducta engine, and **certified data products**
     - Analyses whose every number traces back to a certified run
   * - Reads from
     - Connected sources
     - **Only certified data products** of Horizon 1
   * - Role of the AI
     - Explores sources, proposes the pipeline, configures its stages, explains runs
     - Plans analyses over the approved semantic model

Horizon 2 is not a separate BI tool bolted on. It is what a project becomes once its
outputs are certified: the pipelines are the foundation, the analysis sits on top.
That is the difference from a conventional BI product: DUCTA never analyses data it
has not prepared, checked and certified itself.

Horizon 1 — the experience
--------------------------

1. The person creates a project.
2. They connect or share their data sources.
3. DUCTA explores and understands them (profiles, keys, relationships, a dictionary).
4. The person picks what information they need and what result they want.
5. DUCTA proposes the structure of the pipeline.
6. The AI helps design, configure and improve its stages.
7. The person reviews and approves the design, in business terms.
8. DUCTA runs the pipeline on the Ducta engine (local Spark or Databricks).
9. The person monitors, validates and certifies the results.

The person thinks about their project and their data; DUCTA handles the technical
complexity.

Horizon 2 — the experience
--------------------------

10. A certified output is published as a **data product**, with its definitions
    (metrics, dimensions) approved in the semantic model.
11. The person asks questions in plain language and gets answers computed by code
    over those data products, with the run and certificate each answer came from.
12. Answers become charts, dashboards and reports that refresh when the pipeline
    certifies a new run.
13. DUCTA surfaces trends and anomalies, each backed by evidence.

**Gate to start Horizon 2:** a person without programming knowledge can complete
steps 1–9 end to end on a real project, through the UI, with no hand-written code.

What DUCTA is not
-----------------

- A chatbot connected straight to a database.
- A plain SQL generator.
- A BI dashboard over raw, unprepared data. (BI is Horizon 2, and only over certified
  data products.)
- A framework that makes its users program pipelines.
- An unnecessary replacement for Spark or Databricks.
- A tool tied to one AI provider.

Principles
----------

1. **The engine is the strategic asset.** Ducta runs, checks and certifies every
   pipeline. The AI makes it easy to use; it never replaces or duplicates it.
2. **The AI configures, it does not program.** On the main path a model returns a
   structured plan (stages, analyses) that code validates and compiles. Code written
   by a model is never run. Python stages remain for engineers, as an explicit
   "custom stage".
3. **A person approves.** Nothing a model proposes reaches a project, a run or an
   answer without validation by code and, where it changes the project, approval by
   a person.
4. **Certified or it does not count.** Every output carries a run certificate;
   Horizon 2 reads only certified data products.
5. **Any AI provider.** OpenAI, Anthropic, Gemini, open-source and private models,
   local or remote.
6. **Simple for a small business, sound for a large company.** Cloud and private
   deployments; per-project access before teams share a server.

Agents
------

Each task of the journey has a specialist agent (Explorer, Interpreter, Architect,
Stage configurator, Reviewer, Sentinel, Validator; analysts in Horizon 2). A parent
agent, the **Director**, plans the work, delegates to specialists, checks each
result and escalates to the person at approval gates. Specialists never talk to each
other: they hand over validated artifacts stored in the project, and every task is
recorded in an auditable ledger.

Layers
------

.. list-table::
   :header-rows: 1

   * - Layer
     - Horizon
     - Ducta — the engine
     - ducta_server — the platform
   * - CONNECT
     - 1
     - Connection format and validation, network guard, landing files and tables as datasets, live reads at run time
     - Connection registry, secrets, grants, project bindings, uploads, browsing and previewing sources
   * - UNDERSTAND
     - 1
     - Profiles (``profile_dataset``)
     - Column roles, keys, relationships, dictionary, semantic model and its approval
   * - DESIGN
     - 1
     - Intents without a model, declarative stages, validation, proof against examples
     - Agents (the Director and specialists) that draft intents and configure stages
   * - RUN
     - 1
     - Execution on pandas, Spark or Databricks; which engine fits
     - Starting, scheduling and watching runs; Sentinel
   * - VALIDATE & CERTIFY
     - 1
     - Quality gates, run certificates and their signatures
     - Checks and questions on results; human certification workflow
   * - TRUST
     - 1 → 2
     - SQL safety rules, locked read-only queries, certificate verification
     - Accounts, per-project roles, audit, what a model may see
   * - ANALYSE
     - 2
     - Read-only queries over certified data products
     - Analysts, charts, dashboards, reports, insights

What happens to what exists
---------------------------

.. list-table::
   :header-rows: 1

   * - Existing piece
     - In this vision
   * - Ducta engine, quality gates, certificates, Sentinel
     - Kept; the core of Horizon 1
   * - CONNECT, UNDERSTAND, the semantic model
     - Kept; steps 2–4, and the vocabulary Horizon 2 will reuse
   * - Intents
     - Kept; the form of step 4 ("what result I want")
   * - Architect
     - Kept; step 5. Moves from writing Python modules to proposing declarative stages
   * - Drafting / fixing pipelines as Python
     - Kept for custom stages and engineers; no longer the main path
   * - Architect, Sentinel, analyst
     - Become specialists coordinated and audited by the Director
   * - AI ANALYST and the safe-query contract
     - Kept. In Horizon 1 it validates a pipeline's outputs (step 9); in Horizon 2 it becomes the analyst over data products
   * - INSIGHTS (charts, dashboards, reports)
     - Deferred to Horizon 2
