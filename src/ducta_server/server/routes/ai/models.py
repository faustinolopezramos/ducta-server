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

The AI routes' request and response models, and the limits on jobs.
"""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

#: Jobs kept per project (finished ones are dropped oldest first).
_MAX_JOBS = 100


#: Drafts generated at once — a local model serves one request at a time anyway.
_MAX_RUNNING = 2


class ProviderInfo(BaseModel):
    name: str
    label: str
    local: bool
    needs_key: bool
    default_base_url: Optional[str] = None
    default_model: Optional[str] = None
    api_key_env: Optional[str] = None


class KeyInfo(BaseModel):
    present: bool
    #: ``env:NAME``, ``keychain`` or ``none``.
    source: str
    masked: str


class StepModel(BaseModel):
    """The model one step of a build uses instead of the server's."""

    provider: Optional[str] = None
    model: Optional[str] = None
    base_url: Optional[str] = None
    api_key_env: Optional[str] = None
    effort: Optional[str] = None


class StepModelInfo(StepModel):
    #: What it comes to, with what the step leaves out taken from the server's.
    label: Optional[str] = None
    endpoint: Optional[str] = None
    is_local: bool = False
    key: Optional[KeyInfo] = None
    error: Optional[str] = None


class AISettingsResponse(BaseModel):
    configured: bool
    provider: Optional[str] = None
    label: Optional[str] = None
    model: Optional[str] = None
    endpoint: Optional[str] = None
    base_url: Optional[str] = None
    api_key_env: Optional[str] = None
    effort: Optional[str] = None
    max_attempts: Optional[int] = None
    timeout_seconds: Optional[float] = None
    #: The most tokens one answer may take; ``None``: the server's own default.
    max_output_tokens: Optional[int] = None
    #: The steps of a build with a model of their own (interpret, design, configure, diagnose).
    steps: Dict[str, StepModelInfo] = Field(default_factory=dict)
    is_local: bool = False
    key: KeyInfo = Field(default_factory=lambda: KeyInfo(present=False, source="none", masked="—"))
    keychain_available: bool = False
    #: Why the settings could not be read, when they could not.
    error: Optional[str] = None
    providers: List[ProviderInfo] = Field(default_factory=list)


class AISettingsUpdate(BaseModel):
    provider: str
    model: Optional[str] = None
    base_url: Optional[str] = None
    api_key_env: Optional[str] = Field(
        default=None, description="Name of the variable holding the key — never the key"
    )
    effort: Optional[str] = None
    max_attempts: Optional[int] = Field(default=None, ge=1, le=10)
    timeout_seconds: Optional[float] = Field(default=None, ge=10, le=3600)
    context_tokens: Optional[int] = Field(default=None, ge=2048, le=1_000_000)
    max_output_tokens: Optional[int] = Field(default=None, ge=256, le=200_000)
    steps: Optional[Dict[str, StepModel]] = Field(
        default=None,
        description="Every step with a model of its own; one left out uses the server's",
    )


class AIKeyUpdate(BaseModel):
    api_key: str = Field(min_length=1, max_length=4096)
    provider: Optional[str] = Field(default=None, description="Default: the configured one")


class ModelsResponse(BaseModel):
    models: List[str]


class JobRequest(BaseModel):
    kind: Literal[
        "new",
        "fix",
        "revise",
        "quality",
        "docs",
        "explain",
        "review",
        "architect_plan",
        "architect_build",
        "sentinel_propose",
        "extend",
        "review_pipeline",
        "intent_compile",
    ] = "new"
    request: Optional[str] = Field(
        default=None,
        max_length=8000,
        description="new, architect_plan: what to build; extend: what the new nodes do",
    )
    pipeline: Optional[str] = Field(
        default=None,
        description="fix: the pipeline to fix; extend: the pipeline to add nodes to; "
        "review_pipeline: the pipeline to review; quality: the node's pipeline",
    )
    node: Optional[str] = Field(
        default=None, description="quality: the node whose output to check; review: the node"
    )
    env: Optional[str] = Field(
        default=None, description="quality, docs: the environment whose data is measured (dev)"
    )
    note: Optional[str] = Field(
        default=None, max_length=8000, description="What is wrong, or what matters to you"
    )
    error: Optional[str] = Field(default=None, max_length=50000, description="fix: a run's error")
    execution_id: Optional[str] = Field(
        default=None, description="fix, explain: the failed execution to take the error from"
    )
    draft_id: Optional[str] = Field(
        default=None,
        description="revise: the draft to change (with `note` saying how); "
        "architect_build: the blueprint draft to build",
    )
    incident_id: Optional[str] = Field(
        default=None,
        description="sentinel_propose: the incident to explain and draft a fix for "
        "(also takes sentinel.read)",
    )
    intent: Optional[str] = Field(
        default=None,
        max_length=128,
        description="intent_compile: the intent to compile (intents/<intent>.intent.yaml); "
        "`env` is where the sample of real data is read",
    )
    max_attempts: Optional[int] = Field(default=None, ge=1, le=10)


