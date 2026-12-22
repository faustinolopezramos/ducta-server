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

The server's model: ``/ai/settings``, ``/ai/key`` and ``/ai/models``. Changing them needs
``ai.configure`` (admins). An API key goes in and never comes out.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query

from ducta_server.server.dependencies import (
    require_permission,
)
from ducta_server.server.routes._project_deps import ProjectServiceDep
from ducta_server.server.routes.ai.jobs import _project_root
from ducta_server.server.routes.ai.models import (
    AIKeyUpdate,
    AISettingsResponse,
    AISettingsUpdate,
    KeyInfo,
    ModelsResponse,
    ProviderInfo,
    StepModelInfo,
)

router = APIRouter(tags=["AI"])


def _providers() -> List[ProviderInfo]:
    from ducta_server.ai.config import PRESETS, AIConfig

    return [
        ProviderInfo(
            name=name,
            label=preset.label,
            local=AIConfig(provider=name, base_url=preset.base_url).is_local,
            needs_key=preset.api_key_env is not None,
            default_base_url=preset.base_url,
            default_model=preset.model,
            api_key_env=preset.api_key_env,
        )
        for name, preset in PRESETS.items()
    ]


def _step_info(config: Any, step: str) -> StepModelInfo:
    from ducta_server.ai.config import step_config
    from ducta_server.ai.errors import AIError
    from ducta_server.ai.secrets import resolve_key

    own = config.steps[step]
    try:
        used = step_config(config, step)
        key = resolve_key(used)
    except AIError as e:
        return StepModelInfo(**own, error=e.message)
    return StepModelInfo(
        **own,
        label=used.label,
        endpoint=used.endpoint,
        is_local=used.is_local,
        key=KeyInfo(present=bool(key.value), source=key.source, masked=key.masked),
    )


def _settings() -> AISettingsResponse:
    from ducta_server.ai.config import load_config
    from ducta_server.ai.errors import AIError
    from ducta_server.ai.secrets import keychain_available, resolve_key

    base = AISettingsResponse(
        configured=False, keychain_available=keychain_available(), providers=_providers()
    )
    try:
        config = load_config()
    except AIError as e:
        base.error = e.message
        return base
    key = resolve_key(config)
    return base.model_copy(
        update=dict(
            configured=True,
            provider=config.provider,
            label=config.label,
            model=config.model,
            endpoint=config.endpoint,
            base_url=config.base_url,
            api_key_env=config.api_key_env,
            effort=config.effort,
            max_attempts=config.max_attempts,
            timeout_seconds=config.timeout_seconds,
            max_output_tokens=config.max_output_tokens,
            steps={step: _step_info(config, step) for step in config.steps},
            is_local=config.is_local,
            key=KeyInfo(present=bool(key.value), source=key.source, masked=key.masked),
            error=None,
        )
    )


@router.get(
    "/ai/settings",
    response_model=AISettingsResponse,
    summary="The server's AI provider, model and key source",
    dependencies=[Depends(require_permission("ai.use"))],
)
async def get_ai_settings() -> AISettingsResponse:
    return await asyncio.to_thread(_settings)


#: Key variables the server may be told to read from the UI: a provider's own,
#: or one named for Ducta. Any other name could be a secret the host keeps for
#: something else (a database password), and the key is sent to the endpoint.
_KEY_ENV = re.compile(r"^DUCTA_AI_[A-Z0-9_]+\Z")


def _check_update(body: AISettingsUpdate) -> None:
    _check_key_variable(body)
    for own in (body.steps or {}).values():
        if own.api_key_env:
            named = AISettingsUpdate(
                provider=own.provider or body.provider, api_key_env=own.api_key_env
            )
            _check_key_variable(named)


def _check_key_variable(body: AISettingsUpdate) -> None:
    from ducta_server.ai.config import PRESETS
    from ducta_server.ai.errors import AIConfigError

    preset = PRESETS.get(body.provider)
    if preset is None:
        return  # build_config names the choices
    if body.api_key_env and not (
        body.api_key_env == preset.api_key_env or _KEY_ENV.match(body.api_key_env)
    ):
        allowed = " or ".join(
            x for x in (preset.api_key_env and f"{preset.api_key_env}", "DUCTA_AI_<NAME>") if x
        )
        raise AIConfigError(
            f"The key variable must be {allowed}: the server sends its value to the provider"
        )


def _check_endpoint(config: Any) -> None:
    from ducta_server.ai.errors import AIConfigError

    preset = config.preset
    if config.custom_endpoint and preset.api_key_env and config.api_key_env == preset.api_key_env:
        # OPENAI_API_KEY / ANTHROPIC_API_KEY are for their own endpoints only.
        raise AIConfigError(
            f"Another endpoint for {config.label} needs its own key: set api_key_env to a "
            "DUCTA_AI_<NAME> variable, or keep the key in the keychain for that endpoint"
        )


