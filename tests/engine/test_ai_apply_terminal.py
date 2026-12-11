"""``ducta-server apply`` without a terminal writes nothing and says so (moved from Ducta's
tests/console/test_cli_project_paths.py)."""

from __future__ import annotations

from types import SimpleNamespace

from ducta.console.core import ExitCode


class TestAiApplyWithoutATerminal:
    def test_nothing_written_is_not_a_success(self, monkeypatch, tmp_path):
        from ducta_server.cli.commands import ai_cmds

        monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: False))
        draft = SimpleNamespace(ok=True, files={"pipelines/x.yaml": "..."})
        written = []
        monkeypatch.setattr("ducta_server.ai.apply.apply_draft", lambda *a, **k: written.append(1))
        console = SimpleNamespace(print=lambda *a, **k: None)
        rc = ai_cmds.AICommands._write(
            console, tmp_path, draft, SimpleNamespace(yes=False, force=False)
        )
        assert rc == ExitCode.VALIDATION_ERROR.value
        assert written == []
