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

Edit: a project's files and settings, read and written through Ducta's validated
store — the project file, the catalog, pipelines, templates, governance, the code index,
environments, sources declared without secrets.

Part of :mod:`ducta_server.engine`, the engine adapter. Names resolve
on first use, so importing this module loads none of them.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

#: Public name → (module, attribute; None for the module itself).
_LAZY: Dict[str, Tuple[str, Optional[str]]] = {
    "project_files": ("ducta.setting.project.files", None),
    "load_file": ("ducta.setting.project.files", "load"),
    "load_yaml": ("ducta.setting.project.files", "load_yaml"),
    "NODE_TEMPLATES_DIR": ("ducta.setting.project.defaults", "NODE_TEMPLATES_DIR"),
    "PIPELINE_TEMPLATES_DIR": ("ducta.setting.project.defaults", "PIPELINE_TEMPLATES_DIR"),
    "template_param_values": ("ducta.setting.project.defaults", "template_param_values"),
    "PROJECT_FILE": ("ducta.setting.project.reader", "PROJECT_FILE"),
    "QUALITY_DIR": ("ducta.setting.project.reader", "QUALITY_DIR"),
    "QUALITY_PIPELINES_DIR": ("ducta.setting.project.reader", "QUALITY_PIPELINES_DIR"),
    "quality_files": ("ducta.setting.project.reader", "quality_files"),
    "read_project": ("ducta.setting.project.reader", "read_project"),
    "ModelRef": ("ducta.setting.project.schema", "ModelRef"),
    "PipelineFile": ("ducta.setting.project.schema", "PipelineFile"),
    "TransformNode": ("ducta.setting.project.schema", "TransformNode"),
    "json_schema": ("ducta.setting.project.schema", "json_schema"),
    "find_nearest_project": ("ducta.setting.project.context", "find_nearest_project"),
    "ml_plan": ("ducta.setting.project.inspect", "ml_plan"),
    "detect_workspace": ("ducta.setting.workspace", "detect_workspace"),
    "normalize_workspace_path": ("ducta.setting.workspace", "normalize_workspace_path"),
    "DEFAULT_ENVIRONMENTS": ("ducta.setting.environments", "DEFAULT_ENVIRONMENTS"),
    "compare_environments": ("ducta.setting.environment_compare", "compare_environments"),
    "effective_node_config": ("ducta.setting.node_effective_config", "effective_node_config"),
    "Problem": ("ducta.setting.problems", "Problem"),
    "parse_problems": ("ducta.setting.problems", "parse_problems"),
    "ConnectionSpec": ("ducta.setting.connections", "ConnectionSpec"),
    "IngestionService": ("ducta.setting.connections", "IngestionService"),
    "IngestionServiceError": ("ducta.setting.connections", "IngestionServiceError"),
    "read_dotenv": ("ducta.gate.gateway.credentials", "read_dotenv"),
    "store_errors": ("ducta_server.projects.store.errors", None),
    "DOC_FILES": ("ducta_server.projects.store.store", "DOC_FILES"),
    "V2ProjectStore": ("ducta_server.projects.store.store", "V2ProjectStore"),
    "dump_round_trip": ("ducta_server.projects.store.store", "dump_round_trip"),
    "load_round_trip": ("ducta_server.projects.store.store", "load_round_trip"),
    "restore_blank_lines": ("ducta_server.projects.store.store", "restore_blank_lines"),
    "round_trip_yaml": ("ducta_server.projects.store.store", "round_trip_yaml"),
    "style_of": ("ducta_server.projects.store.store", "style_of"),
    "sync_mapping": ("ducta_server.projects.store.store", "sync_mapping"),
    "workspace_stores": ("ducta_server.projects.store.store", "workspace_stores"),
    "ConcurrencyError": ("ducta_server.projects.store.errors", "ConcurrencyError"),
    "ConfigFileNotFoundError": ("ducta_server.projects.store.errors", "ConfigFileNotFoundError"),
    "ConfigValidationError": ("ducta_server.projects.store.errors", "ConfigValidationError"),
    "ConflictError": ("ducta_server.projects.store.errors", "ConflictError"),
    "ErrorCode": ("ducta_server.projects.store.errors", "ErrorCode"),
    "NodeNotFoundError": ("ducta_server.projects.store.errors", "NodeNotFoundError"),
    "NotFoundError": ("ducta_server.projects.store.errors", "NotFoundError"),
    "PipelineNotFoundError": ("ducta_server.projects.store.errors", "PipelineNotFoundError"),
    "ProjectAlreadyExistsError": (
        "ducta_server.projects.store.errors",
        "ProjectAlreadyExistsError",
    ),
    "ProjectNotFoundError": ("ducta_server.projects.store.errors", "ProjectNotFoundError"),
    "StoreError": ("ducta_server.projects.store.errors", "StoreError"),
    "SyntaxValidationError": ("ducta_server.projects.store.errors", "SyntaxValidationError"),
    "ValidationError": ("ducta_server.projects.store.errors", "ValidationError"),
    "WorkspaceNotFoundError": ("ducta_server.projects.store.errors", "WorkspaceNotFoundError"),
    "content_version": ("ducta_server.projects.store.fileops", "content_version"),
    "is_protected": ("ducta_server.engine.protection", "is_protected"),
    "protected_environments": ("ducta_server.engine.protection", "protected_environments"),
    "with_floor": ("ducta_server.engine.protection", "with_floor"),
    "RUN_REFERENCE": ("ducta_server.projects.store.code_index", "RUN_REFERENCE"),
    "build_code_index": ("ducta_server.projects.store.code_index", "build_code_index"),
    "code_folder": ("ducta_server.projects.store.code_index", "code_folder"),
    "module_file": ("ducta_server.projects.store.code_index", "module_file"),
    "top_level_functions": ("ducta_server.projects.store.code_index", "top_level_functions"),
    "TemplateFactory": ("ducta.console.templates", "TemplateFactory"),
    "TemplateGenerator": ("ducta.console.templates", "TemplateGenerator"),
    "TemplateType": ("ducta.console.templates", "TemplateType"),
    "TemplateCommand": ("ducta.console.template", "TemplateCommand"),
    "SecurityValidator": ("ducta.console.core", "SecurityValidator"),
    "COMMON_CHECK_PARAMS": ("ducta.check.core", "COMMON_CHECK_PARAMS"),
    "QUALITY_CHECKS_REGISTRY": ("ducta.check.core", "QUALITY_CHECKS_REGISTRY"),
}

