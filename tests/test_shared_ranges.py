"""ducta_server and Ducta declare some of the same dependencies (pandas, pyarrow, pyspark…).

pip installs a version both accept, so when Ducta widens a range (a new major, a new
Python) and ducta_server does not, ducta_server silently keeps users on the old one, or
cannot be installed at all. This test reads Ducta's ranges from the installed package's
metadata (what pip sees) and ducta_server's from pyproject.toml, for every Python
ducta_server supports, and fails when they drift apart.

The rule, per shared package and Python version:
- the upper bound (the cap) is the same, unless ``NARROWER`` says why it is not;
- the lower bound is never below Ducta's (a higher one is a deliberate pin).
"""

from __future__ import annotations

import importlib.metadata as md
import re
import tomllib
from pathlib import Path

import pytest
from packaging.markers import Marker
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.version import Version

REPO = Path(__file__).resolve().parents[1]

#: Shared packages whose cap ducta_server keeps below Ducta's on purpose, with the reason.
NARROWER = {
    "pymysql": "ducta_server caps database drivers at their next major; Ducta leaves them open",
    "pymssql": "ducta_server caps database drivers at their next major; Ducta leaves them open",
}


def _name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _poetry() -> dict:
    return tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["poetry"]


def _pythons() -> list[str]:
    prefix = "Programming Language :: Python :: "
    return [
        c[len(prefix) :]
        for c in _poetry()["classifiers"]
        if re.fullmatch(r"3\.\d+", c[len(prefix) :])
    ]


def _from_poetry(spec: str) -> SpecifierSet:
    """Poetry's ``^`` and ``~`` as PEP 440 (the only forms pyproject.toml uses)."""
    spec = spec.strip()
    if spec[0] in "^~":
        parts = [int(p) for p in spec[1:].split(".")]
        parts += [0] * (3 - len(parts))
        if spec[0] == "~" or parts[0] == 0:
            upper = f"{parts[0]}.{parts[1] + 1}.0"
        else:
            upper = f"{parts[0] + 1}.0.0"
        return SpecifierSet(f">={spec[1:]},<{upper}")
    return SpecifierSet(spec)


def _server_range(entry, python: str) -> SpecifierSet | None:
    for item in entry if isinstance(entry, list) else [entry]:
        if isinstance(item, str):
            return _from_poetry(item)
        if "python" not in item or Version(python) in _from_poetry(item["python"]):
            return _from_poetry(item["version"])
    return None


def _ducta_range(name: str, python: str) -> SpecifierSet | None:
    extras = [""] + (md.metadata("ducta").get_all("Provides-Extra") or [])
    found = None
    for line in md.requires("ducta") or []:
        req = Requirement(line)
        if _name(req.name) != name:
            continue
        marker: Marker | None = req.marker
        if marker is None or any(
            marker.evaluate(
                {"python_version": python, "python_full_version": f"{python}.0", "extra": e}
            )
            for e in extras
        ):
            found = req.specifier
    return found


def _bound(spec: SpecifierSet, operators: tuple[str, ...]) -> Version | None:
    found = [Version(s.version) for s in spec if s.operator in operators]
    return min(found) if found else None


def _shared() -> list[str]:
    ducta = {_name(Requirement(line).name) for line in md.requires("ducta") or []}
    return sorted(_name(n) for n in _poetry()["dependencies"] if _name(n) in ducta)


def _cases():
    entries = {_name(k): v for k, v in _poetry()["dependencies"].items()}
    for name in _shared():
        for python in _pythons():
            yield pytest.param(name, python, entries[name], id=f"{name}-py{python}")


def test_there_are_shared_packages_to_check():
    assert {"pandas", "pyarrow", "pyspark"} <= set(_shared())


@pytest.mark.parametrize(("name", "python", "entry"), list(_cases()))
def test_the_shared_range_matches_ductas(name, python, entry):
    ours, theirs = _server_range(entry, python), _ducta_range(name, python)
    if ours is None or theirs is None:
        pytest.skip(f"{name} is not installed on Python {python} by one of the two")

    our_cap, their_cap = _bound(ours, ("<", "<=")), _bound(theirs, ("<", "<="))
    if name in NARROWER:
        assert our_cap is not None and (their_cap is None or our_cap <= their_cap), (name, python)
    else:
        assert our_cap == their_cap, (
            f"{name} on Python {python}: ducta_server caps it at {ours}, Ducta at {theirs}. "
            "Use Ducta's range in pyproject.toml, or add the package to NARROWER with the reason."
        )

    our_floor, their_floor = _bound(ours, (">=", ">")), _bound(theirs, (">=", ">"))
    if their_floor is not None:
        assert our_floor is not None and our_floor >= their_floor, (
            f"{name} on Python {python}: ducta_server accepts {ours}, below Ducta's {theirs}"
        )
