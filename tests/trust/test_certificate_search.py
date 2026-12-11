"""Where a project's run certificates are searched — one rule for the CLI and the web UI.

``ducta certify`` resolved a relative ``run_certificate_dir`` against the project
root, the API server against the directory it runs the project from, which is
``<project>/<env>`` when the relative paths only exist there. Each missed the
other's runs; ``ducta.core.certificate.candidate_runs_dirs`` searches both.
"""

import json
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest
from ducta.core.certificate import candidate_runs_dirs

RUNS = Path("data") / "dev" / ".ducta" / "runs"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")


@pytest.fixture()
def env_folder_project(tmp_path: Path) -> Path:
    """A project whose `./data` exists only under `dev/`: the API server runs it from `dev/`."""
    project = tmp_path / "sales"
    _write(
        project / "ducta.yaml",
        """
        version: 2
        project: sales
        paths: {input: data, output: data}
        settings: {mode: local}
        """,
    )
    _write(project / "catalog.yaml", "{}\n")
    (project / "pipelines").mkdir()
    run_dir = project / "dev" / RUNS / "run1"
    run_dir.mkdir(parents=True)
    (run_dir / "certificate.json").write_text(json.dumps({"run_id": "run1"}), encoding="utf-8")
    return project


class TestCliAndWebUiSeeTheSameRuns:
    def test_the_api_finds_the_certificate_of_a_run_it_made_from_the_env_folder(
        self, env_folder_project
    ):
        from ducta_server.trust.certificates import candidate_runs_dirs as api_candidates

        found = api_candidates(env_folder_project, "dev")

        assert ("dev", env_folder_project / "dev" / RUNS) in found

    def test_ducta_certify_finds_the_same_certificate(self, env_folder_project, monkeypatch):
        from ducta.console.commands.certify_cmds import _candidate_runs_dirs

        monkeypatch.chdir(env_folder_project)  # _candidate_runs_dirs chdirs to the root
        args = SimpleNamespace(dir=None, env="dev", base_path=str(env_folder_project))

        found = _candidate_runs_dirs(args)

        assert ("dev", env_folder_project.resolve() / "dev" / RUNS) in [
            (env, d.resolve()) for env, d in found
        ]
