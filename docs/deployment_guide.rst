Deployment
==========

ducta-server runs in one of two ways:

1. **A shared server in the cloud**, for a team, on AWS, Azure or GCP.
2. **Your own workstation**: ``ducta-server ui`` on your machine, reading data in the cloud.

Both run ducta-server's web server, which installs ``ducta``, the engine, with it. Machines
that only run pipelines from the command line (a scheduler, CI) need ``ducta`` alone.

Which one to choose
-------------------

.. list-table::
   :header-rows: 1

   * -
     - Shared server
     - Workstation
   * - **For**
     - Data teams, shared runs, production
     - One engineer, interactive development
   * - **Web app**
     - ``https://ducta.company.com``, with accounts
     - ``http://localhost:8000``, no sign-in
   * - **Git repositories**
     - Cloned by the server with SSH keys or service tokens
     - Cloned with your own Git credentials
   * - **Cloud storage**
     - The machine's IAM role (AWS instance profile, Azure managed identity)
     - Your CLI session (``aws configure``, ``az login``)
   * - **Run history**
     - Shared PostgreSQL (``DATABASE_URL``)
     - Local SQLite (``~/.ducta/executions.db``)

A shared server in the cloud
----------------------------

ducta-server runs as one service inside your private network (VPC/VNet). People open it
in the browser to review pipelines, run them and read their certificates.

This repository's ``Dockerfile`` builds the server image (``docker build --target server .``:
the web app, the API and Ducta's CLI). It installs Ducta from PyPI, or until Ducta 0.4 is
published, from a wheel in ``docker/wheels/``. Ducta's own repository builds the CLI-only
image for schedulers and CI. The example below builds a server image from PyPI with cloud
connectors added.

The container
~~~~~~~~~~~~~

