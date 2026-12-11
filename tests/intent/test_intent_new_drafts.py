"""`ducta-server new` drafts an intent; a draft of the old `new` kind is refused.

AI adoption review (2026-11-26): what a streaming intent promises, where its code goes,
how its proof fails, and the end of the old ``ai new`` drafts.
"""

from __future__ import annotations

import pytest

from .conftest import make_project


def test_a_draft_of_the_old_new_kind_is_refused_and_says_why(tmp_path):
    from ducta_server.ai.drafts import Draft
    from ducta_server.ai.errors import AIConfigError
    from ducta_server.ai.revise import revise

    make_project(tmp_path)
    old = Draft(
        id="d1",
        request="totals",
        provider="ollama",
        model="m",
        created_at="2026-10-01T00:00:00Z",
        ok=True,
        files={},
        base={},
        problems=[],
        kind="new",
    )
    with pytest.raises(
        AIConfigError, match=r"'new' is not a kind of draft.*generate the draft again"
    ):
        revise(tmp_path, old, "rename it", provider=None)  # type: ignore[arg-type]


def test_the_builder_has_no_new_pipeline_entry_point_any_more():
    import ducta_server.ai.builder as builder

    assert not hasattr(builder, "generate")
    assert not hasattr(builder, "SYSTEM_PROMPT")
