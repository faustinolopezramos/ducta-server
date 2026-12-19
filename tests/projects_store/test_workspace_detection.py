"""Which workspace ``ducta-server ui`` opens from the current directory."""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path

import pytest

from ducta_server.projects.workspace import detect_workspace, normalize_workspace_path

PROJECT = {
    "yaml": "version: 2\nproject: p\n",
    "toml": 'version = 2\nproject = "p"\n',
    "json": '{"version": 2, "project": "p"}\n',
}


@contextmanager
def _cwd(path: Path):
    before = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(before)


@pytest.mark.parametrize("fmt", ["yaml", "toml", "json"])
def test_detects_every_project_format(tmp_path, fmt):
    (tmp_path / f"ducta.{fmt}").write_text(PROJECT[fmt])
    (tmp_path / "pipelines").mkdir()
    with _cwd(tmp_path / "pipelines"):
        assert Path(detect_workspace()).resolve() == tmp_path.resolve()


def test_a_project_file_that_does_not_parse_is_still_opened(tmp_path):
    (tmp_path / "ducta.yaml").write_text("version: 2\n  broken: [", encoding="utf-8")
    with _cwd(tmp_path):
        assert Path(detect_workspace()).resolve() == tmp_path.resolve()


def test_a_folder_under_projects_belongs_to_its_workspace(tmp_path):
    (tmp_path / "projects" / "a").mkdir(parents=True)
    assert normalize_workspace_path(tmp_path / "projects" / "a") == tmp_path.resolve()
