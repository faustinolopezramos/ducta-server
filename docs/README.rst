ducta-server documentation
==========================

The documentation is a Sphinx site, built from this folder with the same theme as
Ducta's. It will be published at https://ducta-server.readthedocs.io. To build and read
it on your machine:

.. code-block:: bash

   pip install -r docs/requirements.txt
   sphinx-build -W docs docs/_build/html      # then open docs/_build/html/index.html

Every page is reStructuredText. ``index.rst`` is the home page and holds the menu. On
GitHub, start from these pages:

.. list-table::
   :header-rows: 1

   * - Section
     - Pages
   * - Getting started
     - `Installation <installation.rst>`__ · `Getting started <getting_started.rst>`__ · `A tour of the web app <web_app.rst>`__
   * - User guide
     - `Bring in your data <connect.rst>`__ · `Understand your data <understand.rst>`__ · `Ask <analyst.rst>`__ · `Analysis <analysis.rst>`__ · `AI <ai.rst>`__ · `Intents <intents.rst>`__
   * - Administration
     - `Running ducta-server <server.rst>`__ · `Deployment <deployment_guide.rst>`__ · `Security <../SECURITY.md>`__ · `Alerts, Sentinel and AI in ducta.yaml <project_sections.rst>`__ · `Command line <cli.rst>`__ · `Troubleshooting <troubleshooting.rst>`__
   * - Reference
     - `REST API <server_api.rst>`__ · `Data sources <reference/connections.rst>`__ · `Profiles and the semantic model <reference/understand.rst>`__ · `Ask <reference/analyst.rst>`__ · `Analysis <reference/analysis.rst>`__ · `AI <reference/ai.rst>`__ · `FastAPI integration <tutorials/fastapi_integration.rst>`__

The site is for the people who use ducta-server. ``vision.rst`` is the product's direction,
for the people who build it, and is not part of the site; how to change
the code is ``../CONTRIBUTING.md``. Pipelines, configuration, quality checks and certificates belong to the
engine, Ducta: https://ducta.readthedocs.io/en/stable/.
