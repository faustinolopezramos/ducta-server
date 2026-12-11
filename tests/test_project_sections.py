"""The platform's sections of ducta.yaml (alerts, sentinel, ai): Ducta keeps them and
ignores them; ducta-server validates them (ducta_server.project_sections)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from ducta_server.project_sections import AlertRule, file_problems, sections_of

SLACK = [{"type": "slack", "webhook_env": "SLACK_WEBHOOK_URL"}]


def _project(**sections):
    governance = SimpleNamespace(protected_environments=["prod", "production"])
    return SimpleNamespace(governance=governance, alerts=sections.get("alerts", []),
                           sentinel=sections.get("sentinel", {}), ai=sections.get("ai", {}))  # fmt: skip


@pytest.mark.parametrize("kind", ["failure", "quality_gate", "sla_miss", "slow"])
def test_the_kinds_that_are_sent(kind):
    assert AlertRule.model_validate({"when": [kind], "channels": SLACK}).when == [kind]


def test_stale_is_refused():
    # `stale` was accepted and never fired: a rule written for it stayed silent forever.
    with pytest.raises(ValidationError, match="sla_miss"):
        AlertRule.model_validate({"when": ["stale"], "channels": SLACK})


def test_a_webhook_named_like_a_server_secret_is_refused():
    with pytest.raises(ValidationError, match="server's own secrets"):
        AlertRule.model_validate(
            {"when": ["failure"], "channels": [{"type": "webhook", "url_env": "JWT_SECRET_KEY"}]}
        )


def test_sections_are_read_with_their_defaults():
    sections = sections_of(
        _project(ai={"remote": False}, alerts=[{"when": ["failure"], "channels": SLACK}])
    )
    assert sections.ai.remote is False and sections.ai.enabled is True
    assert sections.sentinel.environments == ["dev"] and sections.alerts[0].when == ["failure"]


def test_sentinel_never_acts_in_a_protected_environment():
    with pytest.raises(ValueError, match="protected environment"):
        sections_of(_project(sentinel={"environments": ["PROD"]}))


def test_ducta_keeps_the_sections_and_the_validation_reports_their_problems(tmp_path):
    from ducta.setting.project.loader import validate_project

    root = tmp_path / "p"
    (root / "pipelines").mkdir(parents=True)
    (root / "ducta.yaml").write_text(
        "version: 2\nproject: p\npaths: {input: data, output: output}\n"
        "ai: {remote: false}\nsentinel: {environments: [prod]}\n"
    )
    project = validate_project(root)  # the engine ignores them: it loads
    assert project.project.ai == {"remote": False}
    problems = file_problems(root)
    assert len(problems) == 1 and "protected environment" in problems[0].message
    fixed = {"ducta.yaml": (root / "ducta.yaml").read_text().replace("[prod]", "[dev]")}
    assert file_problems(root, fixed) == []


def test_a_channel_needs_its_destination():
    with pytest.raises(ValidationError, match="webhook_env"):
        AlertRule.model_validate({"when": ["failure"], "channels": [{"type": "slack"}]})


def test_the_editor_schema_describes_the_sections_again():
    from ducta_server.engine.edit import json_schema
    from ducta_server.project_sections import with_section_schemas

    project = with_section_schemas(json_schema())["$defs"]["project"]
    assert project["properties"]["sentinel"]["$ref"].endswith("SentinelPolicy")
    assert "AIPolicy" in project["$defs"] and "AlertRule" in project["$defs"]
