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
under the License.SPDX-License-Identifier: Apache-2.0

What can go wrong while connecting data, said for the person who uploaded it.
"""

from __future__ import annotations

from ducta.gate.gateway.source_errors import LandError


class ConnectError(Exception):
    """A request CONNECT refuses or cannot do; ``status`` is the HTTP status it maps to."""

    status = 400

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        if status is not None:
            self.status = status


class FileRejected(ConnectError):
    """Not a file CONNECT accepts (type, signature, content)."""

    status = 415


class FileTooLarge(ConnectError):
    status = 413


class SourceNotFound(ConnectError):
    status = 404


class ConnectionFailed(ConnectError):
    """The database could not be reached or refused the login."""

    status = 400


class SecretsUnavailable(ConnectError):
    """No key to encrypt or decrypt credentials with."""

    status = 503


class RegistryUnavailable(ConnectError):
    """The server runs without a database: sources cannot be recorded."""

    status = 503


#: What CONNECT turns into an HTTP answer: its own refusals and Ducta's landing errors.
CONNECT_ERRORS = (ConnectError, LandError)


def status_of(error: BaseException) -> int:
    """The HTTP status of a CONNECT or landing error."""
    from ducta_server.error_status import http_status

    return http_status(error, default=400)


def message_of(error: BaseException) -> str:
    return str(getattr(error, "message", None) or error)
