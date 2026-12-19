Analysis: dashboards on certified data
======================================

**Analysis** shows only results that a person has certified, and every figure says which
run it came from. A newer run that is not certified, or that failed, is announced and
never used.

Your first dashboard
--------------------

1. **Have a certified result.** Finish a goal in **Build** and approve its last question,
   "Do you certify these results?". For now that is the only place in the web app to
   certify; for a pipeline run from elsewhere, use ``POST /certifications`` (below).
2. **Define what can be measured.** In **Data**, profile the certified dataset, then define
   its metrics and dimensions and have them approved
   (:ref:`how <understand-metrics-what-your-numbers-mean>`). They must be defined on that
   dataset: a metric on the original file does not count here.
3. **Publish it.** **Publish a data product**: choose the dataset, give it a name and list
   its approved metrics and dimensions, separated by commas. **Expected freshness** is how
   old it may get, in hours.
4. **Create a dashboard** and **Add a tile**: a title, a data product, a metric and,
   if you want, a dimension to split it by.
5. Press **Refresh from certified runs** to compute it.

Select a data product to see its **Insights**: trends and unusual months, each with its
evidence. **Report (Markdown)** downloads a dashboard as text, with the run behind each
table.

When a goal in Build is certified again, the dashboards that read its result refresh on
their own.

See also
--------

- :doc:`Analysis: reference </reference/analysis>`: how it works, limits and API.
- :ref:`Understand your data <understand-metrics-what-your-numbers-mean>`: define metrics.
