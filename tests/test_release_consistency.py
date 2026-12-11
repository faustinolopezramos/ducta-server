"""One version for ducta_server's two halves: the Python package and the web app it ships."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _poetry() -> dict:
    return tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["poetry"]


def test_the_package_and_the_web_app_have_one_version():
    version = _poetry()["version"]
    package = json.loads((REPO / "ui" / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((REPO / "ui" / "package-lock.json").read_text(encoding="utf-8"))
    assert package["version"] == lock["version"] == lock["packages"][""]["version"] == version


def test_ducta_is_pinned_to_one_minor_release():
    """ADR 0001, point 8: ducta_server imports Ducta internals, which only a Ducta patch
    release promises to keep: ``~X.Y.Z`` (that minor version's patches), nothing wider."""
    pin = _poetry()["dependencies"]["ducta"]
    pin = pin["version"] if isinstance(pin, dict) else pin  # with extras: {version, extras}
    assert isinstance(pin, str) and re.fullmatch(r"~\d+\.\d+\.\d+", pin), pin


def test_the_wheel_ships_the_web_app():
    include = _poetry()["include"]
    assert any(i["path"] == "src/ducta_server/server/ui_dist" for i in include)


def test_the_license_is_apache():
    assert _poetry()["license"] == "Apache-2.0"
    assert "Apache License" in (REPO / "LICENSE").read_text(encoding="utf-8")


#: Import name -> the distribution declared for it, where they differ.
_DISTRIBUTION = {
    "yaml": "PyYAML", "jwt": "PyJWT", "git": "GitPython", "ruamel": "ruamel.yaml",
    "python_calamine": "python-calamine", "charset_normalizer": "charset-normalizer",
    "tomli_w": "tomli-w", "pydantic_settings": "pydantic-settings",
    "azure": "azure-keyvault-secrets", "databricks": "databricks-sdk",
}  # fmt: skip
#: Imported, and always installed by a declared dependency that requires it.
_COMES_WITH = {"pydantic": "fastapi", "starlette": "fastapi", "numpy": "pandas"}


def test_every_third_party_module_the_code_imports_is_declared():
    """A module that only arrives through Ducta's dependencies breaks a clean install the
    day Ducta drops it (it happened with pyarrow and pydantic-settings)."""
    import ast
    import sys

    declared = {name.lower() for name in _poetry()["dependencies"]}
    imported = set()
    for path in (REPO / "src" / "ducta_server").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                imported |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                imported.add(node.module.split(".")[0])
    third_party = imported - set(sys.stdlib_module_names) - {"ducta_server"}
    missing = sorted(
        m
        for m in third_party
        if _DISTRIBUTION.get(m, m).lower() not in declared
        and _COMES_WITH.get(m, "").lower() not in declared
    )
    assert not missing, f"imported but not declared in pyproject.toml: {missing}"
