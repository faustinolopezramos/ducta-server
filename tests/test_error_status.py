"""HTTP is the platform's: each Ducta error class gets its status here, the same answers
the engine's errors used to carry themselves."""

from __future__ import annotations

import ducta
import pytest
from ducta import engine_errors as core

from ducta_server.ai.errors import AIProviderError
from ducta_server.connect.errors import ConnectError, status_of
from ducta_server.data.query.errors import DatasetNotFound, QueryTooSlow
from ducta_server.error_status import http_status
from ducta_server.projects.store import errors as store
from ducta_server.trust.certification import CertificationError


@pytest.mark.parametrize(
    "error, status",
    [
        (core.ConfigurationError("x"), 400),
        (core.PipelineNotFoundError("p"), 404),
        (core.NodeNotFoundError("n"), 404),
        (core.ExecutionError("x"), 500),
        (core.DataError("x"), 422),
        (store.ConfigValidationError("x"), 400),
        (store.PipelineNotFoundError("x"), 404),
        (store.ConcurrencyError("x"), 409),
        (DatasetNotFound("x"), 404),
        (QueryTooSlow("x"), 504),
        (ducta.FileNotReadable("x"), 415),
        (ducta.StageError("x"), 400),
        (CertificationError("x"), 409),
    ],
)
def test_each_ducta_error_has_its_status(error, status):
    assert http_status(error) == status
    assert not hasattr(error, "http_status")  # the engine carries none


def test_the_platforms_own_errors_keep_theirs():
    assert http_status(AIProviderError("x")) == AIProviderError.http_status
    assert http_status(RuntimeError("x")) == 500
    assert status_of(ducta.SourceUnreachable("x")) == 400
    assert status_of(ConnectError("x", status=413)) == 413
