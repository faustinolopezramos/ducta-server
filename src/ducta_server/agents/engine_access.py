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

What the agent system does to a project, always through Ducta: reading a dataset's
columns, checking and applying a stage plan, and finding the certificate of a run.
Applying is the runtime's (a gate's action, after a person approved), never a model's.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import yaml


def dataset_columns(project_root: Path, env: str, dataset: str) -> List[str]:
    """The columns of a written dataset, read by Ducta's query service."""
    from ducta_server.data.locate import locate_dataset
    from ducta_server.data.query.reader import QueryReader

    with QueryReader([locate_dataset(Path(project_root), env, dataset)]) as reader:
        return list(reader.columns[0])


def plan_order(nodes: Dict[str, Dict[str, Any]], available: List[str]) -> List[str]:
    """The nodes of a plan in the order their inputs exist; raises ``ValueError``."""
    written = set(available)
    pending = dict(nodes)
    order: List[str] = []
    while pending:
        ready = [n for n, s in pending.items() if set((s.get("inputs") or {}).values()) <= written]
        if not ready:
            missing = sorted(
                {d for s in pending.values() for d in (s.get("inputs") or {}).values()} - written
            )
            raise ValueError(f"no dataset exists or is written for: {', '.join(missing)}")
        for n in sorted(ready):
            order.append(n)
            written.update(pending.pop(n).get("outputs") or [])
    return order


def check_plan(
    project_root: Path, env: str, plan: Dict[str, Any], columns: Dict[str, List[str]]
) -> Tuple[List[str], Dict[str, List[str]]]:
    """``(problems, columns of every dataset the plan writes)``: every node's steps
    compiled by Ducta over the columns its inputs have (sources known, outputs computed)."""
    from ducta import StageError, compile_stages

    problems: List[str] = []
    known = dict(columns)
    nodes = all_nodes(plan)
    try:
        order = plan_order(nodes, list(known))
    except ValueError as e:
        # Say what may be read, not only what may not: a model answers with the same
        # names again when it is only told they are wrong.
        sources = ", ".join(sorted(known)) or "none"
        return [
            f"{e}. Read only the source datasets ({sources}) or a dataset an earlier node writes"
        ], known
    for name in order:
        spec = nodes[name]
        inputs = spec.get("inputs") or {}
        outputs = spec.get("outputs") or []
        if not isinstance(inputs, dict) or not inputs:
            problems.append(f"node {name}: 'inputs' is {{parameter: dataset}}")
            continue
        if len(outputs) != 1:
            problems.append(f"node {name}: a node writes exactly one output")
            continue
        unknown = [d for d in inputs.values() if d not in known]
        if unknown:
            # Written by a node whose steps did not compile: its columns are not known,
            # so this node cannot be checked until that one is fixed.
            problems.append(
                f"node {name}: reads {', '.join(unknown)}, which a node with problems writes; "
                "fix that node first"
            )
            continue
        try:
            compiled = compile_stages(
                spec.get("steps") or [], {p: known[d] for p, d in inputs.items()}
            )
        except StageError as e:
            problems.append(f"node {name}: {readable(e.message)}")
            continue
        known[outputs[0]] = compiled.columns
    return problems, known


#: Ducta names a refused function by its SQL parser's name; the model wrote another.
_PARSER_NAMES = {
    "TIME_STR_TO_TIME": (
        "date_format",
        "for a 'YYYY-MM' month use substr(col, 1, 7) or date_trunc('month', col)",
    ),
    "TS_OR_DS_TO_DATE": (
        "to_date, year() or month()",
        "use cast(col as date), date_trunc('month', col) or substr(col, 1, 7)",
    ),
    "PAD": ("lpad or rpad", "use substr or concat"),
}


def readable(message: str) -> str:
    """Ducta's *message*, with a parser's function name said as the model wrote it."""
    for internal, (written, instead) in _PARSER_NAMES.items():
        if f"function {internal} is not allowed" in message:
            return message.replace(
                f"the function {internal} is not allowed",
                f"the function {internal} ({written}) is not allowed: {instead}",
            )
    return message


def with_read_datasets(
    project_root: Path, env: str, plan: Dict[str, Any], columns: Dict[str, List[str]]
) -> Dict[str, List[str]]:
    """*columns* plus those of every project dataset the plan reads but neither has
    nor writes (a design may read what earlier pipelines wrote). One that cannot be
    read is left out: the check then says it does not exist."""
    nodes = all_nodes(plan)
    written = {d for n in nodes.values() for d in (n.get("outputs") or [])}
    read = {d for n in nodes.values() for d in ((n.get("inputs") or {}).values()
            if isinstance(n.get("inputs"), dict) else [])}  # fmt: skip
    out = dict(columns)
    for dataset in sorted(read - written - set(columns)):
        try:
            out[dataset] = dataset_columns(project_root, env, dataset)
        except Exception:  # noqa: BLE001 — not written yet, or not readable: said by the check
            continue
    return out


