Data sources: reference
=======================

The details behind :doc:`Bring in your data </connect>`: for whoever runs the server, calls its API, or wants
to know exactly how it works.

Where the data is
-----------------

Imported data goes to ``<paths.input>/sources/…``. That folder and ``.ducta/uploads/`` are
added to the project's ``.gitignore``. Samples from **Explore a sample** stay in
``.ducta/cache/explore/`` for 24 hours and never become datasets.

Limits and settings
-------------------

.. list-table::
   :header-rows: 1

   * - Variable
     - Default
     - Effect
   * - ``DUCTA_UPLOAD_MAX_MB``
     - 200
     - Largest upload
   * - ``DUCTA_EXCEL_MAX_MB``
     - 50
     - Largest Excel workbook
   * - ``DUCTA_SECRETS_KEY``
     - —
     - Fernet key that encrypts database passwords. Required when the server requires strong credentials; locally the OS keychain keeps a key when it is unset. Generate one with ``python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"``. Several keys, comma-separated (``new,old``): the first encrypts, any decrypts; ``ducta-server server rotate-secrets`` encrypts everything stored again with the first
   * - ``DUCTA_PANDAS_MAX_MB``
     - 1024
     - Data on disk above which a project is advised to run on Spark
   * - ``DUCTA_PRIVATE_NETWORKS`` (old name ``DUCTA_CONNECT_PRIVATE_NETWORKS`` still read)
     - ``allow``
     - ``deny``: databases on loopback or private addresses are refused. Cloud metadata addresses (link-local, ``fd00:ec2::254``, ``100.100.100.200``, ``192.0.0.192``) are refused always. A host is resolved once and the connection goes to the address that was checked

Uploads not imported expire after 24 hours. Database statements time out after
60 seconds; previews return at most 500 rows.

MySQL and SQL Server need their driver: ``pip install "ducta-server[mysql]"`` or
``"ducta-server[sqlserver]"``.

API
---

Under ``/api/projects/{project_id}/sources`` (permission ``source.read`` to list and
preview, ``source.write`` to change):

.. list-table::
   :header-rows: 1

   * - Method and path
     - Does
   * - ``GET ""``
     - The project's sources
   * - ``POST /uploads?filename=…``
     - Upload a file (raw request body)
   * - ``GET /uploads/{id}/preview``
     - Preview, with ``sheet``, ``header``, ``delimiter``, ``encoding``, ``decimal``
   * - ``DELETE /uploads/{id}``
     - Discard an upload
   * - ``POST /uploads/{id}/import``
     - Import it (runs in the background)
   * - ``POST /databases/test``
     - Test a connection without saving it
   * - ``POST /databases``
     - Save a database source (tested first)
   * - ``GET /{id}/schemas``, ``GET /{id}/tables``, ``GET /{id}/tables/preview``
     - Browse a database source
   * - ``GET /{id}/tables/describe?table=…&schema=…``
     - Columns, declared primary and foreign keys, comment
   * - ``POST /{id}/tables/explore``
     - Profile a sample before importing: ``{"table", "schema", "rows" (≤ 100 000), "refresh"}``; also needs ``understand.run``
   * - ``GET /connectors``
     - The kinds of source this server connects to, with their capabilities
   * - ``GET /engine``, ``PUT /engine``
     - The engine advice; choose ``pandas`` or ``spark`` (``PUT`` also needs ``config.write``)
   * - ``POST /{id}/import``
     - Import chosen tables (background)
   * - ``GET /{id}``, ``DELETE /{id}``
     - One source; remove it

How connections work
--------------------