@router.put(
    "/ai/settings",
    response_model=AISettingsResponse,
    summary="Choose the server's AI provider and model",
    description="Kept in ~/.ducta/ai.toml on the server. Fields left out keep their value; "
    "a field sent as null goes back to the provider's default. Never takes a key: see "
    "PUT /ai/key.",
    dependencies=[Depends(require_permission("ai.configure"))],
)
async def put_ai_settings(body: AISettingsUpdate) -> AISettingsResponse:
    from ducta_server.ai.config import save_config, step_config, update_config

    _check_update(body)
    changes = body.model_dump(include=body.model_fields_set - {"provider"})

    def run() -> None:
        config = update_config(body.provider, changes)
        for used in [config, *(step_config(config, step) for step in config.steps)]:
            _check_endpoint(used)
        save_config(config)

    await asyncio.to_thread(run)
    return await asyncio.to_thread(_settings)


def _key_target(provider: Optional[str]) -> Tuple[str, Optional[str]]:
    """The provider and endpoint a key is for: the configured ones, or a preset's own."""
    from ducta_server.ai.config import PRESETS, load_config
    from ducta_server.ai.errors import AIConfigError, AIError

    try:
        config = load_config()
    except AIError:
        config = None
    name = provider or (config.provider if config else None)
    if not name or name not in PRESETS:
        raise AIConfigError(f"Unknown provider '{name}'")
    if config is not None and config.provider == name:
        return name, config.base_url
    return name, PRESETS[name].base_url


@router.put(
    "/ai/key",
    response_model=AISettingsResponse,
    summary="Keep an API key in the server's system keychain",
    description="The key is stored, never returned, and only ever sent to the endpoint it "
    "was stored for. A key in the provider's environment variable still wins over it.",
    dependencies=[Depends(require_permission("ai.configure"))],
)
async def put_ai_key(body: AIKeyUpdate) -> AISettingsResponse:
    from ducta_server.ai.secrets import store_key

    provider, base_url = await asyncio.to_thread(_key_target, body.provider)
    await asyncio.to_thread(store_key, provider, body.api_key, base_url)
    return await asyncio.to_thread(_settings)


@router.delete(
    "/ai/key",
    response_model=AISettingsResponse,
    summary="Remove the API key from the server's keychain",
    dependencies=[Depends(require_permission("ai.configure"))],
)
async def delete_ai_key(provider: Optional[str] = Query(default=None)) -> AISettingsResponse:
    from ducta_server.ai.secrets import delete_key

    name, base_url = await asyncio.to_thread(_key_target, provider)
    await asyncio.to_thread(delete_key, name, base_url)
    return await asyncio.to_thread(_settings)


@router.get(
    "/ai/models",
    response_model=ModelsResponse,
    summary="The models the configured provider serves (also a connection test)",
    dependencies=[Depends(require_permission("ai.use"))],
)
async def get_ai_models() -> ModelsResponse:
    from ducta_server.ai.config import load_config
    from ducta_server.ai.providers import make_provider

    def run() -> List[str]:
        return make_provider(load_config()).list_models()

    return ModelsResponse(models=await asyncio.to_thread(run))


@router.post(
    "/ai/models/test",
    response_model=ModelsResponse,
    summary="Test settings before saving them: the models that provider serves",
    description="Takes the same body as PUT /ai/settings and saves nothing. It reaches the "
    "endpoint given, so it needs ``ai.configure`` like saving it would.",
    dependencies=[Depends(require_permission("ai.configure"))],
)
async def test_ai_models(body: AISettingsUpdate) -> ModelsResponse:
    from ducta_server.ai.config import update_config
    from ducta_server.ai.providers import make_provider

    _check_update(body)
    changes = body.model_dump(include=body.model_fields_set - {"provider"})

    def run() -> List[str]:
        config = update_config(body.provider, changes)
        _check_endpoint(config)
        return make_provider(config).list_models()

    return ModelsResponse(models=await asyncio.to_thread(run))


@router.get(
    "/projects/{project_id}/ai/reviews/{pipeline}",
    summary="The last review of a whole pipeline, if there was one",
    dependencies=[
        Depends(require_permission("ai.use")),
        Depends(require_permission("pipeline.read")),
    ],
)
async def get_pipeline_review(
    project_id: str, pipeline: str, svc: ProjectServiceDep
) -> Dict[str, Any]:
    from ducta_server.ai.pipeline_review import load_pipeline_review

    root = _project_root(svc, project_id)
    found = await asyncio.to_thread(load_pipeline_review, root, pipeline)
    if found is None:
        raise HTTPException(status_code=404, detail=f"No review of {pipeline} yet")
    return found.to_dict()
