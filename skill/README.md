# AI-assistant material for ducta_server

Moved from Ducta's agent skill on 2026-11-27, with the commands it describes:

* `references/ai-builder.md`, `references/agents.md`, `references/server-and-ui.md`
  — the pages of Ducta's skill about `ducta-server` (drafting with a model, Architect
  and Sentinel, the web app and its API);
* `agents/ducta-architect.md`, `agents/ducta-sentinel.md` — Claude Code subagent
  definitions for Ducta's agents.

Ducta's own skill (`ducta skill install`) covers the engine and its CLI. ducta_server
has no installer for these files yet: copy the agents to `.claude/agents/` by hand.
