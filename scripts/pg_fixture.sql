-- The database tests/connect/test_postgres.py expects (see docs/reference/connections.rst):
-- schema ventas with table pedidos (1200 rows) and view grandes; public.vacia, empty.
-- Run as the owner of an empty database:  psql -v ON_ERROR_STOP=1 -f scripts/pg_fixture.sql
CREATE SCHEMA ventas;

CREATE TABLE ventas.pedidos (
    id      integer PRIMARY KEY,
    cliente text NOT NULL,
    monto   numeric(10, 2) NOT NULL,
    fecha   date NOT NULL,
    creado  timestamp NOT NULL,
    activo  boolean NOT NULL
);

INSERT INTO ventas.pedidos
SELECT i,
       'cliente ' || (i % 37),
       round((i * 7.31)::numeric % 900, 2),
       DATE '2026-01-01' + (i % 300),
       TIMESTAMP '2026-01-01 08:00' + (i || ' minutes')::interval,
       i % 5 <> 0
FROM generate_series(1, 1200) AS i;

CREATE VIEW ventas.grandes AS SELECT * FROM ventas.pedidos WHERE monto > 500;

CREATE TABLE public.vacia (id integer, nota text);
