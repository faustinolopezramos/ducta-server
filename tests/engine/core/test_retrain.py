"""``retrain:`` — a scoring pipeline whose drift checks fail has Ducta run its training.

The drift was measured on every scoring run, and nothing acted on it.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest
from ducta import ExperimentRunStatus as RunStatus
from ducta import PipelineExecutor
from ducta.core.results import PipelineRunResult
from ducta.setting.project.schema import RetrainSpec, duration_seconds

# ── the spec ─────────────────────────────────────────────────────────────────


PROJECT = "version: 2\nproject: p\npaths: {input: data, output: out}\n"
TRAIN = "type: ml\nrequires_dates: false\nnodes:\n  fit:\n    run: pipelines.m:fit\n    ml_stage: training\n    inputs: [raw]\n    outputs: [gold.m.ref]\n"


# ── the trigger ──────────────────────────────────────────────────────────────


SPEC = {"run": "train", "when": ["prediction_drift"]}


# ── the evidence the trigger reads ───────────────────────────────────────────


# ── how it is reported ───────────────────────────────────────────────────────


def test_the_api_records_the_retrain_on_the_execution():
    from ducta_server.server.execution.runner import _link_certificate

    attached: Dict[str, Any] = {}
    manager = SimpleNamespace(
        attach_certificate=lambda eid, rid: attached.update(certificate=rid),
        attach_retrain=lambda eid, retrain: attached.update(retrain=retrain),
    )
    retrain = {"pipeline": "train", "checks": ["prediction_drift"], "run_id": "t1"}
    _link_certificate(SimpleNamespace(_run_id="s1", _retrain=retrain), manager, "e1")
    assert attached == {"certificate": "s1", "retrain": retrain}
