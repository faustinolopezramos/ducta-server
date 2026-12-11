"""
Copyright (C) 2024-2026 Faustino Lopez Ramos

This file is part of ducta_server.

Licensed under the Apache License, Version 2.0 (the "License"); you may not
use this file except in compliance with the License. You may obtain a copy
of the License at

    https://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
License for the specific language governing permissions and limitations
under the License.

SPDX-License-Identifier: Apache-2.0

The platform's sections of a project's ``ducta.yaml``: ``alerts``, ``sentinel`` and
``ai``. Ducta keeps them in the file and ignores them; ducta-server validates and reads them
here (:func:`sections_of`), and reports their problems with the project's own
(:func:`section_problems`).
"""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


#: What an alert rule can be about.
ALERT_EVENTS = ("failure", "quality_gate", "sla_miss", "slow", "sentinel")


class AlertChannel(_Strict):
    """Where an alert goes. Secrets are named by environment variable, never written here."""

    type: Literal["slack", "teams", "webhook", "email"]
    webhook_env: Optional[str] = Field(
        default=None, description="slack/teams: the variable holding the incoming-webhook URL"
    )
    url_env: Optional[str] = Field(
        default=None, description="webhook: the variable holding the URL"
    )
    to: List[str] = Field(default_factory=list, description="email: recipients")

    @model_validator(mode="after")
    def _has_a_destination(self) -> "AlertChannel":
        need = {"slack": "webhook_env", "teams": "webhook_env", "webhook": "url_env"}.get(self.type)
        if need and not getattr(self, need):
            raise ValueError(f"a {self.type} channel needs '{need}' (an environment variable name)")
        if self.type == "email" and not self.to:
            raise ValueError("an email channel needs 'to'")
        from ducta_server.server_secrets import is_server_secret

        for key in ("webhook_env", "url_env"):
            name = getattr(self, key)
            if name and is_server_secret(name):
                raise ValueError(
                    f"{key}: {name} is one of the server's own secrets, not a webhook URL; "
                    "name the variable that holds the URL"
                )
        return self


class AlertRule(_Strict):
    # Not `on:` — YAML 1.1 reads that key as the boolean true.
    # No `stale`: it was accepted and never sent. A pipeline late for its
    # `metadata.sla` is `sla_miss`.
    when: List[
        Literal[
            "failure",
            "quality_gate",
            "sla_miss",
            "slow",
            "sentinel",
            "stream_failed",
            "stream_stalled",
            "stream_quarantine",
        ]
    ] = Field(
        ...,
        min_length=1,
        description="failure | quality_gate | sla_miss | slow | sentinel (incidents it "
        "escalates or resolves) | stream_failed | stream_stalled | stream_quarantine "
        "(sent while a stream runs)",
    )
    pipelines: List[str] = Field(
        default_factory=lambda: ["*"], description="Pipeline name globs this rule covers"
    )
    channels: List[AlertChannel] = Field(..., min_length=1)


class SentinelRetry(_Strict):
    max_attempts: int = Field(
        default=2, ge=0, le=5, description="Re-runs of a failed run per incident (0: never)"
    )
    backoff_seconds: List[int] = Field(
        default_factory=lambda: [60, 300],
        description="Wait before each re-run; the last value repeats",
    )


class SentinelWait(_Strict):
    max_wait_minutes: int = Field(
        default=60,
        ge=0,
        le=1440,
        description="How long a run that lacked its upstream's data waits for it to succeed",
    )


class SentinelPropose(_Strict):
    explain: bool = Field(default=True, description="Explain a failure with the AI model")
    fix_draft: bool = Field(
        default=True, description="Draft a fix (never applied) for a code or config failure"
    )
    remote: bool = Field(
        default=False,
        description="Also propose on its own with a remote model (it receives the failing "
        "pipeline's code and error). Off: only a local model proposes unasked",
    )


class SentinelPolicy(_Strict):
    """What Ducta Sentinel may do on its own. Read by ducta-server (its server and `ducta-server sentinel watch`);
    the engine ignores it. It never acts in a protected environment."""

    enabled: bool = Field(default=False, description="Watch this project's runs")
    environments: List[str] = Field(
        default_factory=lambda: ["dev"],
        description="Where Sentinel may act (re-run). Never a protected environment",
    )
    pipelines: List[str] = Field(
        default_factory=lambda: ["*"], description="Pipeline name globs it may act on"
    )
    retry_infra: SentinelRetry = Field(default_factory=SentinelRetry)
    wait_for_upstream: SentinelWait = Field(default_factory=SentinelWait)
    rerun_stale: bool = Field(
        default=False, description="Re-run nodes whose code changed since their last success"
    )
    catch_up: bool = Field(default=False, description="Run a pipeline late for its SLA")
    max_actions_per_day: int = Field(
        default=10, ge=0, le=500, description="Re-runs per project and day, at most"
    )
    propose: SentinelPropose = Field(default_factory=SentinelPropose)


