"""The name patterns of the AI layer and the server refuse a trailing newline, like
Ducta's own (moved here from Ducta's tests/console/test_name_validators.py)."""

from __future__ import annotations

import importlib

import pytest


@pytest.mark.parametrize(
    "module, name, good",
    [
        ("ducta_server.server.utils.validators", "_PROJECT_NAME_RE", "my_project"),
        ("ducta_server.server.utils.validators", "_ENV_NAME_RE", "dev-1"),
        ("ducta_server.server.routes.nodes", "_NODE_NAME_RE", "clean.orders"),
        ("ducta_server.server.routes.nodes", "_PY_IDENTIFIER_RE", "clean_orders"),
        ("ducta_server.ai.drafts", "DRAFT_ID", "abc-123"),
        ("ducta_server.server.routes.ai", "_JOB_ID", "0123456789ab"),
    ],
)
def test_the_name_patterns_refuse_a_trailing_newline(module, name, good):
    pattern = getattr(importlib.import_module(module), name)
    assert pattern.match(good)
    assert pattern.match(good + "\n") is None
