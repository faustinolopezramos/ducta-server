# CONNECT — bring data into a project

> Reading files and tables, the database connector and the network guard are Ducta's
> (`ducta.gate.land`, `ducta.gate.gateway.netguard`); CONNECT keeps uploads, the source
> registry, credentials and the web app ([ADR 0001](adr/0001-product-vision-and-engine.md) §6).

The **Sources** page (`/p/<project>/sources`) brings a file or database tables into a
project as a Parquet dataset, without Spark and without code. Design and decisions:
[ADR 0003](adr/0003-data-foundation-connect-understand.md).

## In the web app

1. **Add source** → drop a file (CSV, TSV, TXT, XLSX, XLS) or choose **Connect a database**.
2. A file is checked before anything is read, then previewed: the sheet, whether the
   first row holds the column names and, for CSV, the separator, decimal mark and
   encoding Ducta detected (each can be changed). Rows that cannot be read are listed
   with their line number; import without them or fix the file.
3. A database: type, server, port, database, user and password → **Test connection**
   (required before saving) → choose a schema and tables → preview → import.
   For the table in focus, the page shows the **keys the database declares** (primary
   key, foreign keys, comment) and **Explore a sample**: the table's first rows (10 000
   at most, about 50 MB) profiled before anything is imported, figures labelled as a
   sample's.
4. The source page shows its status, rows, columns and the datasets it created, with
   **Explore data**.

An imported file becomes `sources.<name>`; a database table `sources.<name>.<table>`.
The data is at `<paths.input>/sources/…`, and both that folder and `.ducta/uploads/`
are added to the project's `.gitignore`.

**Declared keys reach UNDERSTAND.** Each imported table keeps the keys its database
declared. **Find relationships** suggests them first, with confidence 1 and the origin
*Declared by the database*; a person still confirms them (ADR 0003 §9).

**Engine.** The Sources page shows Ducta's advice (`ducta.advise_engine`; Ducta knows
what its engines read): which engine the project runs on and which one its data calls
for: Ducta's **pandas** engine (no Java) when every dataset is a local CSV,
JSON, Parquet or Excel file, no node ingests from a database and the data stays under
`DUCTA_PANDAS_MAX_MB`; **Spark** otherwise, with the reasons. After an import, a project
with **no pipelines and no engine chosen** is set to pandas when its data fits. A project
with pipelines is only advised: switching (`settings.engine`) is a person's choice and
needs `config.write`, because node code written for one engine may not run on the other.

**Explore cache.** Samples live in `<project>/.ducta/cache/explore/`, expire after 24
hours, and are never catalog datasets.

## Limits and settings

| Variable | Default | Effect |
|---|---|---|
| `DUCTA_UPLOAD_MAX_MB` | 200 | Largest upload |
| `DUCTA_EXCEL_MAX_MB` | 50 | Largest Excel workbook |
| `DUCTA_SECRETS_KEY` | — | Fernet key that encrypts database passwords. Required when the server requires strong credentials; locally the OS keychain keeps a key when it is unset. Generate one with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Several keys, comma-separated (`new,old`): the first encrypts, any decrypts; `ducta-ai server rotate-secrets` encrypts everything stored again with the first |
| `DUCTA_PANDAS_MAX_MB` | 1024 | Data on disk above which a project is advised to run on Spark |
| `DUCTA_PRIVATE_NETWORKS` (old name `DUCTA_CONNECT_PRIVATE_NETWORKS` still read) | `allow` | `deny`: databases on loopback or private addresses are refused. Cloud metadata addresses (link-local, `fd00:ec2::254`, `100.100.100.200`, `192.0.0.192`) are refused always. A host is resolved once and the connection goes to the address that was checked |

Uploads not imported expire after 24 hours. Database statements time out after
60 seconds; previews return at most 500 rows.

MySQL and SQL Server need their driver: `pip install "ducta-ai[mysql]"` or
`"ducta-ai[sqlserver]"`.

## API

Under `/api/projects/{project_id}/sources` (permission `source.read` to list and
preview, `source.write` to change):

| Method and path | Does |
|---|---|
| `GET ""` | The project's sources |
| `POST /uploads?filename=…` | Upload a file (raw request body) |
| `GET /uploads/{id}/preview` | Preview, with `sheet`, `header`, `delimiter`, `encoding`, `decimal` |
| `DELETE /uploads/{id}` | Discard an upload |
| `POST /uploads/{id}/import` | Import it (runs in the background) |
| `POST /databases/test` | Test a connection without saving it |
| `POST /databases` | Save a database source (tested first) |
| `GET /{id}/schemas`, `GET /{id}/tables`, `GET /{id}/tables/preview` | Browse a database source |
| `GET /{id}/tables/describe?table=…&schema=…` | Columns, declared primary and foreign keys, comment |
| `POST /{id}/tables/explore` | Profile a sample before importing: `{"table", "schema", "rows" (≤ 100 000), "refresh"}`; also needs `understand.run` |
| `GET /connectors` | The kinds of source this server connects to, with their capabilities |
| `GET /engine`, `PUT /engine` | The engine advice; choose `pandas` or `spark` (`PUT` also needs `config.write`) |
| `POST /{id}/import` | Import chosen tables (background) |
| `GET /{id}`, `DELETE /{id}` | One source; remove it |

