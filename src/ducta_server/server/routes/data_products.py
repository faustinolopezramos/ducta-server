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

Data products (Horizon 2): publish a certified output, ask about it (by plan
or in words) reading only it, its insights; a person's certification of a run, which
refreshes the dashboards; and whether Horizon 2's gate is met. The rules are
:mod:`ducta_server.analyst.products`; this module is HTTP.
"""

from __future__ import annotations

import asyncio
import os
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ducta_server.analyst import dashboards, products
from ducta_server.server.db.stores.analysis_store import AnalysisStore
from ducta_server.server.dependencies import CurrentUserDep, WorkspaceManagerDep, require_permission
from ducta_server.server.routes import analyst as analyst_routes
from ducta_server.server.routes.understand import _can_read_rows, _env, _http, _root

router = APIRouter(prefix="/projects", tags=["Data products"])
READ = [Depends(require_permission("pipeline.read"))]
PUBLISH = [Depends(require_permission("pipeline.write"))]
QUERY = [Depends(require_permission("analyst.query"))]
ASK = [Depends(require_permission("analyst.ask"))]
CERTIFY = [Depends(require_permission("run.certify"))]
store = AnalysisStore()


class ProductIn(BaseModel):
    dataset: str = Field(min_length=1, max_length=256)
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    owner: Optional[str] = Field(default=None, max_length=120)
    metrics: List[str] = Field(default_factory=list, max_length=50)
    dimensions: List[str] = Field(default_factory=list, max_length=50)
    freshness_hours: Optional[float] = Field(default=None, gt=0, le=24 * 366)
    env: str = Field(default="dev", max_length=64)


class PlanIn(BaseModel):
    plan: Dict[str, Any]
    env: str = Field(default="dev", max_length=64)


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    env: str = Field(default="dev", max_length=64)


class CertifyIn(BaseModel):
    run_id: str = Field(min_length=1, max_length=64)
    env: Optional[str] = Field(default=None, max_length=64)
    note: str = Field(default="", max_length=2000)


@contextmanager
def errors() -> Iterator[None]:
    """The analysis errors as HTTP: not certified is 409; the rest as UNDERSTAND's."""
    try:
        with _http():
            yield
    except products.NotCertified as e:
        raise HTTPException(status_code=409, detail=e.message) from e


async def _fresh(root: Any, env: str, dataset: str) -> Dict[str, Any]:
    return await asyncio.to_thread(products.freshness, root, env, dataset)


@router.get("/{project_id}/data-products", dependencies=READ, summary="Published data products")
async def list_products(
    project_id: str, manager: WorkspaceManagerDep, env: str = "dev"
) -> List[Dict[str, Any]]:
    root, env = _root(manager, project_id), _env(env)
    with errors():
        listed = await store.products(project_id)
    return [{**p, "freshness": await _fresh(root, env, p["dataset"])} for p in listed]


@router.post("/{project_id}/data-products", dependencies=PUBLISH, status_code=201,
             summary="Publish a certified output as a data product")  # fmt: skip
async def publish(
    project_id: str, body: ProductIn, manager: WorkspaceManagerDep, user: CurrentUserDep
) -> Dict[str, Any]:
    root = _root(manager, project_id)
    with errors():
        products.require_certified(body.dataset, await _fresh(root, _env(body.env), body.dataset))
        return await store.publish(project_id, body.dataset, body.name.strip(), {
            "description": body.description, "owner": body.owner or user.username, "metrics": body.metrics,
            "dimensions": body.dimensions, "freshness_hours": body.freshness_hours, "published_by": user.username,
        })  # fmt: skip


@router.delete("/{project_id}/data-products/{product_id}", dependencies=PUBLISH, status_code=204,
               summary="Unpublish a data product")  # fmt: skip
async def unpublish(project_id: str, product_id: str, manager: WorkspaceManagerDep) -> None:
    _root(manager, project_id)
    with errors():
        await store.set_product_status(project_id, product_id, "unpublished")


@router.post("/{project_id}/data-products/{product_id}/query", dependencies=QUERY,
             summary="Answer a plan over a data product (certified data only)")  # fmt: skip