def all_nodes(plan: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Every node of every pipeline of a stage plan, by name."""
    out: Dict[str, Dict[str, Any]] = {}
    for pipe in (plan.get("pipelines") or {}).values():
        for name, node in ((pipe or {}).get("nodes") or {}).items():
            out[str(name)] = dict(node or {})
    return out


def pipeline_order(plan: Dict[str, Any]) -> List[str]:
    """Pipelines in the order their datasets are written."""
    pipes = plan.get("pipelines") or {}
    writes = {p: {d for n in (s.get("nodes") or {}).values() for d in (n.get("outputs") or [])}
              for p, s in pipes.items()}  # fmt: skip
    reads = {p: {d for n in (s.get("nodes") or {}).values() for d in (n.get("inputs") or {}).values()}
             for p, s in pipes.items()}  # fmt: skip
    order: List[str] = []
    pending = set(pipes)
    while pending:
        ready = sorted(
            p
            for p in pending
            if not (reads[p] & set().union(*(writes[q] for q in pending if q != p)))
        )
        if not ready:
            ready = sorted(pending)
        order.append(ready[0])
        pending.discard(ready[0])
    return order


def apply_plan(project_root: Path, plan: Dict[str, Any], quality: Dict[str, Any]) -> List[str]:
    """Write the plan into the project through Ducta's project store: its new datasets in
    the catalog, then one pipeline file per pipeline. Returns the files written."""
    from ducta_server.engine.edit import V2ProjectStore

    root = Path(project_root)
    store = V2ProjectStore.detect(root)
    if store is None:
        raise ValueError(f"{root} is not a Ducta project")
    catalog = store.project().catalog or {}
    new = {
        name: {"format": str(spec.get("format", "parquet")), **({"description": spec["description"]} if spec.get("description") else {})}
        for name, spec in (plan.get("datasets") or {}).items()
        if name not in catalog
    }  # fmt: skip
    if new:
        store.add_datasets(new, message="agents: datasets of the approved design")
    written = []
    for pname, pipe in (plan.get("pipelines") or {}).items():
        nodes = {}
        for nname, node in (pipe.get("nodes") or {}).items():
            body: Dict[str, Any] = {
                "description": node.get("description", ""),
                "inputs": dict(node.get("inputs") or {}),
                "outputs": list(node.get("outputs") or []),
                "steps": list(node.get("steps") or []),
            }
            if quality.get(nname):
                body["quality"] = quality[nname]
            nodes[nname] = body
        document = {
            "description": pipe.get("description", f"{pname}: built from an approved design"),
            "type": "batch",
            # Runs without --start-date/--end-date unless the design asks for a window.
            "requires_dates": bool(pipe.get("requires_dates", False)),
            "nodes": nodes,
        }
        text = yaml.safe_dump(document, sort_keys=False, allow_unicode=True)
        path = Path(store.pipelines_dir) / f"{pname}.yaml"
        store.write_text(path, "# Designed by the DUCTA agents and approved by a person.\n" + text)
        written.append(str(path.relative_to(root)))
    return written


def names_in_use(project_root: Path) -> Dict[str, Set[str]]:
    """The names of the project's nodes, pipelines and datasets: a new one is none of them."""
    from ducta_server.engine.edit import V2ProjectStore

    store = V2ProjectStore.detect(Path(project_root))
    if store is None:
        return {"nodes": set(), "pipelines": set(), "datasets": set()}
    project = store.project()
    pipelines = project.pipelines or {}
    nodes = [p.nodes or {} for p in pipelines.values()]
    outputs = {str(o) for ns in nodes for n in ns.values() for o in (n.outputs or [])}
    return {
        "nodes": {str(n) for ns in nodes for n in ns},
        "pipelines": {str(p) for p in pipelines},
        "datasets": {str(d) for d in (project.catalog or {})} | outputs,
    }


def latest_certificate(project_root: Path, env: str) -> Optional[Dict[str, Any]]:
    """The newest run certificate of the project in *env*."""
    from ducta import iter_certificate_dirs, load_certificate

    from ducta_server.engine.audit import candidate_runs_dirs

    newest: Optional[Tuple[float, Dict[str, Any]]] = None
    for _env, runs_dir in candidate_runs_dirs(Path(project_root), env):
        for _run_id, run_dir in iter_certificate_dirs(runs_dir):
            path = run_dir / "certificate.json"
            try:
                data = load_certificate(path)
            except Exception:  # noqa: BLE001 — a corrupt certificate is skipped
                continue
            stamp = path.stat().st_mtime
            if newest is None or stamp > newest[0]:
                newest = (stamp, data if isinstance(data, dict) else data.to_dict())
    return newest[1] if newest else None
