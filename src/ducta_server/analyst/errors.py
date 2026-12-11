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

What the analyst cannot answer or refuses to run, said for the person who asked.
"""

from __future__ import annotations

from typing import List, Optional

from ducta_server.understand.errors import UnderstandError


class Unsupported(UnderstandError):
    """The question names something the approved model does not define, or needs
    something not available yet. ``suggestions`` are close names that do exist."""

    status = 422

    def __init__(self, message: str, suggestions: Optional[List[str]] = None) -> None:
        super().__init__(message)
        self.suggestions = list(suggestions or [])


class Ambiguous(UnderstandError):
    """A word means two or more approved metrics: the person chooses, nothing picks one."""

    status = 409

    def __init__(self, term: str, options: List[str]) -> None:
        super().__init__(f"'{term}' may mean {', '.join(options)}. Which one?")
        self.term = term
        self.options = list(options)


class Refused(UnderstandError):
    """A query broke the safe-query contract (ADR 0002 §2) and was not run."""

    status = 422


class Forbidden(UnderstandError):
    """The question needs data the person may not see (personal data, for example)."""

    status = 403
