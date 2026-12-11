"""Guards on what the AI layer reads and accepts.

The 2026-10-20 review of ``ducta_server.ai`` and the skill: an extension cannot rebind what
a module already has; a credential is seen inside a connection string, a key or a token;
a broken connection is an ``AIError``; ``new`` and ``fix`` code gets the review an
extension's gets; the scanners stay linear on long text.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import ducta
import pytest

from ducta_server.ai.agents.architect.blueprint import PipelineSpec
from ducta_server.ai.agents.architect.build import module_problems
from ducta_server.ai.config import AIConfig
from ducta_server.ai.errors import AIConfigError
from ducta_server.ai.explain import _code_around

sys.path.insert(0, str(Path(__file__).parent))


def test_architect_refuses_a_required_keyword_only_parameter():
    from ducta_server.ai.agents.architect.blueprint import NodeSpec

    pipe = PipelineSpec(
        name="silver.x",
        nodes={"n": NodeSpec(name="n", inputs={"orders": "bronze.a.b"}, outputs=["silver.a.c"])},
    )
    ok = "def n(orders, **kwargs):\n    return orders\n"
    bad = "def n(orders, *, mode, **kwargs):\n    return orders\n"
    assert module_problems(ok, "src/x.py", pipe) == []
    assert any("also requires mode" in p for p in module_problems(bad, "src/x.py", pipe))


@pytest.mark.parametrize(
    "changes",
    [{"max_attempts": 500}, {"timeout_seconds": 1e9}, {"context_tokens": 10**12}],
)
def test_absurd_limits_are_an_error(changes):
    with pytest.raises(AIConfigError):
        AIConfig(
            provider="ollama", model="m", base_url="http://localhost:1/v1", **changes
        ).validate()


def test_an_explanation_never_reads_a_file_that_is_not_python(tmp_path):
    (tmp_path / ".env").write_text("DB_PASSWORD=Hunter2xx\n")
    (tmp_path / "m.py").write_text("x = 1\nraise ValueError\n")
    assert _code_around(tmp_path, {"file": ".env", "line": 1}, remote=True) == ""
    assert "raise ValueError" in _code_around(tmp_path, {"file": "m.py", "line": 2}, remote=True)
