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

The specialists of the Horizon 1 journey (ADR 0006 §1). Each is registered by name in
:data:`SPECIALISTS`; a new one is a class and a registry line.

| Specialist | Model | Produces |
|---|---|---|
| explorer | no | ``source_facts``: datasets, columns, kinds, rows, keys, relationships |
| interpreter | yes | ``intent``: a checked intent draft (``ducta_server.intent``) |
| architect | yes | ``blueprint``: pipelines and datasets (Architect's design) |
| stage_configurator | yes | ``stage_plan``: declarative steps per node (Ducta stages) |
| reviewer | no | ``review``: each step in a sentence, proposed quality checks |
| runner | no | ``run_report``: each pipeline run by ``ducta start`` |
| sentinel | optional | ``diagnosis``: why a run failed, what to change |
| validator | no | ``validation_report``: the intent's result checked on the written data |
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from ducta_server.agents import engine_access
from ducta_server.agents.base import Context, Result

#: What a model sees of a dataset, at most.
_MAX_COLUMNS = 60


def _json_from(text: str) -> Dict[str, Any]:
    """The first JSON object in a model's answer (fenced or not)."""
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    raw = fenced.group(1) if fenced else text[text.find("{") : text.rfind("}") + 1]
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("the answer is not a JSON object")
    return data


def _ask(context: Context, system: str, prompt: str) -> str:
    from ducta_server.ai.providers import ChatMessage

    provider = context.require_model()
    feedback = ""
    if context.feedback:
        feedback = "\n\nEarlier attempts were sent back. Fix exactly this:\n- " + "\n- ".join(
            context.feedback
        )
    return str(provider.complete(system, [ChatMessage("user", prompt + feedback)]).text)


# ── explorer (no model) ─────────────────────────────────────────────────────


class Explorer:
    name = "explorer"
    description = (
        "Reads the project's source datasets: columns, kinds, rows, keys and relationships."
    )
    uses_model = False

    def run(self, context: Context) -> Result:
        from ducta_server.engine.edit import V2ProjectStore
        from ducta_server.understand.discovery import discover
        from ducta_server.understand.errors import UnderstandError
        from ducta_server.understand.profiles import measure

        store = V2ProjectStore.detect(context.project_root)
        if store is None:
            return Result(questions=["This folder is not a Ducta project."])
        catalog = store.project().catalog or {}
        names = sorted(n for n in catalog if n.startswith("sources.")) or sorted(catalog)
        datasets: Dict[str, Any] = {}
        profiles: Dict[str, Any] = {}
        skipped: Dict[str, str] = {}
        for name in names:
            try:
                profile = measure(context.project_root, context.env, name, sample_rows=10_000)
            except UnderstandError as e:
                skipped[name] = e.message
                continue
            profiles[name] = profile
            datasets[name] = {
                "rows": profile.get("row_count"),
                "columns": [
                    {"name": c["name"], "kind": c.get("kind"), "nulls": c.get("null_rate"),
                     "distinct": c.get("distinct_count"), "pii": bool(c.get("pii"))}
                    for c in profile.get("columns", [])[:_MAX_COLUMNS]
                ],
            }  # fmt: skip
        if not datasets:
            return Result(
                questions=["No source dataset can be read yet: add a source first (Sources)."]
                + [f"{k}: {v}" for k, v in skipped.items()]
            )
        found = discover(context.project_root, context.env, profiles)
        return Result(
            body={
                "datasets": datasets,
                "keys": {d: [k["columns"] for k in ks] for d, ks in found["keys"].items()},
                "relationships": [
                    {
                        k: r[k]
                        for k in (
                            "from_dataset",
                            "from_column",
                            "to_dataset",
                            "to_column",
                            "confidence",
                        )
                    }
                    for r in found["relationships"]
                ],
                "skipped": skipped,
            },
            summary=f"{len(datasets)} source dataset(s) read",
        )


# ── interpreter (model) ─────────────────────────────────────────────────────


def _facts_text(facts: Dict[str, Any]) -> str:
    lines = []
    for name, d in (facts.get("datasets") or {}).items():
        cols = ", ".join(f"{c['name']} ({c.get('kind')})" for c in d.get("columns", []))
        lines.append(f"- {name}: {d.get('rows')} rows; columns: {cols}")
    for r in facts.get("relationships") or []:
        lines.append(
            f"- {r['from_dataset']}.{r['from_column']} → {r['to_dataset']}.{r['to_column']}"
        )
    return "\n".join(lines)


class Interpreter:
    name = "interpreter"
    description = "Turns what the person wants into a checked intent draft."
    uses_model = True

    def run(self, context: Context) -> Result:
        from ducta_server.ai.drafts import save_draft
        from ducta_server.intent.draft import draft_intent

        request = (
            f"{context.request}\n\nThe data available (use these datasets as `from`):\n"
            f"{_facts_text(context.body('source_facts'))}"
        )
        if context.feedback:
            request += "\n\nA person or a check asked for this:\n- " + "\n- ".join(context.feedback)
        draft = draft_intent(
            context.project_root, request, context.require_model(), env=context.env
        )
        save_draft(context.project_root, draft)
        intent_files = {p: t for p, t in draft.files.items() if p.endswith(".intent.yaml")}
        return Result(
            body={"draft_id": draft.id, "ok": draft.ok, "files": intent_files,
                  "problems": draft.problems, "notes": draft.notes},
            summary=f"intent {', '.join(intent_files) or '(none)'}",
        )  # fmt: skip


# ── architect (model) ───────────────────────────────────────────────────────


class Architect:
    name = "architect"
    description = "Proposes the pipelines and datasets that produce the accepted intent."
    uses_model = True

    def run(self, context: Context) -> Result:
        from ducta_server.ai.agents.architect.design import NeedsAnswers, blueprint_of, design
        from ducta_server.ai.drafts import save_draft

        intent = context.body("intent")
        request = (
            f"{context.request}\n\nThe accepted intent:\n"
            + "\n".join(intent.get("files", {}).values())
            + f"\n\nSources:\n{_facts_text(context.body('source_facts'))}\n\n"
            "Each transform node will be configured as declarative steps (no Python): "
            "keep nodes to one clear purpose each."
        )
        try:
            draft = design(context.project_root, request, context.require_model(),
                           note="\n".join(context.feedback))  # fmt: skip
        except NeedsAnswers as e:
            return Result(questions=list(getattr(e, "questions", None) or [str(e)]))
        save_draft(context.project_root, draft)
        return Result(
            body={"draft_id": draft.id, "ok": draft.ok, "blueprint": blueprint_of(draft).to_dict()},
            summary=f"{len(blueprint_of(draft).pipelines)} pipeline(s) proposed",
        )


# ── stage configurator (model) ──────────────────────────────────────────────

CONFIGURATOR_SYSTEM = """\
You configure DUCTA pipelines as declarative steps. You never write code. You answer with
ONE JSON object and nothing else:

{"pipelines": {"<pipeline>": {"description": "...", "nodes": {"<node>": {
   "description": "...", "inputs": {"<param>": "<dataset>"}, "outputs": ["<dataset>"],
   "steps": [ <step>, ... ]}}}},
 "datasets": {"<dataset written by a node>": {"description": "..."}}}

A step is ONE of these (Spark SQL expressions; only columns that exist at that step):
  {"select": [cols]}  {"drop": [cols]}  {"rename": {old: new}}  {"cast": {col: type}}
  {"filter": "expr" | ["expr", ...]}   {"derive": {new_col: "expr"}}
  {"fill_nulls": {col: value}}
  {"join": {"with": "<input param>", "on": {left_col: right_col}, "how": "inner|left|right|full", "columns": [right cols]}}
  {"lookup": {"with": "<input param>", "on": {left_col: right_col}, "columns": [right cols]}}
  {"aggregate": {"by": [cols], "measures": {name: "sum(x)|count(*)|avg(x)|min(x)|max(x)"}}}
  {"deduplicate": {"keys": [cols], "order_by": ["col desc"]}}
  {"union": {"with": ["<input param>"]}}
  {"pivot": {"index": [cols], "column": col, "values": [v1, v2], "value": "sum(x)"}}
  {"unpivot": {"index": [cols], "columns": [cols], "name": "attribute", "value": "value"}}
  {"window": {"column": new, "function": "row_number()|sum(x)|lag(x)", "partition_by": [cols], "order_by": ["col"]}}
  {"split": {"column": col, "separator": ",", "into": [new cols]}}
  {"merge": {"columns": [cols], "into": new, "separator": " "}}
Types for cast: text, integer, double, decimal(p,s), date, timestamp, boolean.
The first step applies to the node's FIRST input. Every node writes exactly one output.
Read only the source datasets listed, or datasets an earlier node writes.
The intent's `produces` dataset must be written, with exactly the intent's columns.
"""


class StageConfigurator:
    name = "stage_configurator"
    description = "Configures each node of the design as declarative Ducta steps."
    uses_model = True

    def run(self, context: Context) -> Result:
        facts = context.body("source_facts")
        prompt = (
            f"Goal: {context.request}\n\nThe accepted intent:\n"
            + "\n".join(context.body("intent").get("files", {}).values())
            + "\n\nThe design (pipelines and datasets):\n"
            + json.dumps(context.body("blueprint").get("blueprint", {}), indent=1)[:12000]
            + f"\n\nSource datasets and their columns:\n{_facts_text(facts)}"
        )
        diagnosis = context.body("diagnosis")
        if diagnosis:
            prompt += f"\n\nThe last run failed: {json.dumps(diagnosis)[:3000]}"
        text = _ask(context, CONFIGURATOR_SYSTEM, prompt)
        try:
            plan = _json_from(text)
        except (ValueError, json.JSONDecodeError) as e:
            return Result(
                body={"invalid": f"The answer is not the JSON asked for: {e}", "raw": text[:4000]}
            )
        return Result(body=plan, summary=f"{len(engine_access.all_nodes(plan))} node(s) configured")


# ── reviewer (no model) ─────────────────────────────────────────────────────


def _intent_of(context: Context) -> Optional[Any]:
    from ducta_server.engine.compile import parse_intent

    files = context.body("intent").get("files") or {}
    for path, text in files.items():
        import yaml

        name = Path(path).name.replace(".intent.yaml", "")
        intent, _problems = parse_intent(name, yaml.safe_load(text))
        if intent is not None:
            return intent
    return None


class Reviewer:
    name = "reviewer"
    description = "Says each step in a sentence and proposes the quality checks of each output."
    uses_model = False

    def run(self, context: Context) -> Result:
        from ducta_server.design.describe import describe_stages

        plan = context.body("stage_plan")
        intent = _intent_of(context)
        nodes = engine_access.all_nodes(plan)
        cards: Dict[str, Any] = {}
        quality: Dict[str, Any] = {}
        findings: List[str] = []
        for name, node in nodes.items():
            cards[name] = {
                "description": node.get("description", ""),
                "inputs": node.get("inputs") or {},
                "outputs": node.get("outputs") or [],
                "sentences": describe_stages(node.get("steps") or []),
            }
            checks: Dict[str, Any] = {"empty_dataset": True}
            if intent is not None and intent.produces in (node.get("outputs") or []):
                not_null = [c for c, s in intent.columns.items() if s.not_null]
                if not_null:
                    checks["null_rate"] = {"columns": not_null, "threshold": 0.0}
                for c, s in intent.columns.items():
                    if s.min is not None or s.max is not None:
                        rng = {"column": c, **({"min": s.min} if s.min is not None else {}),
                               **({"max": s.max} if s.max is not None else {})}  # fmt: skip
                        checks.setdefault("range", rng)
                if intent.grain:
                    checks["duplicates"] = {
                        "columns": list(intent.grain),
                        "max_duplicate_rate": 0.0,
                    }
            quality[name] = {"checks": checks, "gate": {"max_errors": 0, "on_fail": "stop_all"}}
            if not node.get("description"):
                findings.append(f"node {name} has no description")
        return Result(
            body={"cards": cards, "quality": quality, "findings": findings},
            summary=f"{len(cards)} node(s) reviewed",
        )


# ── runner (no model) ───────────────────────────────────────────────────────


class Runner:
    name = "runner"
    description = "Runs the approved pipelines with Ducta, in dataset order."
    uses_model = False

    def run(self, context: Context) -> Result:
        from ducta_server.ai.agents.runs import run_pipeline

        plan = context.body("stage_plan")
        report: Dict[str, Any] = {}
        ok = True
        try:  # live sources' credentials, for the run's process only (ADR 0003 §4)
            from ducta_server.server.services.live_credentials import env_for_root

            extra = env_for_root(context.project_root, context.person.get("id"))
        except ImportError:
            extra = {}
        for pipeline in engine_access.pipeline_order(plan):
            outcome = run_pipeline(context.project_root, context.env, pipeline, timeout=3600,
                                   extra_env=extra)  # fmt: skip
            report[pipeline] = {"ok": outcome.ok, "exit_code": outcome.exit_code,
                                "output": outcome.output[-4000:]}  # fmt: skip
            if not outcome.ok:
                ok = False
                break
        certificate = engine_access.latest_certificate(context.project_root, context.env)
        body = {"ok": ok, "pipelines": report,
                "certificate": {k: certificate.get(k) for k in ("run_id", "status", "pipeline")} if certificate else None}  # fmt: skip
        return Result(body=body, unsuccessful=not ok, summary="ran" if ok else "a run failed")


# ── sentinel (diagnosis; model optional) ────────────────────────────────────


class SentinelSpecialist:
    name = "sentinel"
    description = "Says why a run failed and what to change, from the run's own record."
    uses_model = False

    def run(self, context: Context) -> Result:
        from ducta_server.runs.diagnosis import classify

        report = context.body("run_report")
        failed = {p: r for p, r in (report.get("pipelines") or {}).items() if not r.get("ok")}
        lines = []
        for pipeline, r in failed.items():
            output = str(r.get("output", ""))
            lines.append({"pipeline": pipeline, "kind": classify(output),
                          "error": output.strip().splitlines()[-1][:500] if output.strip() else ""})  # fmt: skip
        return Result(body={"failures": lines}, summary=f"{len(lines)} failure(s) diagnosed")


# ── validator (no model) ────────────────────────────────────────────────────


class Validator:
    name = "validator"
    description = "Checks the intent's result on the data the run wrote."
    uses_model = False

    def run(self, context: Context) -> Result:
        from ducta_server.data.locate import locate_dataset
        from ducta_server.data.query.errors import QueryError
        from ducta_server.data.query.reader import QueryReader, quote

        intent = _intent_of(context)
        checks: List[Dict[str, Any]] = []
        run = context.body("run_report")
        checks.append({"check": "the run succeeded", "passed": bool(run.get("ok")),
                       "detail": json.dumps(run.get("certificate") or {})})  # fmt: skip
        if intent is None:
            checks.append({"check": "an accepted intent", "passed": False, "detail": "none found"})
        else:
            try:
                files = locate_dataset(context.project_root, context.env, intent.produces)
                with QueryReader([files]) as reader:
                    rows = reader.count(0)
                    checks.append(
                        {
                            "check": f"{intent.produces} has rows",
                            "passed": rows > 0,
                            "detail": f"{rows} rows",
                        }
                    )
                    for name, spec in intent.columns.items():
                        present = name in reader.columns[0]
                        checks.append(
                            {"check": f"column {name} exists", "passed": present, "detail": ""}
                        )
                        if not present:
                            continue
                        q = quote(name)
                        if spec.not_null:
                            nulls = reader.select(f"SELECT count(*) FROM t0 WHERE {q} IS NULL", 1)[
                                1
                            ][0][0]
                            checks.append(
                                {
                                    "check": f"{name} is never empty",
                                    "passed": nulls == 0,
                                    "detail": f"{nulls} empty",
                                }
                            )
                        if spec.min is not None:
                            low = reader.select(
                                f"SELECT count(*) FROM t0 WHERE TRY_CAST({q} AS DOUBLE) < {float(spec.min)}",
                                1,
                            )[1][0][0]
                            checks.append(
                                {
                                    "check": f"{name} ≥ {spec.min}",
                                    "passed": low == 0,
                                    "detail": f"{low} below",
                                }
                            )
                        if spec.max is not None:
                            high = reader.select(
                                f"SELECT count(*) FROM t0 WHERE TRY_CAST({q} AS DOUBLE) > {float(spec.max)}",
                                1,
                            )[1][0][0]
                            checks.append(
                                {
                                    "check": f"{name} ≤ {spec.max}",
                                    "passed": high == 0,
                                    "detail": f"{high} above",
                                }
                            )
            except QueryError as e:
                checks.append(
                    {"check": f"{intent.produces} can be read", "passed": False, "detail": str(e)}
                )
        ok = all(c["passed"] for c in checks)
        return Result(body={"ok": ok, "checks": checks, "certificate": run.get("certificate")},
                      unsuccessful=not ok, summary="results hold" if ok else "results do not hold")  # fmt: skip


SPECIALISTS: Dict[str, Any] = {
    s.name: s
    for s in (
        Explorer(),
        Interpreter(),
        Architect(),
        StageConfigurator(),
        Reviewer(),
        Runner(),
        SentinelSpecialist(),
        Validator(),
    )  # fmt: skip
}


def register(specialist: Any) -> None:
    """Add a specialist (its ``name`` must be new)."""
    if specialist.name in SPECIALISTS:
        raise ValueError(f"a specialist named {specialist.name} exists")
    SPECIALISTS[specialist.name] = specialist
