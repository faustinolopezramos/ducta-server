"""What the UI once sent people to YAML or a terminal for: turning on Sentinel,
adding an alert rule, and making the workspace a Git repository."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ai" / "agents"))
from test_ai_routes import _client, home  # noqa: E402,F401
from test_architect import SALES  # noqa: E402


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "proj"
    shutil.copytree(SALES, root)
    return root


# ── Sentinel ────────────────────────────────────────────────────────────────


def test_turning_sentinel_on_writes_the_flag_and_keeps_the_file(home, proj):
    src = {"source": str(proj)}
    before = (proj / "ducta.yaml").read_text()
    assert (
        _client("admin").get("/api/projects/proj/sentinel/status", params=src).json()["enabled"]
        is False
    )

    r = _client("admin").post("/api/projects/proj/sentinel/enable", params=src)
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is True
    after = (proj / "ducta.yaml").read_text()
    assert "server:" in after and "sentinel:" in after and "enabled: true" in after
    # Everything that was there is still there.
    for line in before.splitlines():
        if line.strip():
            assert line in after


def test_turning_sentinel_on_keeps_its_other_settings(home, proj):
    text = (
        proj / "ducta.yaml"
    ).read_text() + "\nserver:\n  sentinel: {enabled: false, environments: [dev]}\n"
    (proj / "ducta.yaml").write_text(text)
    r = _client("admin").post("/api/projects/proj/sentinel/enable", params={"source": str(proj)})
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is True
    assert r.json()["environments"] == ["dev"]


def test_only_who_manages_sentinel_turns_it_on(home, proj):
    r = _client("viewer").post("/api/projects/proj/sentinel/enable", params={"source": str(proj)})
    assert r.status_code == 403
    assert "sentinel:" not in (proj / "ducta.yaml").read_text()


# ── Alerts ──────────────────────────────────────────────────────────────────


def test_an_alert_rule_is_added_and_read_back(home, proj):
    src = {"source": str(proj)}
    rule = {
        "when": ["failure", "sla_miss"],
        "channels": [{"type": "slack", "webhook_env": "SLACK_HOOK"}],
    }
    r = _client("admin").post("/api/projects/proj/alerts", params=src, json=rule)
    assert r.status_code == 201, r.text
    assert r.json() == {"index": 0}
    rules = _client("admin").get("/api/projects/proj/alerts", params=src).json()["rules"]
    assert rules[0]["when"] == ["failure", "sla_miss"]
    assert rules[0]["channels"][0]["webhook_env"] == "SLACK_HOOK"
    assert "SLACK_HOOK" in (proj / "ducta.yaml").read_text()


def test_a_rule_without_its_destination_is_refused_and_nothing_written(home, proj):
    before = (proj / "ducta.yaml").read_text()
    rule = {"when": ["failure"], "channels": [{"type": "slack"}]}
    r = _client("admin").post("/api/projects/proj/alerts", params={"source": str(proj)}, json=rule)
    assert r.status_code == 422
    assert "webhook_env" in str(r.json())
    assert (proj / "ducta.yaml").read_text() == before


def test_a_viewer_adds_no_alert(home, proj):
    rule = {"when": ["failure"], "channels": [{"type": "email", "to": ["a@example.com"]}]}
    r = _client("viewer").post("/api/projects/proj/alerts", params={"source": str(proj)}, json=rule)
    assert r.status_code == 403


# ── Git ─────────────────────────────────────────────────────────────────────


def test_git_init_makes_the_workspace_a_repository_once(home, proj):
    pytest.importorskip("git")
    src = {"source": str(proj)}
    client = _client("admin")
    assert client.get("/api/git/status", params=src).json()["available"] is False

    r = client.post("/api/git/init", params=src)
    assert r.status_code == 200, r.text
    assert r.json()["available"] is True
    assert (proj / ".git").is_dir()

    again = client.post("/api/git/init", params=src)
    assert again.status_code == 409


def test_a_viewer_does_not_init_git(home, proj):
    r = _client("viewer").post("/api/git/init", params={"source": str(proj)})
    assert r.status_code == 403
    assert not (proj / ".git").exists()
