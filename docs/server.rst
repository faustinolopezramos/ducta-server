Running ducta-server
====================

How to run the server: options, settings, accounts and where data is kept. To install
it, see :doc:`Installation </installation>`; before others can reach it, read
:doc:`Security </security>`.

One process, one port
---------------------

``ducta-server ui`` and ``ducta-server server start`` serve the REST API, the WebSockets and
the web app together. ``ui`` is for your own machine and opens the browser; add
``--no-browser`` on a server.

.. list-table::
   :header-rows: 1

   * - Option
     - Default
     - Meaning
   * - ``--host``
     - ``127.0.0.1``
     - Address to bind
   * - ``--port``
     - ``8000``
     - Port
   * - ``--source``
     - the project around the current folder
     - Workspace or Git URL to open
   * - ``--db``
     - ``~/.ducta/executions.db``
     - SQLite database for history and accounts
   * - ``--no-browser``
     -
     - Do not open a browser
   * - ``--allow-unauthenticated``
     -
     - Serve other machines without accounts. Anyone who reaches it can run code

On an address other than this machine's, the server refuses to start without
authentication. ``/health`` answers when it is up.

.. _server-settings:

Settings
--------

Environment variables, or a ``.env`` file in the folder the server starts in.

.. list-table::
   :header-rows: 1

   * - Variable
     - Default
     - Meaning
   * - ``AUTH_ENABLED``
     - ``false``
     - Require sign-in
   * - ``JWT_SECRET_KEY``
     - public default
     - Signs sessions: set a long random value
   * - ``DUCTA_ADMIN_PASSWORD``
     - ``admin``
     - Password of the first administrator
   * - ``ALLOWED_HOSTS``
     - any
     - Names users type to reach the server
   * - ``DATABASE_URL``
     - SQLite file
     - ``postgresql+asyncpg://…`` for a shared server
   * - ``RUN_ISOLATION``
     - ``auto``
     - ``process`` when accounts are on, ``thread`` on a personal machine
   * - ``MAX_CONCURRENT_EXECUTIONS``
     - ``5``
     - Runs at once
   * - ``EXECUTION_TIMEOUT_SECONDS``
     - ``3600``
     - Default run timeout
   * - ``ENVIRONMENT``
     - ``development``
     - ``production`` refuses default credentials
   * - ``LOG_LEVEL``, ``LOG_FORMAT``
     - ``INFO``, ``auto``
     - Server logs
   * - ``DUCTA_SECRETS_KEY``
     - system keychain on a personal machine
     - Encrypts the passwords of connected databases
   * - ``SENTINEL_SCAN_MINUTES``
     - ``1``
     - How often Sentinel looks at runs
   * - ``DUCTA_PRIVATE_NETWORKS``
     - ``allow``
     - ``deny``: people cannot connect databases on the server's own network
   * - ``DUCTA_QUOTA_GOALS_PER_DAY``, ``DUCTA_QUOTA_QUESTIONS_PER_DAY``, ``DUCTA_QUOTA_MODEL_TOKENS_PER_DAY``
     - ``0`` (no limit)
     - What one person may use in 24 hours: goals in Build, questions in Ask, model tokens
   * - ``DUCTA_PUBLIC_URL``
     -
     - The address people open: alerts link to runs with it

Every setting: :ref:`Secure startup checklist <secure-startup-checklist>`.

Single sign-on (``DUCTA_OIDC_*``) creates an account on a person's first sign-in and binds
it to who the provider says they are (issuer and ``sub``). It never signs in to a local
account (one with a password) of the same name, nor to another provider person's
account: the sign-in is refused (403) and an administrator renames one of them.

.. _server-accounts:

Accounts
--------

By default there are no accounts and the server answers only on this machine. To let
others in, turn accounts on, create them, and start the server on an address others can
reach:

.. code-block:: bash

   export AUTH_ENABLED=true
   export JWT_SECRET_KEY="$(openssl rand -hex 32)"
   export DUCTA_ADMIN_PASSWORD='a password of your own'
   ducta-server server user add maria --role member      # asks for the password
   ducta-server server user grant maria shop developer   # a role in one project
   ducta-server server start --host 0.0.0.0

Read :doc:`Security </security>` first. The commands to manage accounts:

.. code-block:: bash

   ducta-server server user add <name> --role developer   # --password-env VAR in scripts
   ducta-server server user list
   ducta-server server user set-role <name> operator
   ducta-server server user disable <name>
   ducta-server server user grant <name> <project> developer
   ducta-server server user members <project>

.. list-table::
   :header-rows: 1

   * - Role
     - Can
   * - ``admin``
     - Everything, including accounts and the AI model
   * - ``developer``
     - Build, edit and run, except in protected environments (``prod``)
   * - ``operator``
     - Run anywhere, approve metrics, certify results; edits nothing else
   * - ``viewer``
     - Read, and ask questions about the data
   * - ``member``
     - Nothing until given a role in a project

To limit someone to some projects, make them ``member`` and use ``grant`` for each project.
A role held in a project counts only for requests wholly inside it: its files, runs,
schedules and pages. A request that names another project, or the whole workspace (Git,
the list of every node), takes a global role; Git and project members never come from a
project role. A ``developer`` in one project still runs code in the server: see
:doc:`Security </security>`.
Build needs two people with these roles: a ``developer`` approves the result and its steps,
an ``operator`` certifies it.

Add ``--db <file>`` before the subcommand when the server uses a database other than the
default; ``DATABASE_URL`` wins if it is set.

Keep accounts in PostgreSQL on a server others use: pipelines run as the same operating
system user and could rewrite a SQLite file, roles included.

.. _server-rotating-the-key-of-stored-credentials:

Rotating the key of stored credentials
--------------------------------------

.. code-block:: bash

   export DUCTA_SECRETS_KEY="<new>,<old>"
   ducta-server server rotate-secrets
   export DUCTA_SECRETS_KEY="<new>"

.. _server-moving-logins-out-of-a-projects-env:

Moving logins out of a project's ``.env``
-----------------------------------------

.. code-block:: bash

   ducta-server server import-env-credentials <project> <project folder> --owner <user>

Details: :ref:`Data sources: reference <reference-connections-logins-kept-in-a-projects-env>`.

What runs a pipeline
--------------------

Every run is Ducta's: the server starts it, streams its logs and keeps its record; the
run certificate is written in the project, as with ``ducta start``. Before starting one,
the server checks the :doc:`intents </intents>` of the pipeline and refuses stale compiled
code in a protected environment. A run started with ``ducta start`` is not checked.

Ducta runs first the pipelines another one needs, declared in ``depends_on`` or inferred from
the datasets it reads. Each leaves its own certificate; the history shows it as part of the
run that started it (``origin: chain``, ``parent_execution_id``) when project, environment, time
and chain point to a single run, and as a command line run (``cli``) otherwise.

Where things are kept
---------------------

.. list-table::
   :header-rows: 1

   * - What
     - Where
   * - History and accounts
     - ``~/.ducta/executions.db``, or ``DATABASE_URL``
   * - Model settings
     - ``~/.ducta/ai.toml`` and ``DUCTA_AI_*``
   * - Model API key
     - system keychain, or the variable you name
   * - Run certificates
     - in each project, under its output folder

See also
--------

- :doc:`Deployment </deployment_guide>`: a shared server in the cloud, or your workstation.
- :doc:`REST API </server_api>`: routes, every setting, roles and permissions.
- :doc:`Command line </cli>`: every ``ducta-server`` command.
