"""Ed25519 certificates (verified with a public key) and a person's signed certification."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import ducta
import pytest
from ducta.core.certificate import verify_certificate_data

from ducta_server.trust.certification import CertificationError, certify_run, verify_certification

pytest.importorskip("cryptography")
SRC = Path(__file__).resolve().parents[2] / "src"


def _ducta(*args, cwd, env=None):
    full = {**os.environ, "PYTHONPATH": str(SRC), "MLFLOW_DISABLE_AGENT_HINT": "1", **(env or {})}
    full.pop("DUCTA_CERTIFICATE_KEY", None)
    if env is None:
        full.pop("DUCTA_CERTIFICATE_PRIVATE_KEY", None)
    return subprocess.run([sys.executable, "-m", "ducta", *args], cwd=cwd, env=full,
                          capture_output=True, text=True, timeout=300)  # fmt: skip


@pytest.fixture(scope="module")
def signed_run(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("signed")
    private, public = ducta.generate_ed25519_pair()
    (tmp / "key.pem").write_bytes(private)
    (tmp / "key.pub.pem").write_bytes(public)
    assert _ducta("init", "project", "--name", "shop", cwd=tmp).returncode == 0
    project = tmp / "shop"
    config = project / "ducta.yaml"
    config.write_text(
        config.read_text().replace("  mode: local", "  engine: pandas\n  mode: local", 1)
    )
    run = _ducta("start", "-p", "etl", "-e", "dev", cwd=project,
                 env={"DUCTA_CERTIFICATE_PRIVATE_KEY": str(tmp / "key.pem")})  # fmt: skip
    assert run.returncode == 0, run.stdout[-3000:] + run.stderr[-3000:]
    (cert,) = (project / "data" / "dev" / ".ducta" / "runs").glob("*/certificate.json")
    return project, cert, tmp / "key.pem", tmp / "key.pub.pem"


def test_a_person_certifies_a_run_once_and_it_is_bound_to_its_certificate(signed_run):
    project, cert, private, public = signed_run
    run_id = json.loads(cert.read_text())["run_id"]
    sealed = certify_run(project, "dev", run_id, {"id": "u1", "username": "ana"},
                               checks=[{"check": "rows", "passed": True}], key=private.read_bytes())  # fmt: skip
    assert sealed["certified_by"] == {"id": "u1", "username": "ana"}
    assert sealed["signature"].startswith("ed25519:")
    assert verify_certification(cert.parent, key=public.read_bytes())["ok"]
    with pytest.raises(CertificationError, match="certified already"):
        certify_run(project, "dev", run_id, {"id": "u2", "username": "eva"})
    path = cert.parent / "certification.json"
    data = json.loads(path.read_text())
    path.write_text(json.dumps({**data, "certified_by": {"username": "mallory"}}))
    assert verify_certification(cert.parent)["reason"] == "the certification was altered"
    path.write_text(json.dumps(data))
