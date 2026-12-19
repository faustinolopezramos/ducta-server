"""dataset_freshness: the newest run that wrote a dataset, and the newest certified one."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import ducta

from ducta_server.trust.certification import certify_run
from ducta_server.trust.freshness import dataset_freshness

SRC = Path(__file__).resolve().parents[2] / "src"


def _ducta(*args, cwd):
    env = {**os.environ, "PYTHONPATH": str(SRC), "MLFLOW_DISABLE_AGENT_HINT": "1"}
    env.pop("DUCTA_CERTIFICATE_KEY", None)
    env.pop("DUCTA_CERTIFICATE_PRIVATE_KEY", None)
    return subprocess.run([sys.executable, "-m", "ducta", *args], cwd=cwd, env=env,
                          capture_output=True, text=True, timeout=300)  # fmt: skip


def test_freshness_names_the_certified_run_and_a_newer_uncertified_one(tmp_path):
    assert _ducta("init", "project", "--name", "shop", cwd=tmp_path).returncode == 0
    project = tmp_path / "shop"
    config = project / "ducta.yaml"
    config.write_text(
        config.read_text().replace("  mode: local", "  engine: pandas\n  mode: local", 1)
    )
    assert _ducta("start", "-p", "etl", "-e", "dev", cwd=project).returncode == 0
    (cert,) = (project / "data" / "dev" / ".ducta" / "runs").glob("*/certificate.json")
    first = json.loads(cert.read_text())
    dataset = next(iter(first["outputs"]))

    before = dataset_freshness(project, "dev", dataset)
    assert before["latest"]["run_id"] == first["run_id"] and before["certified"] is None

    certify_run(project, "dev", first["run_id"], {"id": "u1", "username": "ana"})
    certified = dataset_freshness(project, "dev", dataset)
    assert certified["certified"]["run_id"] == first["run_id"]
    assert certified["certified"]["certified_by"]["username"] == "ana"
    assert certified["newer_uncertified"] is False and certified["stale_hours"] >= 0

    assert _ducta("start", "-p", "etl", "-e", "dev", cwd=project).returncode == 0
    after = dataset_freshness(project, "dev", dataset)
    assert after["latest"]["run_id"] != first["run_id"]
    assert after["certified"]["run_id"] == first["run_id"] and after["newer_uncertified"] is True

    assert dataset_freshness(project, "dev", "no.such.dataset")["latest"] is None


def test_only_signed_exact_and_unchanged_data_counts_as_certified(tmp_path, monkeypatch):
    """Review 2026-12-12: a hand-written certification counted with a project key set, a
    short name matched ``gold.my_sales``, and changed files were answered as certified."""
    import hashlib

    assert _ducta("init", "project", "--name", "shop", cwd=tmp_path).returncode == 0
    project = tmp_path / "shop"
    config = project / "ducta.yaml"
    config.write_text(
        config.read_text().replace("  mode: local", "  engine: pandas\n  mode: local", 1)
    )
    assert _ducta("start", "-p", "etl", "-e", "dev", cwd=project).returncode == 0
    (cert,) = (project / "data" / "dev" / ".ducta" / "runs").glob("*/certificate.json")
    first = json.loads(cert.read_text())
    dataset = next(iter(first["outputs"]))

    # Forged: an unsigned certification written by hand, in a project that signs.
    content = {"run_id": first["run_id"], "certificate_hash": first["certificate_hash"],
               "certified_by": {"username": "cfo"}, "certified_at": "x", "checks": [], "note": ""}  # fmt: skip
    (cert.parent / "certification.json").write_text(
        json.dumps({**content, "certification_hash": ducta.canonical_hash(content)})
    )
    monkeypatch.setenv("DUCTA_CERTIFICATE_KEY", hashlib.sha256(b"k").hexdigest())
    assert dataset_freshness(project, "dev", dataset)["certified"] is None
    monkeypatch.delenv("DUCTA_CERTIFICATE_KEY")

    fresh = dataset_freshness(project, "dev", dataset)
    assert fresh["certified"]["run_id"] == first["run_id"] and fresh["current_is_certified"]
    assert dataset_freshness(project, "dev", dataset.rsplit(".", 1)[-1])["latest"] is None

    written = Path(first["outputs"][dataset]["filepath"])
    written = written if written.is_absolute() else project / written
    target = written if written.is_file() else next(p for p in written.rglob("*") if p.is_file())
    with open(target, "ab") as f:
        f.write(b"\n")
    assert dataset_freshness(project, "dev", dataset)["current_is_certified"] is False


def test_an_answer_is_refused_when_the_files_are_not_the_certified_runs():
    import pytest

    from ducta_server.analyst import products

    fresh = {"certified": {"run_id": "r1"}, "current_is_certified": False}
    with pytest.raises(products.NotCertified, match="changed after its certified run r1"):
        products.require_certified("gold.sales", fresh)
    assert products.require_certified("gold.sales", {**fresh, "current_is_certified": True})
