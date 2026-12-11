"""ducta_check: Ducta is a dependency, and a missing or mismatched one is said up front."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError

import pytest

from ducta_server import ducta_check
from ducta_server.cli import main as cli_main


def _installed(monkeypatch, *, ducta=True, missing=(), release="0.4.0"):
    real = ducta_check.importlib.util.find_spec

    def find_spec(name, *args, **kwargs):
        if name == "ducta":
            return object() if ducta else None
        return real(name, *args, **kwargs)

    def version(name):
        if release is None:
            raise PackageNotFoundError(name)
        return release

    monkeypatch.setattr(ducta_check.importlib.util, "find_spec", find_spec)
    monkeypatch.setattr(ducta_check, "version", version)
    monkeypatch.setattr(ducta_check, "_missing_names", lambda: list(missing))


def test_the_installed_ducta_passes():
    # The test environment runs on the real one.
    assert ducta_check.check_ducta()


def test_a_patch_release_of_the_same_minor_passes(monkeypatch):
    _installed(monkeypatch, release="0.4.7")
    assert ducta_check.check_ducta() == "0.4.7"


def test_a_source_tree_without_metadata_passes(monkeypatch):
    _installed(monkeypatch, release=None)
    assert ducta_check.check_ducta() == "unknown"


def test_no_ducta_says_how_to_install_it(monkeypatch):
    _installed(monkeypatch, ducta=False)
    with pytest.raises(ducta_check.DuctaNotAvailable, match="not installed: pip install"):
        ducta_check.check_ducta()


def test_another_minor_release_is_refused(monkeypatch):
    _installed(monkeypatch, release="0.5.0")
    with pytest.raises(ducta_check.DuctaNotAvailable, match="Ducta 0.5.0 is installed"):
        ducta_check.check_ducta()


def test_a_ducta_without_the_names_this_server_needs_is_refused(monkeypatch):
    _installed(monkeypatch, missing=("find_project_root",))
    with pytest.raises(ducta_check.DuctaNotAvailable, match="does not export find_project_root"):
        ducta_check.check_ducta()


def test_the_command_says_so_instead_of_a_traceback(monkeypatch, capsys):
    _installed(monkeypatch, ducta=False)
    assert cli_main(["--version"]) == 1
    assert "pip install 'ducta~=0.4.0'" in capsys.readouterr().err
