# Contributing to ducta-server

ducta-server is the web application on top of [Ducta](https://github.com/faustinolopezramos/ducta),
the engine. This guide is for people who change ducta-server itself. To use it, read the
[documentation](https://ducta-server.readthedocs.io) instead.

## 1. Set up

ducta-server accepts patch releases of one Ducta minor version (`~0.4.0`) and imports
Ducta only through its public API, `import ducta` (`tests/test_ducta_boundary.py`). When
the server needs something Ducta keeps internal, add it to Ducta's public API
(`ducta/__init__.py`) first.

To work on both at once, keep Ducta's checkout next to this one and install it editable:

```bash
pip install -e "../ducta[spark,mlops,delta]"
pip install -e . pytest pytest-cov mypy "ruff>=0.16,<0.17" types-PyYAML types-toml
(cd ui && npm ci)
```

`docker compose up --build` gives the same environment without installing anything on
your machine: `docker-compose.override.yml` mounts `src/` and `../ducta/src` and reloads on
save.

## 2. Check your change

```bash
pytest
ruff check src tests scripts && ruff format --check src tests scripts
mypy src/ducta_server
(cd ui && npx tsc -b && npm run test:run && npm run ui:quality && npm run lint && npm run build)
```

CI runs the same on Python 3.11 and 3.15 (`.github/workflows/ci.yml`), with a PostgreSQL
for `tests/connect/test_postgres.py` (`scripts/pg_fixture.sql` loads its data). To run
those tests on your machine, load the fixture into an empty database and set the
`DUCTA_TEST_PG_*` variables, as the
[data sources reference](https://github.com/faustinolopezramos/ducta-server/blob/main/docs/reference/connections.rst#tests-against-a-real-postgresql)
says; without them the tests are skipped.

## 3. Documentation

Every change ships documented wherever it is visible to users: the page in `docs/` that
describes the feature, `CHANGELOG.md` (one line per change), and the command's `--help`.
The site is Sphinx, with Ducta's theme; its colours are read from the web app's
`ui/src/theme/ducta-theme.css`. Build it as CI does, where a broken link fails the build:

```bash
pip install -r docs/requirements.txt
sphinx-build -W --keep-going docs docs/_build/html
```

Every page is reStructuredText (`.rst`). User pages (`docs/*.rst`) say what to do in the
web app; how it works, its limits and its API go in `docs/reference/`. Each page starts
with a title and one or two sentences on what it covers, and ends with a *See also*
section. A link to Ducta's documentation uses `:doc:`ducta:<page>`` (intersphinx).

The site is for the people who use ducta-server, not for those who change it: no page in
`docs/` explains modules, classes or internal design. That goes in
the `README.md` of a package
(`src/ducta_server/server/`, `src/ducta_server/ai/`, `ui/`) and each module's docstring.

## 4. Dependency updates

The same rules as Ducta's (its `CONTRIBUTING.md`, *Dependency updates*):

- `pip install ducta-server` takes the newest release inside each range in
  `pyproject.toml`. CI tests that on every change, and `.github/workflows/compat.yml`
  tests it every Monday too: red means a user is already broken. Its advisory legs try
  the releases past the caps and the next Python.
- Dependabot (`.github/dependabot.yml`) opens a PR when a release falls outside a range
  (Python packages) and one weekly PR for the web app's minor and patch releases.
- A cap (`<X`) needs a reason seen failing, written next to it. Lift it when the
  advisory leg is green.
- The ranges shared with Ducta (pandas, pyarrow, pyspark…) stay identical to Ducta's:
  `tests/test_shared_ranges.py` fails otherwise. Change them in both repositories together.
- There is no `poetry.lock` yet: there is no Ducta 0.4.0 on PyPI to lock against.

## 5. Security

Report vulnerabilities privately, as [SECURITY.md](https://github.com/faustinolopezramos/ducta-server/blob/main/SECURITY.md) describes; never in an
issue.

## 6. License

By contributing you agree that your work is licensed under the Apache License 2.0
([LICENSE](https://github.com/faustinolopezramos/ducta-server/blob/main/LICENSE)).
