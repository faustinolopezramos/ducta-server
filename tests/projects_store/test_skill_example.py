"""The example project Ducta ships with its skill: its code matches its nodes."""

from __future__ import annotations

from pathlib import Path

import ducta

from ducta_server.projects.store.draft_validation import code_problems
from ducta_server.projects.store.store import V2ProjectStore

SALES = (
    Path(ducta.__file__).parent / "console" / "skills" / "ducta" / "assets" / "examples" / "sales"
)


def test_the_example_projects_code_matches_its_nodes():
    assert [p.message for p in code_problems(V2ProjectStore.detect(SALES))] == []