async def query(
    project_id: str,
    product_id: str,
    body: PlanIn,
    manager: WorkspaceManagerDep,
    user: CurrentUserDep,
) -> Dict[str, Any]:
    root, env = _root(manager, project_id), _env(body.env)
    _can_read_rows(user, env, root)  # an answer is the data of its environment
    with errors():
        product = await store.product(project_id, product_id)
        fresh = await _fresh(root, env, product["dataset"])
        scope = await analyst_routes.scope_for(project_id, root, env, user)()
        return await asyncio.to_thread(products.answer_plan, product, body.plan, scope, fresh)


@router.post("/{project_id}/data-products/{product_id}/ask", dependencies=ASK,
             summary="A question in words about a data product (certified data only)")  # fmt: skip
async def ask(
    project_id: str,
    product_id: str,
    body: AskIn,
    manager: WorkspaceManagerDep,
    user: CurrentUserDep,
) -> Dict[str, Any]:
    from ducta_server.analyst.agents import AnalystContext, DataAnalyst
    from ducta_server.server.routes.goals import provider_factory
    from ducta_server.server.services import quotas

    await quotas.check(user, "questions")
    root, env = _root(manager, project_id), _env(body.env)
    _can_read_rows(user, env, root)
    with errors():
        product = await store.product(project_id, product_id)
        fresh = await _fresh(root, env, product["dataset"])
        products.require_certified(product["dataset"], fresh)
        provider = provider_factory()
        if provider is None:
            raise HTTPException(
                status_code=409,
                detail="Questions in words need a model (AI › Settings); ask by plan instead.",
            )
        scope = products.restrict(
            await analyst_routes.scope_for(project_id, root, env, user)(), product
        )
        answer = await asyncio.to_thread(
            DataAnalyst().answer, body.question, AnalystContext(scope=scope, provider=provider)
        )
        return products.with_provenance(answer, product, fresh)


@router.get("/{project_id}/data-products/{product_id}/insights", dependencies=QUERY,
            summary="Trends and anomalies of the product's metrics, with evidence")  # fmt: skip
async def insights(
    project_id: str,
    product_id: str,
    manager: WorkspaceManagerDep,
    user: CurrentUserDep,
    env: str = "dev",
) -> Dict[str, Any]:
    root, env = _root(manager, project_id), _env(env)
    _can_read_rows(user, env, root)
    with errors():
        product = await store.product(project_id, product_id)
        fresh = await _fresh(root, env, product["dataset"])
        scope = await analyst_routes.scope_for(project_id, root, env, user)()
        return await asyncio.to_thread(products.insights, product, scope, fresh)


@router.post("/{project_id}/certifications", dependencies=CERTIFY, status_code=201,
             summary="Certify a run's results (signed by Ducta), then refresh what reads them")  # fmt: skip
async def certify(
    project_id: str, body: CertifyIn, manager: WorkspaceManagerDep, user: CurrentUserDep
) -> Dict[str, Any]:
    from ducta_server.trust.certification import CertificationError, certify_run

    root = _root(manager, project_id)
    try:
        sealed = await asyncio.to_thread(certify_run, root, body.env, body.run_id,
                                         {"id": user.id, "username": user.username}, note=body.note)  # fmt: skip
    except CertificationError as e:
        raise HTTPException(status_code=409, detail=e.message) from e
    env = body.env or "dev"
    refreshed = await dashboards.refresh_all(store, project_id, root, env,
                                             analyst_routes.scope_for(project_id, root, env, user))  # fmt: skip
    return {"certification": sealed, "dashboards": refreshed}


@router.get(
    "/{project_id}/horizon2/gate",
    dependencies=READ,
    summary="Whether the builder's usability test is recorded as passed",
)
async def gate(project_id: str, manager: WorkspaceManagerDep) -> Dict[str, Any]:
    _root(manager, project_id)
    usability = os.environ.get("DUCTA_H2_USABILITY_PASSED", "").lower() in ("1", "true", "yes")
    return {
        "per_project_access": True,
        "builder_usability_test": usability,
        "met": usability,
        "note": "The builder's usability test with a non-programmer is recorded by "
        "setting DUCTA_H2_USABILITY_PASSED=true once passed.",
    }
