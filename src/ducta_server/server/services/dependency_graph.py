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

How a project's pipelines depend on each other: node-level edges through the datasets
they share, and which pipelines each one waits for.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

from pydantic import BaseModel, Field

from ducta_server.server.models.spec import pipeline_node_names


class DependencyEdge(BaseModel):
    from_pipeline: str
    from_node: str
    to_pipeline: str
    to_node: str
    dataset: Optional[str] = Field(
        default=None, description="Shared dataset name for dataset-derived edges"
    )
    kind: str = Field(description="'explicit' (node dependencies) or 'dataset' (output→input)")


def build_dependency_graph(
    project: Any, pipelines: Dict[str, Any]
) -> Tuple[Dict[str, List[str]], List[DependencyEdge]]:
    """Node-level edges across a project's pipelines, as the engine sees them.

    Returns ``(pipeline → node names, edges)``. The edges are Ducta's own graph
    (``ducta.project_graph``): a node's declared ``after`` (``explicit``, which hides
    a dataset edge between the same nodes) or a catalog dataset one node writes and
    another reads (``dataset``), within a pipeline or across two. *project* is the
    validated project (``validate_project``); *pipelines* the compiled pipeline specs.
    """
    from ducta import node_reads, node_writes, project_graph

    pipeline_nodes: Dict[str, List[str]] = {
        name: pipeline_node_names(spec)
        for name, spec in pipelines.items()
        if isinstance(spec, dict)
    }
    edges: List[DependencyEdge] = []
    seen: Set[Tuple[str, str, Optional[str]]] = set()

    def add_edge(
        src_pipe: str, src: str, dst_pipe: str, dst: str, dataset: Optional[str], kind: str
    ) -> None:
        key = (src, dst, dataset)
        if src == dst or key in seen:
            return
        seen.add(key)
        edges.append(
            DependencyEdge(
                from_pipeline=src_pipe,
                from_node=src,
                to_pipeline=dst_pipe,
                to_node=dst,
                dataset=dataset,
                kind=kind,
            )
        )

    graph = project_graph(project)["pipelines"]
    for pipe, entry in graph.items():
        for target, waits in entry["nodes"].items():
            for edge in waits:
                if edge["declared"]:
                    add_edge(pipe, edge["source"], pipe, target, None, "explicit")
                    continue
                for dataset in edge["datasets"]:
                    add_edge(pipe, edge["source"], pipe, target, dataset, "dataset")
        readers = project.pipelines[pipe].nodes
        for edge in entry["depends_on"]:
            writers = project.pipelines[edge["source"]].nodes
            for dataset in edge["datasets"]:
                writer = next(
                    (n for n, node in writers.items() if dataset in node_writes(node)), None
                )
                if writer is None:
                    continue
                for reader, node in readers.items():
                    if dataset in node_reads(node):
                        add_edge(edge["source"], writer, pipe, reader, dataset, "dataset")

    return pipeline_nodes, edges


def pipeline_depends_on(
    pipelines: Dict[str, Any], node_specs: Dict[str, Any]
) -> Dict[str, List[str]]:
    """The pipelines each pipeline waits for: what running it runs first.

    The engine's own answer (``merge_pipeline_depends_on``): the declared ``depends_on``
    and the ones it infers from the datasets that cross pipelines. Reading only the
    declared ones, the web app ran three pipelines without saying so.
    """
    from ducta import merge_pipeline_depends_on

    def as_declared(spec: Any) -> Dict[str, Any]:
        # The node repository lists nodes with ``inputs``/``outputs``; the engine infers
        # from ``input``/``output``, and without them it only saw what was declared.
        out = dict(spec) if isinstance(spec, dict) else {}
        for single, plural in (("input", "inputs"), ("output", "outputs")):
            value = out.get(plural)
            if single not in out and value:
                alone = isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict)
                out[single] = value[0] if alone else value
        return out

    specs = {name: spec for name, spec in pipelines.items() if isinstance(spec, dict)}
    merged = merge_pipeline_depends_on(
        {name: {**spec, "nodes": pipeline_node_names(spec)} for name, spec in specs.items()},
        {name: as_declared(spec) for name, spec in node_specs.items()},
    )
    return {name: [d for d in deps if d in specs and d != name] for name, deps in merged.items()}