.. code-block:: dockerfile

   FROM python:3.11-slim

   RUN apt-get update && apt-get install -y --no-install-recommends \
       git \
       openssh-client \
       curl \
       ca-certificates \
       && rm -rf /var/lib/apt/lists/*

   WORKDIR /app

   # ducta-server brings the PostgreSQL drivers (asyncpg, psycopg2-binary) and installs
   # ducta. The cloud packages serve `ducta quality run`/`ducta profile` and an S3 run
   # lock; for Spark, see "Cloud storage" below.
   RUN pip install --no-cache-dir \
       "ducta-server" \
       "ducta[spark]" \
       "boto3" \
       "s3fs" \
       "adlfs" \
       "gcsfs"

   RUN mkdir -p /root/.ducta /root/.ssh

   EXPOSE 8000

   CMD ["ducta-server", "server", "start", "--host", "0.0.0.0", "--port", "8000", "--no-browser"]

Compose file
~~~~~~~~~~~~

ducta-server with PostgreSQL:

.. code-block:: yaml

   services:
     postgres:
       image: postgres:16-alpine
       restart: always
       environment:
         POSTGRES_DB: ducta
         POSTGRES_USER: ducta_admin
         POSTGRES_PASSWORD: strong_db_password
       volumes:
         - pgdata:/var/lib/postgresql/data

     ducta:
       build: .
       restart: always
       ports:
         - "8000:8000"
       environment:
         - ENVIRONMENT=production
         - AUTH_ENABLED=true
         - JWT_SECRET_KEY=generate_a_long_random_secret_key_here
         # Encrypts the passwords of connected databases; required with accounts.
         # A Fernet key; to rotate it, see "Database credentials" below.
         - DUCTA_SECRETS_KEY=generate_with_Fernet.generate_key
         - DUCTA_PRIVATE_NETWORKS=deny       # no loopback or private addresses as sources
         - DUCTA_ADMIN_PASSWORD=choose_a_strong_admin_password   # required in production; "admin" is refused
         - DATABASE_URL=postgresql+asyncpg://ducta_admin:strong_db_password@postgres:5432/ducta
         - CORS_ORIGINS=https://ducta.company.com   # a list: comma-separated or JSON
         - ALLOWED_HOSTS=ducta.company.com           # host names it answers to (DNS rebinding guard)
         - RUN_ISOLATION=process                     # each run in its own process (the default with accounts)
         - RATE_LIMIT_ENABLED=true
         # Exact host names: Azure DevOps clones over SSH from ssh.dev.azure.com,
         # over HTTPS from dev.azure.com.
         - GIT_CLONE_ALLOWED_HOSTS=ssh.dev.azure.com,dev.azure.com,github.com,git-codecommit.us-east-1.amazonaws.com,gitlab.com
       volumes:
         - ducta_data:/root/.ducta
         - /etc/ducta/ssh:/root/.ssh:ro
       depends_on:
         - postgres

   volumes:
     pgdata:
     ducta_data:

The :ref:`secure startup checklist <secure-startup-checklist>` explains the security settings.

Database credentials
~~~~~~~~~~~~~~~~~~~~

The passwords of the databases people connect (**Data › Sources**, **Data ›**
**Connections**) are encrypted with ``DUCTA_SECRETS_KEY``. A server with accounts never falls
back to the system keychain: without the key, a database with a password cannot be added.

Create a key, and keep it with the other server secrets (not in the workspace):

.. code-block:: bash

   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

To rotate it, give both keys with the new one first, re-encrypt, then drop the old key:

.. code-block:: bash

   DUCTA_SECRETS_KEY=<new>,<old> ducta-server server rotate-secrets
   # then restart the server with DUCTA_SECRETS_KEY=<new>

The command exits with 2 and names the sources no key could read. Their credentials have
to be entered again in the web app.

Network and isolation
~~~~~~~~~~~~~~~~~~~~~

- ``DUCTA_PRIVATE_NETWORKS=deny`` stops sources from connecting to loopback and private
  addresses, so the server cannot be used to probe its own network. Cloud metadata
  addresses are always refused.
- ``DUCTA_SECRET_REFERENCES`` lists the secret-store locations a connection may point at
  (unset: administrators only).
- Roles can be limited to one project (``ducta-server server user grant``). A ``developer``
  there still runs code in the server: run one server per team when developers must not
  share data.

A project mounted from the host (a bind mount, a shared volume) is often owned by another
user than the container's, and the CLI stops with ``File not owned by current user``. Run
the container as the folder's owner, or set ``DUCTA_PERMISSIVE_PATH_VALIDATION=1``: it
skips only that ownership check; world-writable files are still refused.

Git repositories
~~~~~~~~~~~~~~~~

The server needs permission to clone and pull from your Git provider.

1. **Create an SSH key pair on the host:**

   .. code-block:: bash

      ssh-keygen -t ed25519 -C "ducta-server@company.com" -f /etc/ducta/ssh/id_ed25519 -N ""

2. **Register the public key with your provider:**

   - **Azure DevOps:** *User Settings › SSH Public Keys › New Key*.
   - **AWS CodeCommit:** *IAM Console › Users › Security credentials › SSH public keys for*
     *AWS CodeCommit*. Note the **SSH Key ID** it generates.
   - **GitHub / GitLab:** a repository deploy key, or an organization bot user.

3. **Write** ``/etc/ducta/ssh/config``:

   .. code-block:: text

      Host ssh.dev.azure.com
        IdentityFile /root/.ssh/id_ed25519
        StrictHostKeyChecking accept-new

      Host git-codecommit.*.amazonaws.com
        User <YOUR_IAM_SSH_KEY_ID>
        IdentityFile /root/.ssh/id_ed25519
        StrictHostKeyChecking accept-new

      Host github.com
        IdentityFile /root/.ssh/id_ed25519
        StrictHostKeyChecking accept-new

Cloud storage
~~~~~~~~~~~~~

Do not put static cloud keys in containers. Give the host an IAM role:

- **AWS:** an IAM instance profile (EC2) or IRSA (EKS) with access to your S3 buckets.
- **Azure:** a managed identity on the VM or Container App, with **Storage Blob Data**
  **Contributor** on the storage account.
- **Google Cloud:** a service account with **Storage Object Admin** on the Compute Engine
  instance.

Ducta passes a dataset's URI to the engine as written, so what reads it depends on where
pipelines run:

.. list-table::
   :header-rows: 1

   * - Runs on
     - Reads cloud paths
   * - Local Spark (``settings.mode: local``, a server's default)
     - Not by default: ``s3://`` fails with *No FileSystem for scheme "s3"*. Add your cloud's Hadoop connector to ``settings.spark_config`` (``spark.jars.packages``, for example ``org.apache.hadoop:hadoop-aws`` for ``s3a://``) and use its scheme
   * - Databricks
     - ``s3://``, ``abfss://`` and ``gs://`` natively
   * - ``ducta quality run``, ``ducta profile``
     - Through fsspec with pandas: install ``s3fs``, ``adlfs`` or ``gcsfs``

``boto3`` is needed only for a run lock kept on S3
(``settings.run_lock: {backend: storage, dir: s3://…}``).

.. code-block:: yaml

   silver.sales.orders:
     format: parquet
     path: s3a://company-datalake/silver/sales/orders/

Your own workstation
--------------------

Developers run ducta-server locally to build, test and debug pipelines.

Install
~~~~~~~

.. code-block:: bash

   python3 -m venv .venv
   source .venv/bin/activate

   # The web app; it installs Ducta's engine and CLI with it
   pip install ducta-server "ducta[spark]"

   # Optional: cloud filesystems for `ducta quality run` / `ducta profile`
   # (Spark needs its own connector: see "Cloud storage" above)
   pip install s3fs             # AWS S3
   pip install adlfs            # Azure Data Lake Storage Gen2
   pip install gcsfs            # Google Cloud Storage

Sign in to your cloud
~~~~~~~~~~~~~~~~~~~~~

.. code-block:: bash

   # AWS
   aws configure
   aws sso login --profile company-profile   # or with SSO

   # Azure
   az login

   # Google Cloud
   gcloud auth application-default login

Start the web app
~~~~~~~~~~~~~~~~~

From your project's folder, or with ``--source``:

.. code-block:: bash

   cd ~/projects/sales_pipeline
   ducta-server ui

The browser opens ``http://localhost:8000``.

Open a workspace
~~~~~~~~~~~~~~~~

At ``http://localhost:8000/setup``:

- **Local folder:** a repository already cloned on your machine.
- **Git repository:** its SSH URL (``git@ssh.dev.azure.com:...``, ``git@github.com:...``).
  Your own SSH agent (``~/.ssh/``) is used.

Daily work
~~~~~~~~~~

1. **Edit pipelines and code.** Turn on **Engineering** at the bottom of the menu. Type
   checking and completion come from a Python language server when one is installed
   (``basedpyright``, ``pyright`` or ``python-lsp-server``; ``LSP_COMMAND`` picks one).
2. **Run a sample.** Select a node and press **Sample** (or ⌘/Ctrl+Enter in its code) to
   run it on the first 100 rows of each input. Outputs go to ``.ducta/scratch``, never to
   the real datasets.
3. **Check.** The **Problems** dock shows DAG and data-contract problems.
4. **Commit.** Stage and commit in **Git** (with **Engineering** on). Pull and push there
   need a workspace opened from a Git URL; for a local folder, use a terminal.

See also
--------

- :doc:`Running ducta-server </server>`: accounts, settings and where things are kept.
- :ref:`Secure startup checklist <secure-startup-checklist>`: every setting to
  review before others can reach the server.
- :doc:`Security </security>`: the threat model and known limitations.
