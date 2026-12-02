"""ducta_ai's contract with Ducta, its engine.

ducta_ai reaches Ducta in three ways only: Ducta's public API (``ducta`` and the modules
it exports from), the utilities ``ducta.fsio``/``locking``/``redaction``, and its
engine-side folders (``engine/``, the adapter, and ``projects/``, ``intent/``, ``data/``,
``trust/``, ``connect/``), the only places that may import Ducta's internal modules.

* an internal module imported anywhere else fails here. Go through the adapter, or make
  the module public in Ducta (documented, tested there);
* ``tests/ducta_internal_imports.txt`` lists the known exceptions: it only shrinks;
* no private name (``_x``) of Ducta is imported at all.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Dict, Iterator, Set, Tuple

import ducta

from ducta_ai.engine import UTILITIES

SRC = Path(__file__).resolve().parents[1] / "src" / "ducta_ai"
#: The folders that may import Ducta's internal modules: the engine adapter, and the code
#: that came out of Ducta's tree and works on its internals.
ENGINE_SIDE = tuple(
    f"ducta_ai/{name}/" for name in ("engine", "projects", "intent", "data", "trust", "connect")
)
ALLOWLIST = Path(__file__).resolve().parent / "ducta_internal_imports.txt"

#: Ducta's public API: the package itself and the modules ``ducta.__init__`` exports
#: from, with the utilities.
PUBLIC: Set[str] = {"ducta", *ducta._PUBLIC_API.values(), *UTILITIES}


def _imports() -> Iterator[Tuple[str, str, str]]:
    """``(file, module, name)`` for every import of a ``ducta.*`` module, lazy ones too."""
    for path in sorted(SRC.rglob("*.py")):
        rel = str(path.relative_to(SRC.parent))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and not node.level and node.module:
                if node.module == "ducta" or node.module.startswith("ducta."):
                    for alias in node.names:
                        yield rel, node.module, alias.name
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "ducta" or alias.name.startswith("ducta."):
                        yield rel, alias.name, ""


def _internal() -> Dict[str, Set[str]]:
    used: Dict[str, Set[str]] = {}
    for file, module, _ in _imports():
        if module not in PUBLIC and not file.startswith(ENGINE_SIDE):
            used.setdefault(module, set()).add(file)
    return used


def _allowed() -> Set[str]:
    lines = ALLOWLIST.read_text(encoding="utf-8").splitlines()
    return {line.strip() for line in lines if line.strip() and not line.startswith("#")}


def test_the_scan_sees_the_imports():
    # Guards the guard: a scan that found nothing would pass every rule below.
    assert any(module.startswith("ducta.") for _, module, _ in _imports())


def test_no_new_internal_module_of_ducta_is_imported():
    new = {m: sorted(files) for m, files in _internal().items() if m not in _allowed()}
    assert not new, (
        "ducta_ai imports Ducta internals not in tests/ducta_internal_imports.txt "
        f"(use Ducta's public API instead): {new}"
    )


def test_the_list_of_internal_imports_only_shrinks():
    stale = sorted(_allowed() - set(_internal()))
    assert not stale, f"no longer imported: remove from ducta_internal_imports.txt: {stale}"


def test_nothing_imports_what_moved_out_of_ducta():
    # `ducta.ai` and `ducta_server` are this package now (ducta_ai.ai, ducta_ai.server).
    moved = sorted(
        f"{file}: {module}"
        for file, module, _ in _imports()
        if module == "ducta.ai" or module.startswith(("ducta.ai.", "ducta.api"))
    )
    servers = []
    for path in sorted(SRC.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = (
                [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""]
                if isinstance(node, ast.ImportFrom) and not node.level
                else []
            )
            servers += [
                f"{path.relative_to(SRC.parent)}: {n}"
                for n in names
                if n.split(".")[0] == "ducta_server"
            ]
    assert not moved and not servers, "\n".join(moved + servers)


def test_no_private_name_of_ducta_is_imported():
    private = sorted(
        f"{file}: {module}.{name}"
        for file, module, name in _imports()
        if name.startswith("_") and not name.startswith("__")
    )
    assert not private, "\n".join(private)
