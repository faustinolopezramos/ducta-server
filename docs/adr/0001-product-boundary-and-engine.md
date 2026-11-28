# ADR 0001 — Product boundary: ducta_ai on top of Ducta

- Status: **accepted and implemented** (2026-11-27)
- Deciders: project owner

## Context

Ducta is a data-pipeline framework: configuration, DAG execution, quality checks,
run certificates, streaming and MLOps. Over 2026 it also grew an AI pipeline
builder (`ducta.ai`, ~15.5k lines) and a web server with its UI
(`ducta-server`, ~29k lines of Python plus a React app), shipped from the same
repository.

The goal now is a different product: an AI-assisted business intelligence
platform for people who know their business but not Python, SQL or Spark
(CONNECT, UNDERSTAND, AI ANALYST, ENGINE, INSIGHTS, TRUST). It must not turn
Ducta into something it is not, and it must not duplicate code.

An audit of Ducta (2026-11-27, read-only) found:

- `ducta.ai` is used by Ducta's own core in one place only: the intent guard
  (`core/executors/facade.py` → `ducta.ai.intent.guard`), and the certificate
  reads what that guard sets. The guard and the rest of the intent machinery
  that runs without a model (`spec`, `lock`, `render`, `verify`, `guard`) use no
  provider; only `intent/compile.py` and `intent/draft.py` call a model.
- `ducta.console` imports `ducta.ai` for the `ducta ai`, `ducta agent`,
  `ducta intent`/`ducta compile` and `ducta config` commands, and starts
  `ducta_server` for `ducta ui` / `ducta server`.
- `ducta_server` imports Ducta in ~100 distinct `from ducta.… import` lines,
  most of them **not** Ducta's public API: `ducta.ai` (91 lines),
  `project_store` (49), `setting` (40), `core` (34), `runs` (33), `mlrun` (11),
  `console` (10), `stream` (8), `check` (5) and a few utilities.

## Decision

1. **ducta_ai is a separate product and repository** (Apache-2.0) that uses Ducta
   as its pipeline execution engine. Ducta stays a pipeline framework and never
   imports ducta_ai.

2. **What moves from Ducta to ducta_ai** (no copy is left behind in Ducta):

   | From Ducta | To ducta_ai |
   |---|---|
   | `src/ducta/ai/` (all of it **except** the model-free intent parts, see 3) | `ducta_ai.ai` |
   | `server/src/ducta_server/` (API, WebSockets, execution manager, auth) | `ducta_ai.server` |
   | `server/ui/` (React app) | `ui/` |
   | CLI `ducta ai …` (with its `architect`/`sentinel` agents), `ducta ui` / `ducta server …`, the model step of `ducta compile` | CLI `ducta-ai …`, flat: `ducta-ai setup`, `ducta-ai new`, `ducta-ai architect …`, `ducta-ai compile`, `ducta-ai ui`, `ducta-ai server start\|user` |
   | `tests/ai/`, `tests/server/`, the model parts of `tests/intent/` | `tests/` of ducta_ai |
   | Docs: `ai.rst`, `server_api.rst`, AI/server parts of `deployment_guide`, `installation`, `cli_usage`, `quick_reference`, `configuration` | ducta_ai docs |
   | Extra `ducta[ai]` (`httpx`, `anthropic`, `keyring`) | ducta_ai dependencies |

3. **What stays in Ducta**: everything else, plus the model-free half of intents,
   moved back to its own package `ducta.intent` (`spec`, `lock`, `render`,
   `verify`, `guard`; `atomic_write_text` now from `ducta.fsio`, `ducta_command`
   moved to `ducta.runs.cli_command`, and `refuse_owned_pipeline`, used only by the
   AI tools, went with them to `ducta_ai.ai.intent.owned`). Reason: the run guard and the certificate's
   `compiled_from` block are engine guarantees — a stale lock must stop a run
   whether or not ducta_ai is installed. `ducta intent new|status`,
   `ducta compile --verify|--stub` stay; compiling with a model becomes
   `ducta-ai compile`. `ducta.redaction`, `project_store` (including
   `draft_validation`), `runs`, `check`, `core`, `setting`, `gate`, `stream`,
   `mlrun` and the Claude Code skill (`ducta.skills`) stay.

