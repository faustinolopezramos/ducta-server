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

Names a module exports without importing them until they are used (PEP 562).

``__getattr__, __dir__ = lazy_exports(__name__, _LAZY)`` in a module whose ``_LAZY`` maps
each public name to ``(module, attribute)`` (attribute ``None``: the module itself).
"""

from __future__ import annotations

import importlib
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

Lazy = Dict[str, Tuple[str, Optional[str]]]


def lazy_exports(
    module_name: str, lazy: Lazy
) -> Tuple[Callable[[str], Any], Callable[[], List[str]]]:
    """The ``__getattr__`` and ``__dir__`` of *module_name* for the names in *lazy*."""

    def __getattr__(name: str) -> Any:
        try:
            module, attr = lazy[name]
        except KeyError:
            raise AttributeError(f"module {module_name!r} has no attribute {name!r}") from None
        value = importlib.import_module(module)
        # Not cached: each import reads the name where it lives, as importing it from
        # there would (a name patched there, in a test, is the one returned).
        return value if attr is None else getattr(value, attr)

    def __dir__() -> List[str]:
        return sorted(set(vars(sys.modules[module_name])) | set(lazy))

    return __getattr__, __dir__
