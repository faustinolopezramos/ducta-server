"""ducta_server's contract with Ducta, its engine.

ducta_server is a separate project, the platform; Ducta is the engine. ducta_server
installs ``ducta`` like any other dependency and reaches it through one door: its public
API, the names ``ducta.__all__`` advertises (``from ducta import X``), which Ducta keeps
stable within a minor release (its ``tests/public_api.txt``).

Here:

* any other use of Ducta from ``src/`` fails, wherever it is: a deeper module
  (``ducta.core…``), a name ``ducta`` does not advertise, or a ``("ducta.x", "name")``
  pair of a lazy table, which the adapter resolves by name;
* the tests may also reach the internals listed in ``tests/ducta_test_internals.txt``
  (fixtures, and answers that must match Ducta's CLI); that list only shrinks;
* no private name (``_x``) of Ducta is imported by ``src/``.

When ducta_server needs something Ducta keeps internal, it is added to Ducta's public API
first (``ducta/__init__.py``, tested there).
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Iterator, List, Set, Tuple

import ducta

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "ducta_server"
TESTS = ROOT / "tests"
TEST_INTERNALS = TESTS / "ducta_test_internals.txt"

_DUCTA_MODULE = re.compile(r"ducta(\.\w+)*")


def _is_ducta(module: str) -> bool:
    return module == "ducta" or module.startswith("ducta.")


def _uses(folder: Path) -> Iterator[Tuple[str, int, str, str]]:
    """``(file, line, module, name)`` for every use of a Ducta module: ``from m import n``
    (``name`` is ``n``), ``import m`` (``name`` is ``""``), and a lazy table's
    ``("m", "n")`` / ``("m", None)`` pairs (``name`` ``"n"`` / ``""``), lazy imports too."""
    for path in sorted(folder.rglob("*.py")):
        rel = str(path.relative_to(ROOT))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and not node.level and node.module:
                if _is_ducta(node.module):
                    for alias in node.names:
                        yield rel, node.lineno, node.module, alias.name
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if _is_ducta(alias.name):
                        yield rel, node.lineno, alias.name, ""
            elif isinstance(node, ast.Tuple) and len(node.elts) == 2:
                first, second = node.elts
                if (
                    isinstance(first, ast.Constant)
                    and isinstance(first.value, str)
                    and _DUCTA_MODULE.fullmatch(first.value)
                    and isinstance(second, ast.Constant)
                    and (second.value is None or isinstance(second.value, str))
                ):
                    yield rel, node.lineno, first.value, second.value or ""


def _allowed(module: str, name: str) -> bool:
    """Through the one door: ``import ducta``, or a name ``ducta`` advertises."""
    return module == "ducta" and (name == "" or name in ducta.__all__)


def _listed() -> Set[str]:
    lines = TEST_INTERNALS.read_text(encoding="utf-8").splitlines()
    return {line.strip() for line in lines if line.strip() and not line.startswith("#")}


def _spelled(module: str, name: str) -> str:
    return f"{module}.{name}" if name else module


def test_the_scan_sees_the_imports():
    # Guards the guard: a scan that found nothing would pass every rule below.
    names = {name for _, _, module, name in _uses(SRC) if module == "ducta"}
    assert {"find_project_root", "PipelineExecutor"} <= names


def test_ducta_server_reaches_ducta_only_through_its_public_api():
    outside: List[str] = [
        f"{file}:{line}: {_spelled(module, name)}"
        for file, line, module, name in _uses(SRC)
        if not _allowed(module, name)
    ]
    assert not outside, (
        "ducta_server uses Ducta outside its public API (add what is missing to "
        "ducta/__init__.py, in Ducta):\n" + "\n".join(outside)
    )


def test_tests_reach_only_the_listed_internals():
    unlisted = sorted(
        {
            f"{file}:{line}: {_spelled(module, name)}"
            for file, line, module, name in _uses(TESTS)
            if not _allowed(module, name) and _spelled(module, name) not in _listed()
        }
    )
    assert not unlisted, (
        "tests import Ducta internals not in tests/ducta_test_internals.txt (use "
        "Ducta's public API instead):\n" + "\n".join(unlisted)
    )


def test_the_list_of_test_internals_only_shrinks():
    used = {_spelled(module, name) for _, _, module, name in _uses(TESTS)}
    stale = sorted(_listed() - used)
    assert not stale, f"no longer used: remove from ducta_test_internals.txt: {stale}"


def test_nothing_imports_what_moved_out_of_ducta():
    # `ducta.ai` and `ducta.api` are this package now (ducta_server.ai, ducta_server.server).
    moved = sorted(
        f"{file}: {module}"
        for folder in (SRC, TESTS)
        for file, _, module, _ in _uses(folder)
        if module == "ducta.ai" or module.startswith(("ducta.ai.", "ducta.api"))
    )
    assert not moved, "\n".join(moved)


def test_no_private_name_of_ducta_is_imported():
    private = sorted(
        f"{file}: {module}.{name}"
        for file, _, module, name in _uses(SRC)
        if name.startswith("_") and not name.startswith("__")
    )
    assert not private, "\n".join(private)
