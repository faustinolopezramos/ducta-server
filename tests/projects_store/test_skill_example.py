"""The example project Ducta ships with its skill: its code matches its nodes."""

from __future__ import annotations

from pathlib import Path

import ducta

from ducta_server.projects.store.draft_validation import preflight_problems
from ducta_server.projects.store.store import V2ProjectStore

SALES = (
    Path(ducta.__file__).parent / "console" / "skills" / "ducta" / "assets" / "examples" / "sales"
)


def test_the_example_projects_code_matches_its_nodes():
    problems = preflight_problems(V2ProjectStore.detect(SALES))
    assert [
        p.message for p in problems if p.code == "function_not_found" or "parameter" in p.code
    ] == []
