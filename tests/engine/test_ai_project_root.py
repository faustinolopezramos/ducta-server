"""``ducta-server`` finds the project upward, as every Ducta command does (moved from
Ducta's tests/console/test_cli_project_paths.py)."""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from ducta.console.cli import UnifiedCLI


@contextmanager
def _cwd(path: Path):
    previous = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(previous)


def test_ducta_server_finds_the_project_from_a_subfolder(tmp_path):
    from ducta_server.cli.commands.ai_cmds import _project_root

    project = tmp_path / "demo"
    rc = UnifiedCLI().run(
        [
            "template",
            "--template",
            "medallion_basic",
            "--project-name",
            "demo",
            "--output-path",
            str(project),
        ]
    )
    assert rc == 0
    (project / "pipelines").mkdir(exist_ok=True)
    with _cwd(project / "pipelines"):
        found = _project_root(SimpleNamespace(base_path=None))
    assert found.resolve() == project.resolve()