class AIPolicy(_Strict):
    """What Ducta's AI features may do with this project, whichever model a machine or
    server has set up (``~/.ducta/ai.toml``). The engine ignores it."""

    enabled: bool = Field(
        default=True,
        description="Allow the AI features (drafts, reviews, explanations, Sentinel's "
        "proposals) on this project",
    )
    remote: bool = Field(
        default=True,
        description="Allow a remote model (it receives the project's configuration and code). "
        "Off: only a local model (Ollama, LM Studio, a server on this machine)",
    )


class PlatformSections(_Strict):
    """The three sections, validated, with what the project protects."""

    alerts: List[AlertRule] = Field(default_factory=list)
    sentinel: SentinelPolicy = Field(default_factory=SentinelPolicy)
    ai: AIPolicy = Field(default_factory=AIPolicy)
    protected_environments: List[str] = Field(default_factory=lambda: ["prod", "production"])

    @model_validator(mode="after")
    def _sentinel_never_acts_in_protected_environments(self) -> "PlatformSections":
        from ducta_server.engine.edit import is_protected

        # Compared as the configuration reads names: `PROD` is `prod`.
        protected = list(self.protected_environments)
        clash = sorted(
            e for e in self.sentinel.environments if is_protected(e, protected=protected)
        )
        if clash:
            raise ValueError(
                f"sentinel.environments lists {', '.join(clash)}, a protected environment "
                "(governance.protected_environments): Sentinel only acts outside them"
            )
        return self


def _project_file(project: Any) -> Any:
    """The ``ProjectFile`` of *project* (a validated project, or the file itself)."""
    # A ProjectFile has a ``project`` field too (its name): tell them apart by ``governance``.
    inner = getattr(project, "project", None)
    return project if isinstance(inner, str) or inner is None else inner


def _validate(alerts: Any, sentinel: Any, ai: Any, protected: Any) -> PlatformSections:
    return PlatformSections.model_validate(
        {
            "alerts": list(alerts or []),
            "sentinel": dict(sentinel or {}),
            "ai": dict(ai or {}),
            "protected_environments": list(protected or ["prod", "production"]),
        }
    )


def sections_of(project: Any) -> PlatformSections:
    """The platform's sections of *project*, validated; raises ``ValueError`` naming the problem."""
    pf = _project_file(project)
    try:
        return _validate(
            getattr(pf, "alerts", None),
            getattr(pf, "sentinel", None),
            getattr(pf, "ai", None),
            getattr(getattr(pf, "governance", None), "protected_environments", None),
        )
    except ValidationError as e:
        raise ValueError(section_message(e)) from e


def section_message(error: ValidationError) -> str:
    first = error.errors()[0]
    where = ".".join(str(p) for p in first.get("loc", ()))
    return f"{where}: {first.get('msg')}" if where else str(first.get("msg"))


def section_problems(project: Any) -> List[str]:
    """Every problem of the platform's sections, one sentence each ([] when valid)."""
    try:
        sections_of(project)
    except ValueError as e:
        return [str(e)]
    return []


def file_problems(root: Any, drafts: Optional[dict] = None) -> List[Any]:
    """Problems of the platform's sections as the project file stands, with *drafts*
    (project-relative path → text) applied: ``ducta.setting.problems.Problem`` objects."""
    from pathlib import Path

    from ducta.setting.project.loader import project_file

    from ducta_server.engine.edit import Problem
    from ducta_server.engine.edit import project_files as pf

    path = project_file(Path(root))
    rel = path.name
    try:
        if drafts and rel in drafts:
            data = pf.parse(path, drafts[rel])
        else:
            data = pf.load(path) if path.is_file() else {}
    except Exception:  # noqa: BLE001 — an unreadable file is reported by Ducta's own checks
        return []
    if not isinstance(data, dict):
        return []
    governance = data.get("governance") or {}
    try:
        _validate(
            data.get("alerts"),
            data.get("sentinel"),
            data.get("ai"),
            governance.get("protected_environments") if isinstance(governance, dict) else None,
        )
    except ValidationError as e:
        return [Problem(severity="error", message=section_message(e), file=rel)]
    except (TypeError, ValueError) as e:
        return [Problem(severity="error", message=str(e), file=rel)]
    return []


def with_section_schemas(schema: Dict[str, Any]) -> Dict[str, Any]:
    """Ducta's project JSON Schema with the platform's sections described, so an editor
    completes and checks ``alerts``, ``sentinel`` and ``ai`` as before."""
    project = schema.get("$defs", {}).get("project")
    if not isinstance(project, dict):
        return schema
    sections = PlatformSections.model_json_schema()
    defs = project.setdefault("$defs", {})
    defs.update(sections.get("$defs", {}))
    for name in ("alerts", "sentinel", "ai"):
        if name in sections.get("properties", {}):
            project.setdefault("properties", {})[name] = sections["properties"][name]
    return schema
