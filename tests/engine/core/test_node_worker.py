"""Running a node in its own process (`run_in_process: true`).

The DAG coordinator runs ready nodes on a ThreadPoolExecutor, which is right
for I/O and for the numpy/pandas/sklearn sections that release the GIL, and
wrong for a node whose work is pure-Python compute: those hold the GIL, so
"parallel" sibling nodes take turns instead of running at once.

Opt-in per node, and never a correctness lever — anything that would prevent
a worker from rebuilding the Context falls back to running inline.
"""

from __future__ import annotations

import pickle

from ducta.core.node_worker import (
    OUTCOME_FAILED,
    build_node_payload,
    run_node_in_process,
)


class TestWorkerSeesWhatTheParentRunChanged:
    """A sample run redirects a Context after loading it; the worker rebuilds its own."""

    PROJECT = {
        "ducta.yaml": "version: 2\nproject: demo\npaths: {input: data, output: out}\n",
        "catalog.yaml": (
            "raw:\n  format: csv\n  path: ${paths.input}/raw.csv\n"
            "gold.sales.totals:\n  format: parquet\n  path: ${paths.output}/${env}/gold/totals\n"
        ),
        "pipelines/etl.yaml": (
            "nodes:\n  totals:\n    run: pipelines.etl:totals\n    inputs: [raw]\n"
            "    outputs: [gold.sales.totals]\n    run_in_process: true\n"
        ),
    }

    def _project(self, tmp_path):
        for name, text in self.PROJECT.items():
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        return tmp_path

    def test_a_sample_run_worker_writes_to_the_scratch_and_reads_the_sample(
        self, tmp_path, monkeypatch
    ):
        from ducta.core.node_worker import build_node_payload
        from ducta.core.worker_bootstrap import bootstrap_worker_context, capture_run_overrides
        from ducta.setting.project.context import load_project_context

        from ducta_server.server.execution.runner import redirect_to_scratch

        root = self._project(tmp_path)
        monkeypatch.chdir(root)
        _, parent = load_project_context(root, "dev")
        scratch = redirect_to_scratch(parent, "dev", 25)

        payload = build_node_payload(
            "totals",
            env="dev",
            ml_info={},
            base_path=str(root),
            output_path=str(parent.output_path),
            overrides=capture_run_overrides(parent),
        )
        payload = pickle.loads(pickle.dumps(payload))  # it crosses a process boundary
        _, worker = bootstrap_worker_context(payload)

        written = worker.output_config["gold.sales.totals"]["filepath"]
        assert written == parent.output_config["gold.sales.totals"]["filepath"]
        assert str(scratch) in written
        assert worker.sample_rows == 25
        assert worker.global_config["run_certificate_dir"] == str(scratch / ".ducta" / "runs")
        assert worker.global_config["chain"]["state_dir"].startswith(str(scratch))
