# Plan M — Move AI, API and UI from Ducta to ducta_ai

- Status: **done** (2026-11-27), approved the same day
- Scope: Ducta repository (`~/Desktop/ducta`) and this repository

## Inventory (measured 2026-11-27)

| What | Where in Ducta | Size |
|---|---|---|
| AI layer | `src/ducta/ai/` | 47 files, ~15.5k lines |
| Server | `server/src/ducta_server/` | ~29k lines |
| UI | `server/ui/` | 216 components, 144 test files |
| Tests | `tests/ai/` (43), `tests/server/` (109 test files), `tests/intent/` | |
| Ducta code importing `ducta.ai` | `core/executors/facade.py`, `core/certificate.py` (docstring), `console/parser.py`, `console/commands/{ai,agent,intent,config}_cmds.py`, `skills/__init__.py` (docstring) | |
| Ducta code referring to `ducta_server` | `console/ui.py`, `console/wrapper.py`, `core/execution_context.py`, `skills/ducta/scripts/check_env.py` | |
| Other Ducta tests touching them | `test_server_split.py`, `test_architecture.py`, `test_state.py`, 11 more | |

## Preconditions

- P1. Ducta's working tree is committed (it has uncommitted 0.4.0/trust work today).
  The move starts from a named commit; **the owner makes that commit**.
- P2. Both suites green before starting (baseline recorded with real numbers).

## Steps

Each step ends with the full test suites run and the real results reported.

**M1 — Ducta: model-free intents back to `ducta.intent`.**
Move `ai/intent/{spec,lock,render,verify,guard}.py` and the helpers they import
(`ai.errors` subset, `ai.store` subset, `ai.agents.runs` subset) to `ducta.intent`;
`facade.py` imports `ducta.intent.guard`; `test_architecture.py` updated
(`ALLOWED_ENGINE_TO_AI` disappears). `ducta.ai` keeps working through re-imports
for this step only.
*Accept:* Ducta suite green; `ducta intent status`, `ducta compile --stub/--verify`
on a demo project behave as before; `grep -r "ducta.ai" src/ducta/core` → 0.

**M2 — ducta_ai: bring the code in.**
Copy `ducta/ai` (minus what M1 moved) → `ducta_ai/ai`, `ducta_server` →
`ducta_ai/server`, `server/ui` → `ui/`, their tests. Rewrite imports with a
script (`ducta.ai` → `ducta_ai.ai`, `ducta_server` → `ducta_ai.server`), reviewed
as a diff. `pyproject.toml` (Poetry, like Ducta): `ducta` pinned (path dependency
during development), `httpx`, `anthropic`, `keyring`, server deps from
`server/pyproject.toml`. First commit message names the source Ducta commit.
*Accept:* ducta_ai suite green with the same pass count as these tests had in
Ducta; `ruff` and `mypy` clean at Ducta's settings; UI `npm test` and
`npm run build` green.

**M3 — ducta_ai: the CLI.**
Move `console/commands/ai_cmds.py`, `agent_cmds.py`, the model part of
`intent_cmds.py` (`compile` with a model, `intent new` drafting) and
`console/ui.py` into a `ducta-ai` console script.
*Accept:* `ducta-ai setup|new|fix|apply`, `ducta-ai architect|sentinel …`,
`ducta-ai compile <name>`, `ducta-ai ui` run on a demo project; `ducta-ai ui`
serves the UI (screenshot).

**M4 — ducta_ai: the internal-imports guard.**
A test lists every `from ducta.<internal> import …` ducta_ai uses (today ~100
lines over 15 modules) and fails on a new one.
*Accept:* the test passes and fails when a new internal import is added.

**M5 — Ducta: remove what moved.**
Delete `src/ducta/ai` (except what M1 moved), `server/`, the CLI commands and
parser entries, the `ai` extra, the server docs and AI docs pages; replace
`ducta ui`/`ducta ai` with a one-line message naming `pip install ducta-ai`;
CHANGELOG upgrade notes; README and Sphinx updated.
*Accept:* Ducta suite green; `grep -rE "ducta\.ai|ducta_server" src/ docs/` → only
the upgrade-note mentions; `make html` without warnings; `ducta start` on the
demo projects unchanged; `ducta certify verify` on an existing certificate
unchanged; `tests/test_public_api.py` unchanged (no public name lost).

**M6 — CI and docs for ducta_ai.**
GitHub Actions (tests + lint + UI build), docs index with the ADRs.
*Accept:* workflow green on a push the owner makes.

## Risks

| Risk | Mitigation |
|---|---|
| ducta_ai depends on ~100 internal Ducta imports | exact pin + M4 guard; promote or remove over time |
| Uncommitted work in Ducta gets mixed with the move | P1: owner commits first; the move is its own commits |
| `console/parser.py` (1.5k+ lines) wires AI commands throughout | M3 + M5 done together for the CLI part, reviewed as one diff |
| Breaking CLI change for Ducta users | alpha; upgrade notes; stub commands that print where they went |
| UI build output (`ui_dist`) shipped inside the server package | rebuilt in M2 from source, never copied |
| Git history of moved files stays in Ducta | source commit named in ducta_ai's first commit; `git filter-repo` optional |
| Size (~45k Python lines + UI + ~170 test files) | mechanical moves, scripted rewrites, one step at a time |

## Not in this plan

Anything new (query engine, CONNECT, UNDERSTAND, analyst UX). Those are F1+.

## Outcome (2026-11-27)

Deviations from the steps above:

- M1: `ducta_command` went to `ducta.runs.cli_command`, not `console/wrapper.py`
  (the engine may not import the CLI).
- M2: `ducta` is pinned with `ducta = "0.4.0"` instead of a Poetry path dependency:
  pip turned the path dependency into a non-editable copy of Ducta, and it would
  have put a local path into the wheel's metadata. Ducta gained `py.typed`.
- M3: the CLI is flat (`ducta-ai setup`, not `ducta-ai ai setup`).
- M5: Ducta tests that exercised server code moved to `tests/engine/` here; Ducta's
  docs keep a copy of the palette (`docs/_theme/`); `deployment_guide.rst`,
  `server_api.rst`, `ai.rst` and the FastAPI tutorial moved here, and Ducta got a
  short CLI deployment page.
- M6: Docker images were not built (the Docker daemon was not running), and the CI
  workflow has not run (nothing pushed yet).
