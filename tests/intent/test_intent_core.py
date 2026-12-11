"""Intents without Spark or a model: the format, the files Ducta writes, the lock, the guard."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from ducta_server.intent.guard import check_before_run
from ducta_server.intent.lock import (
    CODE_EDITED,
    IN_SYNC,
    INTENT_CHANGED,
    NOT_COMPILED,
    SOURCE_CHANGED,
    build_lock,
    intent_state,
    read_lock,
    write_lock,
)
from ducta_server.intent.render import (
    all_checks,
    compile_time_checks,
    derived_checks,
    owned_files,
    render,
    stub_module,
    with_header,
)
from ducta_server.intent.spec import list_intents, load_intent, parse_intent, project_problems
from ducta_server.intent.verify import VerifyResult, match_rows, normalize

from .conftest import GOOD_CODE, INTENT, write_code

# ── the format ──────────────────────────────────────────────────────────────


# ── the files Ducta writes ──────────────────────────────────────────────────


# ── the lock and the state ──────────────────────────────────────────────────


# ── the run guard and the certificate ───────────────────────────────────────


# ── comparing rows ──────────────────────────────────────────────────────────


# ── review 2026-11-20 ───────────────────────────────────────────────────────


# ── an intent owns its files ────────────────────────────────────────────────


def test_fix_extend_and_quality_send_an_intent_pipeline_back_to_its_intent(project: Path):
    from ducta_server.ai.builder import fix_scope
    from ducta_server.ai.errors import AIConfigError
    from ducta_server.ai.extend import extend_scope
    from ducta_server.ai.proposals import propose_quality

    write_code(project, GOOD_CODE)
    for call in (
        lambda: fix_scope(project, "daily_store_sales"),
        lambda: extend_scope(project, "daily_store_sales"),
        lambda: propose_quality(project, "daily_store_sales", "daily_store_sales", None),
    ):
        with pytest.raises(AIConfigError, match="ducta-server compile daily_store_sales"):
            call()
    assert fix_scope(project, "etl").pipeline == "etl"  # other pipelines as before


def test_no_other_draft_may_write_an_intent_file(project: Path):
    from ducta_server.ai.apply import unwritable as _unwritable
    from ducta_server.ai.drafts import Draft

    write_code(project, GOOD_CODE)
    draft = Draft(
        id="20261120-000000-abcdef",
        request="r",
        provider="p",
        model="m",
        created_at="",
        ok=True,
        files={"pipelines/daily_store_sales.py": "x = 1\n"},
        base={"pipelines/daily_store_sales.py": "sha"},
        problems=[],
        kind="architect",
    )
    why = _unwritable(project, draft)
    assert why and "compiled from intents/daily_store_sales.intent.yaml" in why[0]


def test_docs_proposals_leave_intent_pipelines_out(project: Path):
    from ducta_server.ai.proposals import docs_facts

    write_code(project, GOOD_CODE)
    facts = docs_facts(project, columns=False)
    assert "daily_store_sales" not in facts.pipeline_files
    assert "etl" in facts.pipeline_files
