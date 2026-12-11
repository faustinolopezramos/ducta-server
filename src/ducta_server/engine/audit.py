"""
Copyright (C) 2024-2026 Faustino Lopez Ramos

This file is part of ducta.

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

Audit: what runs left behind — run certificates, dataset previews, freshness of
nodes, streams' journals and node states, MLOps (tracking, registry, serving, summary).
Certification and data freshness are in :mod:`ducta_server.trust`.

Part of :mod:`ducta_server.engine`, the engine adapter. Names resolve
on first use, so importing this module loads none of them.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

#: Public name → (module, attribute; None for the module itself).
_LAZY: Dict[str, Tuple[str, Optional[str]]] = {
    "candidate_runs_dirs": ("ducta_server.trust.certificates", "candidate_runs_dirs"),
    "certificates": ("ducta_server.trust.certificates", "certificates"),
    "env_stream_journal_dir": ("ducta_server.trust.certificates", "env_stream_journal_dir"),
    "latest_successful": ("ducta_server.trust.certificates", "latest_successful"),
    "load_run_certificate": ("ducta_server.trust.certificates", "load_run_certificate"),
    "PreviewUnavailable": ("ducta_server.data.dataset_preview", "PreviewUnavailable"),
    "dataset_location": ("ducta_server.data.dataset_preview", "dataset_location"),
    "preview": ("ducta_server.data.dataset_preview", "preview"),
    "read_frame": ("ducta_server.data.dataset_preview", "read_frame"),
    "sink_location": ("ducta_server.data.dataset_preview", "sink_location"),
    "tail_rows": ("ducta_server.data.dataset_preview", "tail_rows"),
    "freshness_dicts": ("ducta_server.projects.store.staleness", "freshness_dicts"),
    "node_freshness": ("ducta_server.projects.store.staleness", "node_freshness"),
    "find_stream_run": ("ducta.stream.journal", "find_run"),
    "summarize_stream_run": ("ducta.stream.journal", "summarize"),
    "derive_node_state": ("ducta.stream.node_state", "derive_node_state"),
    "finite_number": ("ducta.stream.node_state", "finite_number"),
    "node_names": ("ducta.stream.node_state", "node_names"),
    "mlops_exceptions": ("ducta.mlrun.exceptions", None),
    "run_summary": ("ducta.mlrun.summary", "run_summary"),
    "ModelRegistry": ("ducta.mlrun.model_registry", "ModelRegistry"),
    "ModelStage": ("ducta.mlrun.model_registry", "ModelStage"),
    "PromotionPolicy": ("ducta.mlrun.model_registry", "PromotionPolicy"),
    "ExperimentTracker": ("ducta.mlrun.experiment_tracking", "ExperimentTracker"),
    "RunStatus": ("ducta.mlrun.experiment_tracking", "RunStatus"),
    "ModelGarbageCollector": ("ducta.mlrun.gc", "ModelGarbageCollector"),
    "pinned_versions": ("ducta.mlrun.gc", "pinned_versions"),
    "ServingError": ("ducta.mlrun.serving", "ServingError"),
    "resolve_model": ("ducta.mlrun.serving", "resolve_model"),
    "LocalStorageBackend": ("ducta.mlrun.storage", "LocalStorageBackend"),
    "DEFAULT_REGISTRY_PATH": ("ducta.mlrun.config", "DEFAULT_REGISTRY_PATH"),
    "DEFAULT_TRACKING_PATH": ("ducta.mlrun.config", "DEFAULT_TRACKING_PATH"),
    "MLOpsConfig": ("ducta.mlrun.config", "MLOpsConfig"),
    "StorageBackendFactory": ("ducta.mlrun.config", "StorageBackendFactory"),
    "MLOpsValidationError": ("ducta.mlrun.validators", "ValidationError"),
}

__all__ = [
    "DEFAULT_REGISTRY_PATH",
    "DEFAULT_TRACKING_PATH",
    "ExperimentTracker",
    "LocalStorageBackend",
    "MLOpsConfig",
    "MLOpsValidationError",
    "ModelGarbageCollector",
    "ModelRegistry",
    "ModelStage",
    "PreviewUnavailable",
    "PromotionPolicy",
    "RunStatus",
    "ServingError",
    "StorageBackendFactory",
    "candidate_runs_dirs",
    "certificates",
    "dataset_location",
    "derive_node_state",
    "env_stream_journal_dir",
    "find_stream_run",
    "finite_number",
    "freshness_dicts",
    "latest_successful",
    "load_run_certificate",
    "mlops_exceptions",
    "node_freshness",
    "node_names",
    "pinned_versions",
    "preview",
    "read_frame",
    "resolve_model",
    "run_summary",
    "sink_location",
    "summarize_stream_run",
    "tail_rows",
]

if TYPE_CHECKING:  # what a type checker sees; at run time, :func:`__getattr__`
    from ducta.mlrun import exceptions as mlops_exceptions
    from ducta.mlrun.config import (
        DEFAULT_REGISTRY_PATH,
        DEFAULT_TRACKING_PATH,
        MLOpsConfig,
        StorageBackendFactory,
    )
    from ducta.mlrun.experiment_tracking import ExperimentTracker, RunStatus
    from ducta.mlrun.gc import ModelGarbageCollector, pinned_versions
    from ducta.mlrun.model_registry import ModelRegistry, ModelStage, PromotionPolicy
    from ducta.mlrun.serving import ServingError, resolve_model
    from ducta.mlrun.storage import LocalStorageBackend
    from ducta.mlrun.summary import run_summary
    from ducta.mlrun.validators import ValidationError as MLOpsValidationError
    from ducta.stream.journal import find_run as find_stream_run
    from ducta.stream.journal import summarize as summarize_stream_run
    from ducta.stream.node_state import derive_node_state, finite_number, node_names

    from ducta_server.data.dataset_preview import (
        PreviewUnavailable,
        dataset_location,
        preview,
        read_frame,
        sink_location,
        tail_rows,
    )
    from ducta_server.projects.store.staleness import freshness_dicts, node_freshness
    from ducta_server.trust.certificates import (
        candidate_runs_dirs,
        certificates,
        env_stream_journal_dir,
        latest_successful,
        load_run_certificate,
    )


def __getattr__(name: str) -> Any:
    try:
        module, attr = _LAZY[name]
    except KeyError:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from None
    value = importlib.import_module(module)
    # Not cached: each import reads the name where it lives, as importing it from there
    # would (a name patched there, in a test, is the one returned).
    return value if attr is None else getattr(value, attr)


def __dir__() -> List[str]:
    return sorted(set(globals()) | set(_LAZY))