class AttemptModel(BaseModel):
    number: int
    files: List[str]
    errors: int
    warnings: int
    rejected: List[str]
    usage: Dict[str, int] = Field(default_factory=dict)
    #: The first few problems sent back to the model.
    messages: List[str] = Field(default_factory=list)


class JobResponse(BaseModel):
    id: str
    project_id: str
    kind: str
    status: Literal["running", "done", "failed", "cancelled"]
    started_at: str
    finished_at: Optional[str] = None
    model: Optional[str] = None
    is_local: bool = False
    attempts: List[AttemptModel] = Field(default_factory=list)
    max_attempts: int = 0
    draft_id: Optional[str] = None
    ok: Optional[bool] = None
    error: Optional[str] = None
    #: explain: the explanation, once done (also kept: GET …/ai/explanations/{execution_id}).
    explanation: Optional[str] = None
    #: review, review_pipeline: the findings, once done (also kept:
    #: GET …/ai/reviews/{pipeline}/{node} and GET …/ai/reviews/{pipeline}).
    review: Optional[Dict[str, Any]] = None
    execution_id: Optional[str] = None
    #: architect_plan: what the model needs answered before it can design (ask, then retry
    #: with the answers in `note`).
    questions: Optional[List[str]] = None
    #: sentinel_propose: the incident the proposal is linked to.
    incident_id: Optional[str] = None
    #: eval: ``cases`` and ``repeat`` asked for, ``results`` as each case ends, and
    #: ``report_id`` with ``summary`` once done (GET /ai/evals/{report_id}).
    evaluation: Optional[Dict[str, Any]] = None


class EvalRequest(BaseModel):
    cases: Optional[List[str]] = Field(default=None, description="Case ids (default: all)")
    repeat: int = Field(default=1, ge=1, le=10, description="Runs per case")
    confirm_remote: bool = Field(
        default=False,
        description="Required with a remote model: the template project is sent to it",
    )


class DocsGaps(BaseModel):
    """What has no description: what a `{"kind": "docs"}` job would document."""

    datasets: int
    pipelines: int
    nodes: int


class ExplanationResponse(BaseModel):
    execution_id: str
    text: str
    model: str
    created_at: str
    #: The tokens the model took (``input_tokens``, ``output_tokens``, cache reads…).
    usage: Dict[str, int] = Field(default_factory=dict)
    prompt_version: str = ""


class DraftSummary(BaseModel):
    id: str
    kind: str
    request: str
    pipeline: Optional[str] = None
    #: quality: the node; quality and docs: the environment measured.
    target: Optional[str] = None
    env: Optional[str] = None
    provider: str
    model: str
    created_at: str
    ok: bool
    files: List[str]
    applied_at: Optional[str] = None
    revision_of: Optional[str] = None
    #: The tokens every attempt took, added up (empty when the provider did not say).
    usage: Dict[str, int] = Field(default_factory=dict)
    #: Which version of the system prompt made it.
    prompt_version: str = ""


class DraftFile(BaseModel):
    path: str
    content: str
    #: ``added`` or ``modified``.
    change: str


class DraftResponse(DraftSummary):
    notes: str = ""
    #: What Ducta checked the draft against, in words (a quality draft's data).
    evidence: str = ""
    new_datasets: List[str] = Field(default_factory=list)
    file_contents: List[DraftFile] = Field(default_factory=list)
    diff: str = ""
    problems: List[Dict[str, Any]] = Field(default_factory=list)
    blocking: List[Dict[str, Any]] = Field(default_factory=list)
    attempts: List[AttemptModel] = Field(default_factory=list)
    raw_answer: str = ""
    #: Files that changed since the draft was made: applying it would be refused.
    stale_files: List[str] = Field(default_factory=list)
    #: intent: Ducta's proof of the code against the intent (examples, types, rules on a
    #: sample), as :class:`ducta_server.intent.verify.VerifyResult` gives it.
    verification: Optional[Dict[str, Any]] = None
    #: blueprint: what the model designed, as Ducta read it (``None`` when it could not).
    blueprint: Optional[Dict[str, Any]] = None
    #: blueprint: the same, as the YAML Ducta reads.
    blueprint_yaml: str = ""
    #: blueprint: what Ducta's checks say deserves a second look (not errors).
    warnings: List[str] = Field(default_factory=list)
    #: extend: what it adds — nodes (with what they read and write), functions, datasets.
    added: Optional[Dict[str, Any]] = None


class ApplyRequest(BaseModel):
    force: bool = Field(default=False, description="Write even if the draft does not validate")


class ApplyResponse(BaseModel):
    draft_id: str
    files: List[str]
    committed: bool = False
