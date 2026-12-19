A tour of the web app
=====================

What each part of the web app is for. New here? Start with
:doc:`Getting started </getting_started>`.

The menu on the left has one entry per section. Every section except **Projects** belongs
to the open project, whose name is at the top; click it to switch projects.

The sections
------------

.. list-table::
   :header-rows: 1

   * - Section
     - Tabs
     - What you do there
   * - **Projects**
     -
     - See what is running and what failed, open a project, create one
   * - **Build**
     -
     - Say the result you want and approve each step until it is certified
   * - **Pipelines**
     - Map, List, Health
     - See how data flows; open, edit and run a pipeline
   * - **Data**
     - Catalog, Sources, Profile, Relationships, Metrics, Connections
     - Bring data in, see what it contains and define what your numbers mean
   * - **Analysis**
     -
     - Publish certified results and build dashboards on them
   * - **Runs**
     - History, Schedules, Reliability, Certificates
     - See what ran and why it failed; schedule runs; let Sentinel watch them
   * - **Quality**
     - Overview, Intents
     - See how each dataset scores on its checks, and what each one promises to be
   * - **Models**
     - Experiments, Model registry
     - Compare trained models. Shown only in projects with an ML pipeline
   * - **AI**
     - Improve, Drafts, Ask, Settings
     - Document and review with AI, ask questions, choose the model
   * - **Code**, **Git**
     -
     - Read and edit files, commit. Shown only in Engineering mode
   * - **Settings**
     - Environments, Alerts, About
     - Compare environments, choose who is told about failures

Things that are always there
----------------------------

- **Engineering** (bottom of the menu): turn it on to see code, Git and YAML; leave it off
  for the guided view. If you cannot edit pipelines, the switch is not available to you.
- **Environment** (top right): where runs read and write, such as ``dev`` or ``prod``.
  Running in a protected one (``prod`` by default) takes the ``operator`` or ``admin`` role.
  Build, Profile and Ask always use ``dev``.
- **Search** (⌘K or Ctrl+K): go to any pipeline, dataset, file or run. Press ``?`` for the
  other shortcuts.

Build, step by step
-------------------

The bar at the top shows seven steps: Sources, Understand, Result wanted, Proposed design,
Review, Run, Certify. The agents move through them and stop three times for you:

.. list-table::
   :header-rows: 1

   * - Question
     - What you approve
     - Who can
   * - Is this the result you want?
     - The columns, the rules and the examples
     - ``developer``, ``admin``
   * - Do these steps build it the way you want?
     - The pipeline's steps. They run when you approve
     - ``developer``, ``admin``
   * - Do you certify these results?
     - The written figures, in your name
     - ``operator``, ``admin``

**Ask for changes** sends your note back and the agents try again. **What happened**, at the
bottom, lists everything they did and every decision, with its author.

**Other ways to start**, on the same page: train an ML model, let the AI design pipelines
from data you pick, or write an :doc:`intent </intents>`.

Work on a pipeline
------------------

Open one from **Pipelines**. Click a node to see what it reads, what it writes, its checks
and its data.

- **Run** runs the whole pipeline in the environment shown. The arrow beside it runs only
  part of it.
- **Sample**, on a node, runs it on the first 100 rows and leaves the real data untouched.
- **AI › Review pipeline** lists what to fix. **AI › Add nodes with AI** drafts new steps,
  which you review before they are saved.

Saving writes the project's files. It never commits them: you do that in **Git**.

.. _web_app-when-a-run-fails:

When a run fails
----------------

Open it in **Runs › History**. The page says what failed, where, and what changed since
the last run that worked.

- **Explain with AI** puts the error in plain words. **Fix with AI** drafts a correction
  for you to review.
- **Retry from** the failed node skips the steps that already worked. **Retry the whole**
  **run** repeats them all.
- A quality check that blocked the run protects what reads that data. Look at the failing
  rows before you relax the check.

To hear about failures without looking, add a rule in **Settings › Alerts**. To have
passing problems such as a lost connection retried for you, turn on Sentinel in
**Runs › Reliability**.

See also
--------

- :doc:`Bring in your data </connect>`, :doc:`Understand your data </understand>`,
  :doc:`Ask </analyst>` and :doc:`Analysis </analysis>`: the Data, AI › Ask and Analysis sections.
- :doc:`Intents </intents>` and :doc:`AI </ai>`: Build's intents, AI drafts and Sentinel.
- :doc:`Troubleshooting </troubleshooting>`: what usually stops people.