__all__ = [
    "COMMON_CHECK_PARAMS",
    "ConcurrencyError",
    "ConfigFileNotFoundError",
    "ConfigValidationError",
    "ConflictError",
    "ConnectionSpec",
    "DEFAULT_ENVIRONMENTS",
    "DOC_FILES",
    "ErrorCode",
    "IngestionService",
    "IngestionServiceError",
    "ModelRef",
    "NODE_TEMPLATES_DIR",
    "NodeNotFoundError",
    "NotFoundError",
    "PIPELINE_TEMPLATES_DIR",
    "PROJECT_FILE",
    "PipelineFile",
    "PipelineNotFoundError",
    "Problem",
    "ProjectAlreadyExistsError",
    "ProjectNotFoundError",
    "QUALITY_CHECKS_REGISTRY",
    "QUALITY_DIR",
    "QUALITY_PIPELINES_DIR",
    "RUN_REFERENCE",
    "SecurityValidator",
    "StoreError",
    "SyntaxValidationError",
    "TemplateCommand",
    "TemplateFactory",
    "TemplateGenerator",
    "TemplateType",
    "TransformNode",
    "V2ProjectStore",
    "ValidationError",
    "WorkspaceNotFoundError",
    "build_code_index",
    "code_folder",
    "compare_environments",
    "content_version",
    "detect_workspace",
    "dump_round_trip",
    "effective_node_config",
    "find_nearest_project",
    "is_protected",
    "json_schema",
    "load_file",
    "load_round_trip",
    "load_yaml",
    "ml_plan",
    "module_file",
    "normalize_workspace_path",
    "parse_problems",
    "project_files",
    "protected_environments",
    "quality_files",
    "read_dotenv",
    "read_project",
    "restore_blank_lines",
    "round_trip_yaml",
    "store_errors",
    "style_of",
    "sync_mapping",
    "template_param_values",
    "top_level_functions",
    "with_floor",
    "workspace_stores",
]

if TYPE_CHECKING:  # what a type checker sees; at run time, :func:`__getattr__`
    from ducta.check.core import COMMON_CHECK_PARAMS, QUALITY_CHECKS_REGISTRY
    from ducta.console.core import SecurityValidator
    from ducta.console.template import TemplateCommand
    from ducta.console.templates import TemplateFactory, TemplateGenerator, TemplateType
    from ducta.gate.gateway.credentials import read_dotenv
    from ducta.setting.connections import ConnectionSpec, IngestionService, IngestionServiceError
    from ducta.setting.environment_compare import compare_environments
    from ducta.setting.environments import DEFAULT_ENVIRONMENTS
    from ducta.setting.node_effective_config import effective_node_config
    from ducta.setting.problems import Problem, parse_problems
    from ducta.setting.project import files as project_files
    from ducta.setting.project.context import find_nearest_project
    from ducta.setting.project.defaults import (
        NODE_TEMPLATES_DIR,
        PIPELINE_TEMPLATES_DIR,
        template_param_values,
    )
    from ducta.setting.project.files import load as load_file
    from ducta.setting.project.files import load_yaml
    from ducta.setting.project.inspect import ml_plan
    from ducta.setting.project.reader import (
        PROJECT_FILE,
        QUALITY_DIR,
        QUALITY_PIPELINES_DIR,
        quality_files,
        read_project,
    )
    from ducta.setting.project.schema import ModelRef, PipelineFile, TransformNode, json_schema
    from ducta.setting.workspace import detect_workspace, normalize_workspace_path

    from ducta_server.engine.protection import is_protected, protected_environments, with_floor
    from ducta_server.projects.store import errors as store_errors
    from ducta_server.projects.store.code_index import (
        RUN_REFERENCE,
        build_code_index,
        code_folder,
        module_file,
        top_level_functions,
    )
    from ducta_server.projects.store.errors import (
        ConcurrencyError,
        ConfigFileNotFoundError,
        ConfigValidationError,
        ConflictError,
        ErrorCode,
        NodeNotFoundError,
        NotFoundError,
        PipelineNotFoundError,
        ProjectAlreadyExistsError,
        ProjectNotFoundError,
        StoreError,
        SyntaxValidationError,
        ValidationError,
        WorkspaceNotFoundError,
    )
    from ducta_server.projects.store.fileops import content_version
    from ducta_server.projects.store.store import (
        DOC_FILES,
        V2ProjectStore,
        dump_round_trip,
        load_round_trip,
        restore_blank_lines,
        round_trip_yaml,
        style_of,
        sync_mapping,
        workspace_stores,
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
