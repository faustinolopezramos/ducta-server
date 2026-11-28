"""One version for ducta_ai's two halves: the Python package and the web app it ships."""

from __future__ import annotations

import json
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


def test_ducta_is_pinned_to_one_release():
    """ADR 0001, point 5: ducta_ai imports Ducta internals, so one exact version."""
    pin = _poetry()["dependencies"]["ducta"]
    assert isinstance(pin, str) and pin[0].isdigit(), pin


def test_the_wheel_ships_the_web_app():
    include = _poetry()["include"]
    assert any(i["path"] == "src/ducta_ai/server/ui_dist" for i in include)


def test_the_license_is_apache():
    assert _poetry()["license"] == "Apache-2.0"
    assert "Apache License" in (REPO / "LICENSE").read_text(encoding="utf-8")
