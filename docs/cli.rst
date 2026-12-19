Command line: ``ducta-server``
==============================

Everything in the web app works without a terminal. The command line is for starting the
server, choosing the model and managing accounts. It also serves people who prefer to
draft and review from a terminal. Every command has ``--help`` with all its options.

.. code-block:: bash

   ducta-server --version
   ducta-server <command> --help

``-v`` shows debug output and ``-q`` only errors. Put them before the command:
``ducta-server -q doctor``.

Pipelines themselves are run with Ducta's ``ducta`` command (``ducta start``, ``ducta check``…):
see `Ducta's CLI <https://ducta.readthedocs.io/en/stable/cli_usage.html>`__.

.. _cli-start-the-web-app:

Start the web app
-----------------

.. list-table::
   :header-rows: 1

   * - Command
     - Does
   * - ``ducta-server ui``
     - Starts the web app and its API on one port, and opens the browser
   * - ``ducta-server server start``
     - The same, with the same options, for a server

.. list-table::
   :header-rows: 1

   * - Option
     - Default
     - Meaning
   * - ``--port``
     - ``8000``
     - Port
   * - ``--host``
     - ``127.0.0.1``
     - Address to bind. Any other address needs accounts (:doc:`Running ducta-server </server>`)
   * - ``--source``
     - the project around the current folder
     - Workspace path or Git URL to open
   * - ``--db``
     - ``~/.ducta/executions.db``
     - SQLite database for run history and accounts
   * - ``--no-browser``
     -
     - Do not open a browser
   * - ``--allow-unauthenticated``
     -
     - Serve another address without accounts. Anyone who reaches it can run code

Choose the AI model
-------------------

.. list-table::
   :header-rows: 1

   * - Command
     - Does
   * - ``ducta-server setup --provider <p>``
     - Chooses the provider and model: ``ollama``, ``lmstudio``, ``openai``, ``anthropic``, ``gemini`` or ``openai_compatible``. Options: ``--model``, ``--base-url``, ``--api-key-env`` (the *name* of a variable, never the key) and ``--effort`` (Anthropic)
   * - ``ducta-server login``
     - Keeps the provider's API key in the system keychain
   * - ``ducta-server logout``
     - Removes it
   * - ``ducta-server doctor``
     - Shows the configuration and checks that the model answers
   * - ``ducta-server eval``
     - Measures how well the configured model drafts (:doc:`AI: reference </reference/ai>`)

The choice is kept in ``~/.ducta/ai.toml`` and applies to the whole machine or server.
:doc:`AI: drafting, fixing and reviewing </ai>` explains how to choose.

Accounts
--------

``ducta-server server user <command>``. Accounts live in the server's database: SQLite by
default, PostgreSQL when ``DATABASE_URL`` is set. ``--db`` chooses another SQLite file.

.. list-table::
   :header-rows: 1

   * - Command
     - Does
   * - ``add <username>``
     - Creates a user; asks for the password, or reads it from ``--password-env VAR``. Options: ``--role`` (repeat for several) and ``--email``
   * - ``list``
     - Users, their roles, and whether they are active
   * - ``set-role <username>``
     - Replaces a user's roles
   * - ``set-password <username>``
     - Changes a password
   * - ``disable`` / ``enable <username>``
     - Refuses a user's logins / allows them again
   * - ``grant <username> <project> <role>``
     - Gives a role in one project
   * - ``revoke <username> <project> <role>``
     - Takes it away
   * - ``members <project>``
     - Who holds a role in a project

:ref:`Running ducta-server <server-accounts>` describes the roles.

Server maintenance
------------------

.. list-table::
   :header-rows: 1

   * - Command
     - Does
   * - ``ducta-server server rotate-secrets``
     - Encrypts the stored database passwords again with the first key of ``DUCTA_SECRETS_KEY`` (:ref:`how <server-rotating-the-key-of-stored-credentials>`)
   * - ``ducta-server server import-env-credentials``
     - Moves the database logins in a project's ``.env`` into encrypted connections (:ref:`how <server-moving-logins-out-of-a-projects-env>`)

Draft and review with AI
------------------------

These are the same features as **Build** and **AI** in the web app. A draft is checked
like an unsaved edit and written only when you accept it: nothing is run or committed.
Each command works on the project around the current folder, or on ``--base-path``.

.. list-table::
   :header-rows: 1

   * - Command
     - Does
   * - ``new "<request>"``
     - Drafts an intent: what one dataset must be, with examples. No code
   * - ``compile <name>``
     - Turns an intent into code with the model, and proves it against the intent's examples
   * - ``intent new`` / ``intent status``
     - Creates an intent to fill in by hand / shows whether each intent and its code are still in step. No model
   * - ``extend <pipeline> "<request>"``
     - Drafts new nodes for an existing pipeline
   * - ``fix <pipeline>``
     - Drafts a fix for its validation problems, a run's error (``--error-file``) or a note (``--note``)
   * - ``revise <draft-id> --note "…"``
     - Asks for changes to a draft
   * - ``drafts`` / ``apply <draft-id>``
     - Lists the project's drafts / writes one to the project
   * - ``quality <pipeline> <node>``
     - Proposes the quality checks of a node's output, proven on its data
   * - ``document``
     - Proposes descriptions for undocumented datasets, pipelines and nodes
   * - ``review <pipeline> [node]``
     - Reviews a pipeline or a node. ``--no-ai`` runs only Ducta's own checks; ``--fail-on high`` exits 3, for CI
   * - ``explain --error-file <file>``
     - Explains why a run failed and what to do
   * - ``architect plan | check | scaffold | build | verify``
     - Ducta Architect: designs several pipelines as a blueprint, then builds them
   * - ``sentinel status | incidents | show | triage | watch | pause | resume | resolve | ignore``
     - Ducta Sentinel: incidents for failed and late runs, and safe re-runs outside protected environments

The drafting commands share these options:

- ``--attempts``: how many times the model may fix validation problems (default 3);
- ``--write``: write the draft once it validates;
- ``--yes``: do not ask first;
- ``--force``: write even if it does not validate;
- ``--output-format json``.

Exit codes
----------

.. list-table::
   :header-rows: 1

   * - Code
     - Meaning
   * - ``0``
     - It worked
   * - ``2``
     - The configuration or the request is wrong (no provider, no key, no project)
   * - ``3``
     - A draft does not validate, or ``review --fail-on`` found something at least that severe
   * - ``5``
     - The model could not be reached or understood

See also
--------

- :doc:`Running ducta-server </server>`: settings, accounts and roles.
- :doc:`AI: drafting, fixing and reviewing </ai>` and :doc:`Intents </intents>`: the drafting
  commands in detail.
- `Ducta's CLI <https://ducta.readthedocs.io/en/stable/cli_usage.html>`__: ``ducta start``,
  ``ducta check`` and the engine's commands.
