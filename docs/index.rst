.. raw:: html

   <div style="display: flex; align-items: center; justify-content: center; gap: 18px; margin-bottom: 0.5em;">
     <img src="_static/ducta-logo.svg" alt="ducta-server" class="only-light" style="width: 55px; height: 55px;">
     <img src="_static/ducta-logo-dark.svg" alt="ducta-server" class="only-dark" style="width: 55px; height: 55px;">
     <span style="font-size: 2.6em; font-weight: 600; color: var(--color-foreground-primary); letter-spacing: -0.02em;">ducta-server</span>
   </div>
   <p style="text-align: center; margin-top: 0; margin-bottom: 1.5em;"><em>From your own sources to results you can trust &mdash; in the browser, with AI that proposes and you approve.</em></p>

ducta-server
============

ducta-server is the web application for `Ducta <https://ducta.readthedocs.io/en/stable/>`__
projects. You bring in a spreadsheet or a database, see what it contains, say the result
you want, approve the steps an AI proposes and certify the result. Then you ask questions
about it in plain language and build dashboards on it. Every figure says which run it
came from.

.. note::

   This is the documentation for ducta-server |release| (alpha). It is not on PyPI yet,
   and its screens and API may change between minor versions until ``1.0.0``.

Start here
----------

.. grid:: 1 2 2 2
   :gutter: 3

   .. grid-item-card:: 📦 Install
      :link: installation
      :link-type: doc

      Install it, start it and open the web app on your machine.

   .. grid-item-card:: 🚀 Getting started
      :link: getting_started
      :link-type: doc

      From a spreadsheet to a certified result in about fifteen minutes, without code.

   .. grid-item-card:: 🧭 A tour of the web app
      :link: web_app
      :link-type: doc

      What each section is for, and where to find things.

   .. grid-item-card:: 🛠️ Troubleshooting
      :link: troubleshooting
      :link-type: doc

      The usual problems, their causes and their fixes.

Why ducta-server
----------------

.. grid:: 1 1 2 2
   :gutter: 3

   .. grid-item-card:: 🙋 You approve, the AI proposes
      :shadow: md

      Say the result you want in your own words. Agents propose the steps. Nothing is written,
      run or committed until you approve it.

   .. grid-item-card:: 🛡️ Checked and certified
      :shadow: md

      Every step has quality checks, and every run leaves a sealed certificate of what it read,
      wrote and checked. You certify the result before anyone builds on it.

   .. grid-item-card:: 💬 Answers with their evidence
      :shadow: md

      Ask in plain language. Code computes the answer from approved metric definitions and
      shows the formula, the data read and the query. Dashboards use only certified results.

   .. grid-item-card:: 🔒 Your data stays yours
      :shadow: md

      With a local model nothing leaves your machine. With a remote one, the model sees names,
      types and code, never your data rows.

Quick start
-----------

Version 0.4 is not on PyPI yet. Until it is, install it from source as
:ref:`Installation <installation-from-source-before-the-pypi-release>` describes, then
continue from step 2.

.. code-block:: bash

   # 1. Install (Python 3.11–3.15)
   pip install ducta-server

   # 2. Start it from a folder of your choice: it opens http://127.0.0.1:8000
   ducta-server ui

   # 3. Optional: choose an AI model for Build and Ask
   ducta-server setup --provider ollama

Then follow :doc:`Getting started </getting_started>`.

Where to go
-----------

.. list-table::
   :header-rows: 1

   * - You are
     - Read
   * - New to ducta-server
     - :doc:`Installation </installation>`, then :doc:`Getting started </getting_started>`
   * - Setting it up for a team
     - :doc:`Running ducta-server </server>`, :doc:`Deployment </deployment_guide>` and :doc:`Security </security>`
   * - Writing pipelines by hand or on the command line
     - Ducta, the engine: `ducta.readthedocs.io <https://ducta.readthedocs.io/en/stable/>`__
   * - Stuck, or you found a bug
     - :doc:`Troubleshooting </troubleshooting>`, then an issue on `GitHub <https://github.com/faustinolopezramos/ducta-server/issues>`__

.. toctree::
   :maxdepth: 2
   :hidden:
   :caption: 🚀 Getting started

   installation
   getting_started
   web_app

.. toctree::
   :maxdepth: 2
   :hidden:
   :caption: 📖 User guide

   connect
   understand
   analyst
   analysis
   ai
   intents

.. toctree::
   :maxdepth: 2
   :hidden:
   :caption: 🖥️ Administration

   server
   deployment_guide
   security
   project_sections
   cli
   troubleshooting

.. toctree::
   :maxdepth: 2
   :hidden:
   :caption: 📚 Reference

   server_api
   reference/connections
   reference/understand
   reference/analyst
   reference/analysis
   reference/ai
   tutorials/fastapi_integration
   changelog
