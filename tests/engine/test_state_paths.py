"""`ducta.state` decides where Ducta keeps its own state (the `.ducta` folders).

The values are pinned: projects already have files in these folders, so moving one
is a decision, not a refactor. The second test keeps them in one place — the
certificates' default was written three times, and the CLI and the web app once
looked for certificates in different folders.
"""

from __future__ import annotations

import ast
from pathlib import Path

from ducta import state

SRC = Path(__file__).resolve().parents[1] / "src" / "ducta"


def test_ducta_home_moves_every_per_user_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("DUCTA_HOME", str(tmp_path / "home"))

    from ducta_server.ai.config import config_path
    from ducta_server.server.config import Settings

    assert state.user_dir("ai", "evals") == tmp_path / "home" / "ai" / "evals"
    assert config_path() == tmp_path / "home" / "ai.toml"
    assert Settings().runs_dir == str(tmp_path / "home" / "runs")
