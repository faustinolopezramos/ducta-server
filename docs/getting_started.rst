Getting started
===============

This tutorial takes you from a spreadsheet to a result you can trust and share, in the
web app, without writing code. It takes about fifteen minutes.

You need ducta-server running (:doc:`install </installation>`, then ``ducta-server ui``)
and a CSV or Excel file. The example uses an ``orders.csv`` with one row per order: its
date, store, category, amount and status.

1. Choose a model
-----------------

Build and Ask need an AI model. You choose it once, for the whole server:

.. code-block:: bash

   ducta-server setup --provider ollama       # runs on your machine: nothing leaves it
   ducta-server setup --provider anthropic    # a remote one; then: ducta-server login
   ducta-server doctor                        # checks that it answers

Once you have a project you can also do this in **AI › Settings**. With accounts on, only
an administrator can change it.

A small local model is slower and makes more mistakes. ``qwen2.5-coder:7b`` is about the
smallest that works; see :ref:`Choosing a local model <choosing-a-local-model>`.

2. Create a project
-------------------

**Projects › New project**, start from **Empty project** and give it a name, for example
``shop``. A project holds everything about one subject: its data, its pipelines and their
results.

3. Add your data
----------------

Open **Data › Sources › Add source** and drop the file.

1. Look at the preview. Ducta detects the sheet, the separator and the decimal mark;
   change them if a column looks wrong.
2. If some rows cannot be read, they are listed with their line number. Fix the file, or
   import without them.
3. Name the source and import it.

The file is now the dataset ``sources.orders``. Your original is never changed.

To read a database instead, see :doc:`Bring in your data </connect>`.

4. Look at what it contains
---------------------------

Open **Data › Profile** and press **Profile all tables**. For each column you see its
missing values, its range and its most frequent values, and Ducta points out what looks
odd.

Note the exact words your data uses. In the example, ``status`` is ``paid``, ``cancelled`` or
``refunded``. You need them in the next step.

5. Say the result you want
--------------------------

Open **Build** and write it in your own words:

   Total amount and number of orders per category, only orders whose status is paid

Press **Start**. The agents read your data and draft the result. Then they stop and ask:

**"Is this the result you want?"** Before you approve:

- **Check every row of the examples.** The model invented them, and the pipeline is built
  to reproduce them. A wrong example gives a wrong result.
- **Check that they use your data's words.** A model may write ``Completed`` where your data
  says ``paid``.
- **Press** *Try with real data***.** It shows the result on your own rows and how it is
  computed, without saving anything.

If something is wrong, press **Ask for changes** and say what. Be specific: "count only
rows where status is paid" works better than "fix the filter".

6. Approve the steps
--------------------

Next you see how the result will be built, one sentence per step, with sample rows. The
question is **"Do these steps build it the way you want?"**

Read **Decided without you** first. It lists what your request did not settle, for
example "Repeated rows all count". If one of those is not what you want, ask for changes.

Press **Approve** and Ducta runs the pipeline.

7. Certify the result
---------------------

Ducta checks what was written: that it has rows, that its columns exist, that no amount is
below its limit. Then comes the last question, **"Do you certify these results?"**

Certifying means that a person who knows the business vouches for these figures. Compare
them with something you already know before you approve.

With accounts on, the person who builds is usually not the one who certifies: a
``developer`` approves steps 5 and 6, an ``operator`` or an ``admin`` certifies.

8. Use it
---------

**Ask questions.** In **Data › Metrics › New definition**, define a metric, for example
*Net sales*: the sum of ``amount`` in ``sources.orders``, only rows where ``status`` is ``paid``,
with ``order_date`` as its date. Approve it in **Waiting for review**. Then open **AI › Ask**
and write "What were my net sales by store?".

**Build a dashboard.** In **Analysis › Publish a data product**, choose the certified
dataset and the approved metrics and dimensions it offers. Those metrics must be defined
on that dataset, not on the original file. Then create a dashboard and add tiles.

**Keep it up to date.** In **Runs › Schedules**, press **New schedule** and choose when
the pipeline runs. An uploaded file is a copy that does not change, so schedules make sense
for data :ref:`read live <connect-read-a-table-live>` from a database or a folder. Dashboards
read certified runs only: a newer run does not reach them until someone certifies it.

See also
--------

- :doc:`A tour of the web app </web_app>`: what each section is for.
- :doc:`Troubleshooting </troubleshooting>`: what usually stops people, and the fix.
