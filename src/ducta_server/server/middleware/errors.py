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

How errors become responses: Ducta's errors with the status
:mod:`ducta_server.error_status` gives them, the platform's own with theirs, validation
errors with their fields, and anything else as a 500 that hides internals.
"""

from __future__ import annotations

# Every global exception handler, in one place. Routes raise; this module
# decides the status code and the body. Every error body has the same shape —
# {"error", "message", "request_id", ...} — so a client (and a log search)
# never has to special-case which handler answered.
from typing import Any, Dict, Tuple, Type

from ducta import DuctaError as EngineError
from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from loguru import logger

from ducta_server.engine.audit import MLOpsValidationError
from ducta_server.engine.audit import mlops_exceptions as mlops_exc
from ducta_server.engine.edit import ErrorCode, StoreError
from ducta_server.error_status import http_status
from ducta_server.server.core.git_sync import GitSyncError

# MLOps errors → HTTP status. Anything not listed is a server fault (500) and
# its message is not echoed back to the client.
_MLOPS_STATUS: Tuple[Tuple[Tuple[Type[Exception], ...], int], ...] = (
    (
        (
            mlops_exc.ModelNotFoundError,
            mlops_exc.ExperimentNotFoundError,
            mlops_exc.RunNotFoundError,
            mlops_exc.ArtifactNotFoundError,
        ),
        404,
    ),
    (
        (
            mlops_exc.ModelVersionConflictError,
            mlops_exc.ConcurrencyError,
            mlops_exc.RunNotActiveError,
        ),
        409,
    ),
    (
        (
            mlops_exc.PromotionGateError,
            mlops_exc.ProtectedVersionError,
            mlops_exc.InvalidMetricError,
            mlops_exc.InvalidParameterError,
            mlops_exc.ArtifactValidationError,
            mlops_exc.SchemaValidationError,
            mlops_exc.RunLimitExceededError,
            mlops_exc.ConfigurationError,
            MLOpsValidationError,
        ),
        400,
    ),
)


def _mlops_status(exc: mlops_exc.MLOpsException) -> int:
    for types, status in _MLOPS_STATUS:
        if isinstance(exc, types):
            return status
    return 500


def _respond(
    request: Request,
    status_code: int,
    body: Dict[str, Any],
    headers: "Dict[str, str] | None" = None,
) -> JSONResponse:
    body["request_id"] = getattr(request.state, "request_id", None)
    return JSONResponse(status_code=status_code, content=body, headers=headers)


def _http_body(detail: Any) -> Dict[str, Any]:
    """An ``HTTPException``'s detail as the error envelope.

    A text detail is the message. A structured one (``{"problems": [...]}``) is sent as
    ``detail``, so a client can list what is wrong, with its own ``message`` or a
    general one: ``str()`` of a dict is no message for a person.
    """
    if not isinstance(detail, (dict, list)):
        return {"error": "HTTP_ERROR", "message": str(detail)}
    message = detail.get("message") if isinstance(detail, dict) else None
    return {
        "error": "HTTP_ERROR",
        "message": message if isinstance(message, str) and message else "The request has problems",
        "detail": jsonable_encoder(detail),
    }


def _internal_error(request: Request, exc: Exception) -> JSONResponse:
    logger.bind(request_id=getattr(request.state, "request_id", None), path=request.url.path).opt(
        exception=exc
    ).error("Unhandled exception: {exc}", exc=exc)
    return _respond(
        request, 500, {"error": "INTERNAL_ERROR", "message": "An unexpected error occurred."}
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach every global exception handler to *app*."""

    @app.exception_handler(HTTPException)
    async def _http(request: Request, exc: HTTPException) -> JSONResponse:
        # The headers the route set (``Retry-After`` on a 429, ``WWW-Authenticate`` on a 401)
        # are part of the answer: they were dropped.
        return _respond(
            request,
            exc.status_code,
            _http_body(exc.detail),
            headers=dict(exc.headers) if exc.headers else None,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        return _respond(
            request,
            422,
            {
                "error": "VALIDATION_ERROR",
                "message": "Request validation failed",
                # Pydantic puts the validator's own exception object in
                # `ctx`; left as-is it is not JSON-serializable and turned
                # every custom-validator 422 into a 500.
                "detail": jsonable_encoder(exc.errors(), custom_encoder={Exception: str}),
            },
        )

    @app.exception_handler(StoreError)
    async def _ducta(request: Request, exc: StoreError) -> JSONResponse:
        logger.bind(
            request_id=getattr(request.state, "request_id", None),
            error_code=exc.error_code,
            path=request.url.path,
        ).warning("StoreError: {message}", message=exc.message)
        return _respond(request, http_status(exc), exc.to_dict())

    # Engine errors (`ducta.core`) are not StoreError subclasses. Their status is this
    # platform's (ducta_server.error_status): 404 for an unknown pipeline, 400 for bad
    # config, 422 for data that failed its checks.
    @app.exception_handler(EngineError)
    async def _engine(request: Request, exc: EngineError) -> JSONResponse:
        logger.bind(
            request_id=getattr(request.state, "request_id", None),
            error=type(exc).__name__,
            path=request.url.path,
        ).warning("Engine error: {message}", message=exc.message)
        return _respond(request, http_status(exc), exc.to_dict())

    @app.exception_handler(mlops_exc.MLOpsException)
    async def _mlops(request: Request, exc: mlops_exc.MLOpsException) -> JSONResponse:
        status = _mlops_status(exc)
        if status == 500:
            return _internal_error(request, exc)
        return _respond(request, status, {"error": exc.error_code.value, "message": exc.message})

    @app.exception_handler(GitSyncError)
    async def _git_sync(request: Request, exc: GitSyncError) -> JSONResponse:
        return _respond(
            request,
            400,
            {"error": ErrorCode.GIT_ERROR.value, "message": f"Git operation failed: {exc}"},
        )

    # The errors of a domain that knows its own HTTP status, answered the way a route's
    # `HTTPException` is: one place instead of a translator in every router.
    from ducta_server.connect.errors import CONNECT_ERRORS, message_of, status_of
    from ducta_server.server.db.stores.member_store import MemberError
    from ducta_server.understand import semantic
    from ducta_server.understand.errors import UnderstandError

    def _as_http(request: Request, status: int, detail: Any) -> JSONResponse:
        return _respond(request, status, _http_body(detail))

    async def _connect(request: Request, exc: Exception) -> JSONResponse:
        return _as_http(request, status_of(exc), message_of(exc))

    for error in CONNECT_ERRORS:
        app.add_exception_handler(error, _connect)

    @app.exception_handler(UnderstandError)
    async def _understand(request: Request, exc: UnderstandError) -> JSONResponse:
        return _as_http(request, exc.status, exc.message)

    @app.exception_handler(semantic.InvalidBody)
    async def _invalid_body(request: Request, exc: semantic.InvalidBody) -> JSONResponse:
        return _as_http(request, 422, {"problems": exc.problems})

    @app.exception_handler(MemberError)
    async def _member(request: Request, exc: MemberError) -> JSONResponse:
        return _as_http(request, exc.status, exc.message)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        return _internal_error(request, exc)
