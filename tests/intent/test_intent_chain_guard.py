"""A chain with a stale compiled intent is refused before it starts.

Found by running an intent end to end on the batch demo (2026-11-20):

- a changed rule was proved and locked while the pipeline kept the old one;
- a protected chain wrote its upstream pipelines, then stopped at a stale intent;
- ``intent new`` named datasets missing from the catalog without a word.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from ducta_server.intent.guard import refuse_stale_chain
from tests.intent.intent_refresh_support import _change_rule

from .conftest import GOOD_CODE, write_code
from .test_intent_engine_core import _lock


def _context(project: Path) -> SimpleNamespace:
    return SimpleNamespace(_config_file_path=str(project / "ducta.yaml"))


def test_a_protected_chain_with_a_stale_intent_is_refused_before_its_first_step(project: Path):
    from ducta.core.errors import ConfigurationError

    write_code(project, GOOD_CODE)
    _lock(project)
    refuse_stale_chain(_context(project), ["etl", "daily_store_sales"], "prod")  # in sync
    _change_rule(project)
    with pytest.raises(ConfigurationError) as raised:
        refuse_stale_chain(_context(project), ["etl", "daily_store_sales"], "prod")
    assert "Nothing in the chain ran" in raised.value.message
    # Elsewhere the step's own check warns when it runs: nothing to refuse here.
    refuse_stale_chain(_context(project), ["etl", "daily_store_sales"], "dev")


def test_a_chain_without_compiled_intents_is_left_alone(project: Path):
    refuse_stale_chain(_context(project), ["etl"], "prod")


def test_a_run_the_platform_launches_is_checked_before_it_starts(project: Path):
    """Ducta no longer looks at intents: the server's dispatch must."""
    from ducta.core.errors import ConfigurationError

    from ducta_server.server.execution.runner import _dispatch_pipeline_type

    write_code(project, GOOD_CODE)
    _lock(project)
    _change_rule(project)
    ran: list = []
    spec = SimpleNamespace(
        pipeline_name="daily_store_sales", node_name=None, node_names=None, start_date=None,
        end_date=None, model_version=None, hyperparams=None, reuse_upstream=False,
        rerun_all=False, sanity_only=False, dry_run=False,
    )  # fmt: skip

    def engine(env: str) -> SimpleNamespace:
        return SimpleNamespace(
            settings=SimpleNamespace(env=env),
            run_pipeline_chain=lambda **kw: ran.append(env)
            or SimpleNamespace(outcome=lambda: None),
        )

    with pytest.raises(ConfigurationError):
        _dispatch_pipeline_type(engine("prod"), "batch", spec, _context(project))
    assert ran == []
    _dispatch_pipeline_type(engine("dev"), "batch", spec, _context(project))
    assert ran == ["dev"]