A connection is *personal* (its owner's) or
*organization* (an admin's), holds no secret in its configuration, and moves through
``registered → active ⇄ suspended → retired``. Its credentials are versioned, encrypted at
rest (Fernet) or kept as a **reference** to an external secret manager
(``ref:vault:<mount>/<path>``, ``ref:aws:<secret-id>``, ``ref:azure:<vault>/<name>``,
``ref:databricks:<scope>/<key>``; extras ``ducta-server[aws]``, ``[azure]``, ``[databricks]``; Vault
uses ``VAULT_ADDR`` and ``VAULT_TOKEN``). The server reads a reference with its own identity,
so ``DUCTA_SECRET_REFERENCES`` lists where people may point (``vault:secret/data/ducta/, aws:ducta/``; ``*`` for anywhere); with it unset only an administrator (``connection.manage``)
may add a reference. A credential is *shared* or *per user* (each person brings theirs,
as Unity Catalog expects).

Who may do what is **grants** (``browse``, ``use``, ``manage``) on top of the global role, the
project role, the binding's scope and the source's state: five layers,
checked on every read, and every read is written to the **access log**.

Under ``/api/connections`` (``connection.create`` to create; manage grant to change):

.. list-table::
   :header-rows: 1

   * - Method and path
     - Does
   * - ``GET ""``, ``POST ""``
     - Connections you can see; create one (tested first)
   * - ``POST /test``
     - Test settings without saving
   * - ``GET /{id}``, ``PATCH /{id}``
     - One connection, its bindings and credential versions; change it
   * - ``POST /{id}/test``
     - Test it again
   * - ``POST /{id}/credentials``
     - A new credential version (value or reference)
   * - ``POST /{id}/credentials/destroy-previous``
     - Destroy superseded versions
   * - ``GET /{id}/grants``, ``PUT /{id}/grants/{user}``, ``DELETE /{id}/grants/{user}``
     - Grants
   * - ``POST /{id}/suspend``, ``POST /{id}/resume``, ``POST /{id}/retire``
     - Life cycle
   * - ``GET /{id}/browse``
     - Schemas, tables, folders or files it reaches

A project **binds** a connection as a source, with a scope (schemas or tables):

.. list-table::
   :header-rows: 1

   * - Method and path
     - Does
   * - ``POST /api/projects/{p}/sources/bind``
     - Bind a connection (``connection_id``, ``name``, ``scope``)
   * - ``PATCH /api/projects/{p}/sources/{id}/scope``
     - Narrow or widen the scope
   * - ``POST /api/projects/{p}/sources/{id}/live``
     - Read tables **live**: the engine reads them at run time
   * - ``GET /api/projects/{p}/sources/access-log``
     - Who read what, when

.. _reference-connections-logins-kept-in-a-projects-env:

Logins kept in a project's ``.env``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Connections are no longer saved to ``.env``: creating or deleting one through
``/api/ingestion/connections`` answers ``410 Gone``. Move the logins a project already has
there into encrypted connections, owned by one user:

.. code-block:: bash

   ducta-server server import-env-credentials shop /path/to/projects/shop --owner maria

It prints what moved, and what stayed and why. The lines that moved leave the ``.env``.

Live mode
~~~~~~~~~

A live source writes an entry in the project's sources file **without credentials**; the
server injects them into the environment of each run's process and
nowhere else, so no secret is on disk. Live runs therefore need process isolation (the
default child-process runner). Revoking a binding removes the entry and freezes the
datasets already written.

Kinds
~~~~~

.. list-table::
   :header-rows: 1

   * - Kind
     - Reads
     - Notes
   * - ``postgresql``, ``mysql``, ``sqlserver``, ``sqlite``
     - Tables (SQLAlchemy)
     - MySQL/SQL Server need ``ducta-server[mysql]`` / ``ducta-server[sqlserver]``
   * - ``databricks``
     - Unity Catalog tables
     - ``ducta[databricks-sql]``; ``host``, ``http_path``, ``catalog``; per-user tokens
   * - ``folder``, ``s3``, ``gcs``, ``adls``
     - Folders as schemas; files and patterns (``ventas_*.csv``) as tables
     - ``pyarrow.fs``; a monthly folder of CSVs becomes one dataset

Connector SDK
~~~~~~~~~~~~~

Every kind is a *connector type* (``ducta_server.connect.connectors``): a kind, a label, its
capabilities and a function that opens it. A package adds one through the entry point
group ``ducta_server.connectors``; it cannot replace a built-in, and a broken one is skipped
with a warning. ``ducta_server.connect.sdk.check_conformance(type, sample_config)`` checks that
it keeps the rules of a connector: it only reads, names tables only from what the system lists,
limits previews, times out, and sends hosts through Ducta's
``ducta.gate.gateway.netguard``.

Tests against a real PostgreSQL
-------------------------------

``tests/connect/test_postgres.py`` runs when these are set, and is skipped otherwise. The
database needs schema ``ventas`` with table ``pedidos`` (1200 rows) and view ``grandes``, and an
empty table ``public.vacia``: ``scripts/pg_fixture.sql`` creates them in an empty database, as
CI does.

.. code-block:: bash

   psql -h 127.0.0.1 -U ducta -d shop -v ON_ERROR_STOP=1 -f scripts/pg_fixture.sql
   export DUCTA_TEST_PG_HOST=127.0.0.1 DUCTA_TEST_PG_PORT=5432 \
          DUCTA_TEST_PG_USER=ducta DUCTA_TEST_PG_PASSWORD=… DUCTA_TEST_PG_DB=shop
   pytest -m postgres tests/connect/test_postgres.py

See also
--------

- :doc:`Bring in your data </connect>`: the guide.
- :ref:`Running ducta-server <server-rotating-the-key-of-stored-credentials>`: rotating ``DUCTA_SECRETS_KEY``.
