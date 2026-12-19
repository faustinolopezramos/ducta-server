Understand your data
====================

Three tabs of **Data** show what your data contains and let your team agree on what its
numbers mean. Nothing here changes the data.

Profile: what each table contains
---------------------------------

**Data › Profile › Profile all tables** measures every table. Pick one to see its rows, its
duplicates and, for each column, the missing values, the range and the most frequent
values.

**Findings** are worth a look, not errors: a column with a single value, one that is
almost empty, values far from the rest, or numbers and dates stored as text.

**Add a description** to a column says what it means. The values of columns marked as
personal data are never shown.

Relationships: how tables connect
---------------------------------

**Data › Relationships › Find relationships** compares the keys of your tables and suggests
how they join, with its evidence: "100.0% of the 40 distinct values of cliente_id exist in
sources.clientes.id". **Confirm** the right ones and **Reject** the rest. Ask joins tables
only through confirmed relationships. Profile the tables first: it finds more.

.. _understand-metrics-what-your-numbers-mean:

Metrics: what your numbers mean
-------------------------------

A metric gives a number one meaning for everyone. In **Data › Metrics › New definition**:

1. Name it as your business does, for example *Net sales*.
2. Choose the table, the column and the calculation: a sum, a count, an average.
3. Add the rows that count, for example only where ``status`` is ``paid``.
4. Choose the **Date column**. Without it, the metric cannot answer "this month".
5. Add the other names people use in **Also called**.

You can also define dimensions (what you split by, such as category or store), KPIs with a
target, business rules and synonyms.

**Nothing is official until it is approved.** A new definition is a draft in **Waiting for**
**review**. Someone else with the ``operator`` or ``admin`` role approves it; nobody approves
their own, except an admin. Until then the last approved version counts.

If a word means two metrics, Ducta does not pick one: it asks.

Help from the AI, and taking it with you
----------------------------------------

In the **⋯** menu of these tabs, **Suggest with AI** proposes descriptions, relationships
and metrics. They wait for review like a person's. The model gets column names, types and
statistics, and the values of short non-personal categories; never rows or personal data.

The same menu downloads the **data dictionary** as CSV. **Write approved definitions to the**
**project** puts what is approved in the project's catalog, where pipelines read it, after
showing you the changes.

See also
--------

- :doc:`Profiles and the semantic model: reference </reference/understand>`: how it works,
  limits, settings and API.
- :doc:`Ask questions about your data </analyst>`: use the approved metrics.
