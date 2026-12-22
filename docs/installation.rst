Installation
============

ducta-server runs on your own computer for one person, or on a server for a team. This
page installs it on your computer and opens the web app. For a team, read
:doc:`Running ducta-server </server>` and :doc:`Deployment </deployment_guide>` next.

Requirements
------------

.. list-table::
   :header-rows: 1

   * - Requirement
     - Needed for
   * - Python 3.11 to 3.15
     - everything
   * - Java 17 or 21
     - pipelines that run on Spark (the default for new projects). Without Java, a project can use the pandas engine instead: see :ref:`First start <installation-first-start>`
   * - An AI model, local or remote
     - **Build** and **Ask** only. Everything else works without one
   * - Docker
     - only to run ducta-server in a container

Check what you have:

.. code-block:: bash

   python3 --version     # Python 3.11 … 3.15
   java -version         # 17 or 21

Install with pip
----------------

Use an environment of its own, so nothing clashes with your other Python tools:

.. code-block:: bash

   python3 -m venv ducta-env
   source ducta-env/bin/activate        # Windows: ducta-env\Scripts\activate

   pip install ducta-server             # the server, and Ducta, its engine, with it
   pip install ducta-server "ducta[spark]"   # with Spark, to run pipelines on Spark

ducta-server runs on one minor release of Ducta (0.4.x). If the installed Ducta is
missing or another version, it says so when it starts.

.. important::

   **Until version 0.4 is on PyPI**, ``pip install ducta-server`` installs the earlier 0.3
   server, which does not match this documentation. Install
   :ref:`from source <installation-from-source-before-the-pypi-release>` instead.

.. _installation-from-source-before-the-pypi-release:

From source, before the PyPI release
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

You need the source of Ducta and of ducta-server in two folders side by side, plus Node.js
22.12 or later (24 recommended) for the web app. Run these from ducta-server's folder:

.. code-block:: bash

   pip install build
   (cd ../ducta && python -m build --wheel --outdir dist)     # builds Ducta's wheel
   pip install "$(ls ../ducta/dist/ducta-*.whl)[spark,mlops]"
   (cd ui && npm ci && npm run build)                       # the web app, before the next line
   pip install .

Check the installation:

.. code-block:: bash

   ducta-server --version     # ducta-server 0.4.0

.. _installation-first-start:

First start
-----------

From a folder that holds a Ducta project, or a workspace with ``projects/<name>/``:

.. code-block:: bash

   ducta-server ui

The browser opens http://127.0.0.1:8000. Only this computer can reach it, and there are
no accounts to sign in with. To open a project somewhere else:
``ducta-server ui --source /path/to/project``. Every option is in
:ref:`Command line <cli-start-the-web-app>`.

No project yet? Create one in the web app under **Projects › New project**. New projects run
on Spark. On a computer without Java, set ``settings.engine: pandas`` in the project's
``ducta.yaml``; the pandas engine reads local files only.

.. _installation-choose-an-ai-model:

Choose an AI model
------------------

**Build** and **Ask** need a model. Choose it once, for the whole computer or server:

.. code-block:: bash

   ducta-server setup --provider ollama       # a local model: nothing leaves your computer
   ducta-server setup --provider anthropic    # a remote one
   ducta-server login                         # keeps the remote one's API key in the system keychain
   ducta-server doctor                        # checks that it answers

You can also do it in the web app, under **AI › Settings**. Which model to choose, and what
it sees of your project: :doc:`AI: drafting, fixing and reviewing </ai>`.

Run it in Docker
----------------

The container is meant to serve other computers, so it starts only with accounts turned
on. Create a ``.env`` file next to ``docker-compose.yml``:

.. code-block:: bash

   AUTH_ENABLED=true
   JWT_SECRET_KEY=        # openssl rand -hex 32
   DUCTA_ADMIN_PASSWORD=  # a password of your own
   DUCTA_SECRETS_KEY=     # python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   POSTGRES_PASSWORD=     # another one, only letters and digits
   DATABASE_URL=postgresql+asyncpg://ducta:<POSTGRES_PASSWORD>@postgres:5432/ducta

Start it, and sign in at http://localhost:8000 as ``admin`` with ``DUCTA_ADMIN_PASSWORD``:

.. code-block:: bash

   docker compose -f docker-compose.yml --profile accounts up --build

The image includes Spark and Java. Until Ducta 0.4 is on PyPI, put its wheel in
``docker/wheels/`` first:

.. code-block:: bash

   (cd ../ducta && python -m build --wheel --outdir ../ducta_server/docker/wheels)

``docker-compose.yml`` describes the other settings. :doc:`Deployment </deployment_guide>`
covers a shared server in the cloud.

Coming from ducta-server 0.3
----------------------------

The package name is the same; from 0.4.0 ducta-server is a project of its own. It uses the
same folders and settings, so your history and configuration carry over. The commands are
``ducta-server ui`` and ``ducta-server server start | user | rotate-secrets | import-env-credentials``.

See also
--------

- :doc:`Getting started </getting_started>`: from a spreadsheet to a certified result.
- :doc:`A tour of the web app </web_app>`: what each section is for.
- :doc:`Running ducta-server </server>`: accounts, settings and serving a team.
