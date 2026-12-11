"""ducta_server.engine: the API a platform builds on, one module per moment of a project's
life (edit, compile, run, audit). Every name resolves, lazily, to Ducta's own object."""

from __future__ import annotations

import ast
import importlib
import subprocess
import sys
from pathlib import Path

import pytest

import ducta_server.engine as lifecycle

SRC = Path(__file__).resolve().parents[1] / "src" / "ducta_server" / "engine"


@pytest.mark.parametrize("moment", lifecycle.MOMENTS)
def test_every_name_resolves_and_is_what_the_type_checker_sees(moment):
    module = importlib.import_module(f"ducta_server.engine.{moment}")
    assert sorted(module.__all__) == sorted(module._LAZY)
    for name in module.__all__:
        assert getattr(module, name) is not None
    tree = ast.parse((SRC / f"{moment}.py").read_text())
    guarded = next(n for n in tree.body if isinstance(n, ast.If))
    seen = {a.asname or a.name for imp in guarded.body for a in imp.names}
    assert seen == set(module.__all__)


def test_no_name_is_given_twice():
    names = [
        n
        for m in lifecycle.MOMENTS
        for n in importlib.import_module(f"ducta_server.engine.{m}").__all__
    ]
    assert len(names) == len(set(names))


def test_importing_the_life_cycle_loads_neither_spark_nor_its_names():
    code = (
        "import sys, ducta_server.engine.edit, ducta_server.engine.compile, ducta_server.engine.run, "
        "ducta_server.engine.audit; print('pyspark' in sys.modules, 'ducta.core.scratch' in sys.modules)"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.split() == ["False", "False"]


def test_a_name_the_adapter_does_not_give_is_an_error():
    with pytest.raises(AttributeError):
        importlib.import_module("ducta_server.engine.edit").not_a_name  # noqa: B018
