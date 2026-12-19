Bring in your data
==================

**Data › Sources** brings a file or database tables into a project. Each one becomes a
dataset you can explore, build with and ask about. Ducta only reads: it never changes the
original.

.. list-table::
   :header-rows: 1

   * - You have
     - Use
   * - A CSV or Excel file
     - **Add source**, and drop the file
   * - A database: PostgreSQL, MySQL, SQL Server or SQLite
     - **Add source › Connect a database**
   * - Databricks, Amazon S3, Google Cloud Storage, Azure Data Lake, or a shared folder
     - **Data › Connections**, then **Use in this project**

Upload a file
-------------

1. **Add source**, then drop a CSV, TSV, TXT, XLSX or XLS file.
2. Check the preview: the sheet, whether the first row holds the column names and, for
   CSV, the separator, the decimal mark and the encoding. Ducta detects them; change what
   looks wrong.
3. Rows that cannot be read are listed with their line number. Fix the file, or import
   without them.
4. Name the source and import it. It becomes the dataset ``sources.<name>``.

An uploaded file is a copy. To use a newer version, add it as a new source; pipelines keep
reading the old one until you change them.

Import from a database
----------------------

1. **Add source › Connect a database**: type, server, port, database, user and password.
   The password is stored encrypted and never shown again.
2. Press **Test connection**, then **Save and choose tables**.
3. Pick the schema and the tables. For the table you select you see its first rows and the
   keys the database declares. **Explore a sample** profiles up to 10 000 rows before you
   import anything.
4. Import. Each table becomes ``sources.<name>.<table>``.

Keys declared by the database are the first thing **Find relationships** suggests, marked
*Declared by the database*. A person still confirms them.

Use one connection in several projects
--------------------------------------

A **connection** (**Data › Connections › Add connection**) is made once and used in any
project. Choose who can use it: only you, or the people you grant access to. Choose also
whose login it uses: one for everyone, or each person their own.

To read it from the open project, press **Use in this project**. You can limit it to
certain tables.

.. _connect-read-a-table-live:

Read a table live
~~~~~~~~~~~~~~~~~

On the page of a source that comes from a connection, **Read live at run time** makes
pipelines read its tables from the system itself in every run, instead of an imported copy. Use it for data that changes. If you remove the source from
the project, the datasets already written stay as they are.

pandas or Spark
---------------

Ducta runs pipelines on **pandas**, which is light and needs no Java, or on **Spark**, for
large data. After the first import, an empty project uses pandas if its data fits. The
Sources page says which engine the project uses and which one its data calls for, with the
reasons.

A project that already has pipelines is only advised: code written for one engine may not
work on the other, so switching is your decision (it needs ``config.write``). pandas is
advised when every dataset is a local CSV, JSON, Parquet or Excel file, no node reads a
database, and the data is under ``DUCTA_PANDAS_MAX_MB``.

A one-off import, or a pipeline that ingests
--------------------------------------------

A source brought in here is a copy made once, when you import it, from the web app. It
is the quickest way to start exploring. When the data must be read again on a schedule,
and each load must leave the same run certificate as the rest of the pipeline, read it
with a Ducta ingestion node instead (``kind: ingest`` in a pipeline, reading one of the
project's connections; see Ducta's configuration guide). Both use the same connections.

See also
--------

- :doc:`Data sources: reference </reference/connections>`: how it works, limits, settings and API.
- :doc:`Understand your data </understand>`: profile what you brought in.
