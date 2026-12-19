Ask questions about your data
=============================

In **AI › Ask** you write a question in your own words, in any language, and get the
figures, a chart when it helps, and how they were computed.

Before the first question
-------------------------

Ask answers only from metrics your team approved, so every number can be traced. With none,
the page asks you to define one first: see :ref:`Metrics <understand-metrics-what-your-numbers-mean>`.
It also needs an AI model, chosen in **AI › Settings**.

**What I can answer**, on the right, lists the approved metrics and dimensions.

Asking
------

These work well, with the metric and the dimensions defined:

- What were my net sales this month?
- Net sales by store, compared with last month
- My five best-selling products this year

Name the metric, what to split it by and the period. Ask one thing at a time: a question
cannot yet mix metrics from different tables.

Reading the answer
------------------

- The first sentence is written by the AI model **from** the result. The table below it is
  computed, not written.
- The labels under it say what was used: period, metric, grouping and filters. Check them
  when a number surprises you.
- **How this was calculated** shows the formula, the data it read and the query that ran,
  with **Copy SQL**.

.. list-table::
   :header-rows: 1

   * - It says
     - Meaning
   * - **Which one?**
     - Your word means more than one metric. Choose, and it answers with that one
   * - **Not defined yet**
     - No approved metric covers it. The link takes you to **Data › Metrics**
   * - A warning about the period
     - The period is not over, or has no data. Ducta never shows "no data" as 0
   * - **Not allowed**
     - Your role cannot read that environment or that personal data

Only you see your conversations. Every question is recorded in the project's audit, which
administrators can read, and deleting a conversation does not remove it from there.

Ask uses the ``dev`` environment, as the profiles do.

See also
--------

- :doc:`Ask: how answers are computed </reference/analyst>`: how it works, limits and API.
- :doc:`Analysis </analysis>`: dashboards on certified data.