## Connections (ADR 0003)

A **connection** is made once and serves many projects. It is *personal* (its owner's) or
*organization* (an admin's), holds no secret in its configuration, and moves through
`registered → active ⇄ suspended → retired`. Its credentials are versioned, encrypted at
rest (Fernet) or kept as a **reference** to an external secret manager
(`ref:vault:<mount>/<path>`, `ref:aws:<secret-id>`, `ref:azure:<vault>/<name>`,
`ref:databricks:<scope>/<key>`; extras `ducta-ai[aws]`, `[azure]`, `[databricks]`; Vault
uses `VAULT_ADDR` and `VAULT_TOKEN`). A credential is *shared* or *per user* (each person
brings theirs, as Unity Catalog expects).

Who may do what is **grants** (`browse`, `use`, `manage`) on top of the global role, the
project role (`project_members`), the binding's scope and the source's state: five layers,
checked on every read, and every read is written to the **access log**.

Under `/api/connections` (`connection.create` to create; manage grant to change):

| Method and path | Does |
|---|---|
| `GET ""`, `POST ""` | Connections you can see; create one (tested first) |
| `POST /test` | Test settings without saving |
| `GET /{id}`, `PATCH /{id}` | One connection, its bindings and credential versions; change it |
| `POST /{id}/test` | Test it again |
| `POST /{id}/credentials` | A new credential version (value or reference) |
| `POST /{id}/credentials/destroy-previous` | Destroy superseded versions |
| `GET /{id}/grants`, `PUT /{id}/grants/{user}`, `DELETE /{id}/grants/{user}` | Grants |
| `POST /{id}/suspend`, `/resume`, `/retire` | Life cycle |
| `GET /{id}/browse` | Schemas, tables, folders or files it reaches |

A project **binds** a connection as a source, with a scope (schemas or tables):

| Method and path | Does |
|---|---|
| `POST /api/projects/{p}/sources/bind` | Bind a connection (`connection_id`, `name`, `scope`) |
| `PATCH /api/projects/{p}/sources/{id}/scope` | Narrow or widen the scope |
| `POST /api/projects/{p}/sources/{id}/live` | Read tables **live**: the engine reads them at run time |
| `GET /api/projects/{p}/sources/access-log` | Who read what, when |

The old `/api/ingestion/connections` routes answer `410 Gone`. Saved `.env` credentials
move into encrypted connections with `ducta-ai server import-env-credentials`.

### Live mode

A live source writes an entry in the project's sources file **without credentials**; the
server injects them into the environment of each run's process (`env_for_project`) and
nowhere else, so no secret is on disk. Live runs therefore need process isolation (the
default child-process runner). Revoking a binding removes the entry and freezes the
datasets already written.

### Kinds

| Kind | Reads | Notes |
|---|---|---|
| `postgresql`, `mysql`, `sqlserver`, `sqlite` | Tables (SQLAlchemy) | MySQL/SQL Server need `ducta[mysql]` / `ducta[sqlserver]` |
| `databricks` | Unity Catalog tables | `ducta[databricks-sql]`; `host`, `http_path`, `catalog`; per-user tokens |
| `folder`, `s3`, `gcs`, `adls` | Folders as schemas; files and patterns (`ventas_*.csv`) as tables | `pyarrow.fs`; a monthly folder of CSVs becomes one dataset |

### Connector SDK

Every kind is a *connector type* (`ducta_ai.connect.connectors`): a kind, a label, its
capabilities and a function that opens it. A package adds one through the entry point
group `ducta_ai.connectors`; it cannot replace a built-in, and a broken one is skipped
with a warning. `ducta_ai.connect.sdk.check_conformance(type, sample_config)` checks that
it keeps CONNECT's rules: it only reads, names tables only from what the system lists,
limits previews, times out, and sends hosts through Ducta's
`ducta.gate.gateway.netguard`.

## Tests against a real PostgreSQL

`tests/connect/test_postgres.py` runs when these are set, and is skipped otherwise:

```bash
export DUCTA_TEST_PG_HOST=127.0.0.1 DUCTA_TEST_PG_PORT=5432 \
       DUCTA_TEST_PG_USER=ducta DUCTA_TEST_PG_PASSWORD=… DUCTA_TEST_PG_DB=shop
psql -h "$DUCTA_TEST_PG_HOST" -U ducta -d shop -v ON_ERROR_STOP=1 -f scripts/pg_fixture.sql  # once
pytest -m postgres tests/connect/test_postgres.py
```