4. **AI providers live in ducta_ai only.** This supersedes the earlier option
   "make Ducta's provider layer public": with `ducta.ai` moved, Ducta has no
   LLM code at all, and there is still exactly one provider layer. Gemini is
   added there (an OpenAI-compatible preset first, a native protocol only if
   needed). The core of ducta_ai depends on the `LLMProvider` protocol, never on
   one vendor.

5. **Dependency contract.** ducta_ai should import only Ducta's public API.
   That is not true on day one (see Context). Transitional rule:
   - ducta_ai pins an exact Ducta version (`ducta = "0.4.0"`); Ducta ships
     `py.typed`, so ducta_ai is type-checked against it;
   - a test in ducta_ai lists every allowed import of a Ducta internal module and
     fails on any new one;
   - each listed import is later either promoted to Ducta's public API
     (documented, covered by `tests/test_public_api.py` in Ducta) or removed.

6. **Package layout of ducta_ai** (justified, not speculative):
   - `ducta_ai/ai` — the moved `ducta.ai`: providers, drafts, agents, and later the AI ANALYST.
   - `ducta_ai/server` — the moved `ducta_server`: API, auth, execution, later INSIGHTS endpoints.
   - `ui/` — the moved React app; later the analyst experience.
   - New packages for CONNECT / UNDERSTAND / query engine are created only in the
     phase that needs them, each with its own ADR or plan section.

## Consequences

- **Breaking for Ducta users** (alpha; documented in Ducta's CHANGELOG upgrade
  notes): `ducta ai`, `ducta agent`, `ducta ui`, `ducta server` and the
  `ai` extra leave Ducta; `pip install ducta-ai` brings them back. The public
  Python API of Ducta (`ducta.__init__._PUBLIC_API`) does not lose any name.
- Ducta 0.4.0 (unreleased) changes scope: intents and their guard ship in
  Ducta; drafting and compiling with a model ship in ducta_ai.
- `ducta-server` as a distribution is retired in favour of `ducta-ai`.
- Git history of the moved code stays in Ducta's repository; the first commit
  of ducta_ai names the Ducta commit it was taken from (no `git filter-repo`
  available on this machine; it can be installed if keeping history in
  ducta_ai matters).
- Temporary coupling to Ducta internals (point 5) is the main technical debt this
  decision creates, and it is made visible by a test rather than hidden.

## Alternatives considered

- **Keep AI and server in Ducta, ducta_ai on top**: no move, but Ducta keeps a
  web platform and LLM code it does not need, against its scope.
- **Copy instead of move**: fastest, but duplicates ~45k lines — rejected.
- **Make Ducta's provider layer public** (option 2a of 2026-11-27): superseded by
  point 4 once the whole AI layer moves.

## Implementation notes (2026-11-27)

- Released inside Ducta 0.4.0 (not yet tagged): Ducta 0.4.0 never ships the AI
  layer or the server. `ducta ai`, `ducta ui` and `ducta server` remain as stubs
  that print the `ducta-ai` command to run and exit 5.
- Git history of the moved code stays in Ducta's repository; ducta_ai's first
  commit names the Ducta commit it was taken from.
- At the move, ducta_ai imported 73 internal Ducta modules
  (`tests/ducta_internal_imports.txt`).
- Not moved, on purpose: the `ai:` and `sentinel:` blocks of `ducta.yaml` stay in
  Ducta's schema (part of the project format Ducta validates; ducta-ai reads them),
  and `ruamel.yaml` stays an optional dependency of Ducta (`project_store.store`).
- Duplicated, on purpose: the brand palette (`docs/_theme/ducta-theme.css` in Ducta,
  a copy of `ui/src/theme/ducta-theme.css`), which Ducta's documentation reads its
  colours from; and a few test fixtures (`tests/intent/conftest.py`,
  `tests/engine/integration/conftest.py`).
