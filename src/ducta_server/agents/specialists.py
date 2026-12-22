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

The specialists of the Horizon 1 journey. Each is registered by name in
:data:`SPECIALISTS`; a new one is a class and a registry line.

| Specialist | Model | Produces |
|---|---|---|
| explorer | no | ``source_facts``: datasets, columns, kinds, rows, keys, relationships |
| interpreter | yes | ``intent``: a checked intent draft (``ducta_server.intent``) |
| architect | if needed | ``blueprint``: pipelines and datasets; by code when a recipe fits |
| stage_configurator | if needed | ``stage_plan``: the recipe's choices, or each node's steps |
| reviewer | no | ``review``: each step in a sentence, proposed quality checks |
| runner | no | ``run_report``: each pipeline run by ``ducta start`` |
| sentinel | optional | ``diagnosis``: why a run failed, what to change |
| validator | no | ``validation_report``: the intent's result checked on the written data |
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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
    from ducta_server.ai.policy import require_allowed
    from ducta_server.ai.providers import ChatMessage

    provider = context.require_model()
    config = getattr(provider, "config", None)
    if config is not None:  # the project's say over what is sent to which model
        require_allowed(context.project_root, config)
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
            entry = catalog.get(name)
            datasets[name] = {
                # Its format, so no model asks what the code already knows.
                "format": entry.get("format") if isinstance(entry, dict) else None,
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
        fmt = f" {d['format']} file," if d.get("format") else ""
        lines.append(f"- {name}:{fmt} {d.get('rows')} rows; columns: {cols}")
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
        corrections: List[str] = []
        doubts: List[str] = []
        if draft.ok:
            for path, text in list(draft.files.items()):
                if path.endswith(".intent.yaml"):
                    draft.files[path], notes = _with_right_sums(text, path, context)
                    corrections += notes
                    doubts += _unfollowed(draft.files[path], path, context)
        save_draft(context.project_root, draft)
        intent_files = {p: t for p, t in draft.files.items() if p.endswith(".intent.yaml")}
        return Result(
            # A doubt sends the draft back while there are attempts; then a person judges it.
            body={"draft_id": draft.id, "ok": draft.ok and (not doubts or context.last_attempt),
                  "files": intent_files,
                  "problems": draft.problems + [{"severity": "error", "message": d} for d in doubts], "notes": draft.notes,
                  "corrections": corrections},
            summary="The result wanted is drafted: check its columns and examples."
            if intent_files
            else "No result could be drafted.",
        )  # fmt: skip


def _with_right_sums(text: str, path: str, context: Context) -> Tuple[str, List[str]]:
    """The drafted intent with the arithmetic of its examples done by code, and what that
    changed: said to the person who approves it."""
    import yaml

    from ducta_server.agents.skeleton import corrected
    from ducta_server.intent.spec import parse_intent

    data = yaml.safe_load(text)
    intent, _ = parse_intent(Path(path).name.removesuffix(".intent.yaml"), data)
    fixes, notes = corrected(intent, context.request, _relations(context)) if intent else ({}, [])
    if not fixes:
        return text, []
    for example in data["examples"]:
        example["expect"] = fixes.get(str(example.get("name")), example.get("expect"))
    block = yaml.safe_dump({"examples": data["examples"]}, sort_keys=False, allow_unicode=True)
    # Only that block is rewritten: the rest keeps its comments and layout.
    changed = re.sub(r"(?ms)^examples:.*?(?=^[A-Za-z_]+:|\Z)", lambda _: block, text, count=1)
    return changed, notes


def _unfollowed(text: str, path: str, context: Context) -> List[str]:
    """The examples that the words' own rule does not give, with the rows it gives instead."""
    import yaml

    from ducta_server.agents.skeleton import by_words, solve, steps_of
    from ducta_server.intent.spec import parse_intent
    from ducta_server.intent.verify import difference, verify_plan

    intent, _ = parse_intent(Path(path).name.removesuffix(".intent.yaml"), yaml.safe_load(text))
    if intent is None or solve(intent, context.request, _relations(context)):
        return []
    recipe = by_words(intent, context.request, _relations(context))
    if recipe is None:
        return []
    node = {"inputs": {p: intent.inputs[p] for p in _main_first(intent, recipe.main)},
            "outputs": [intent.produces], "steps": steps_of(recipe, intent)}  # fmt: skip
    result = verify_plan(intent, {"result": node})
    return [
        f"Example '{ex.name}': its expected rows do not follow from its given rows. Computed "
        f"from them: {difference(intent, ex)}. Correct `expect`, or say the missing rule in `want`"
        for ex in result.examples
        if not ex.ok
    ]


# ── architect (model) ───────────────────────────────────────────────────────


class Architect:
    name = "architect"
    description = "Proposes the pipelines and datasets that produce the accepted intent."
    uses_model = True

    def run(self, context: Context) -> Result:
        made = self._by_code(context)
        return made if made is not None else self._by_model(context)

    def _by_code(self, context: Context) -> Optional[Result]:
        """The design of an intent a recipe can say (:mod:`ducta_server.agents.skeleton`):
        with its steps when the examples and the words settle them, else its shape only."""
        from ducta_server.agents import skeleton

        intent = _intent_of(context)
        if context.feedback or intent is None or not skeleton.supported(intent):
            return None
        found = skeleton.solve(intent, context.request, _relations(context))
        # Not solved: the shape alone, one node that writes the result.
        recipe = found.recipe if found else skeleton.Recipe(main=next(iter(intent.inputs)))
        plan = _plan(context, intent, recipe)
        assumptions = found.assumptions if found else []
        body: Dict[str, Any] = {
            "ok": True,
            "by": "code",
            "shape": "recipe",
            "blueprint": skeleton.blueprint_of_plan(plan, intent, assumptions),
        }
        if found:
            body.update(plan=plan, recipe=recipe.to_dict())
        said = "with its steps, proved on the examples" if found else "its steps come next"
        return Result(body=body, by_code=True, summary=f"1 pipeline designed by code, {said}")

    def _by_model(self, context: Context) -> Result:
        from ducta_server.agents.architect.design import NeedsAnswers, blueprint_of, design
        from ducta_server.ai.drafts import save_draft
        from ducta_server.ai.errors import AIConfigError

        intent = context.body("intent")
        request = (
            f"{context.request}\n\nThe accepted intent:\n"
            + "\n".join(intent.get("files", {}).values())
            + f"\n\nSources:\n{_facts_text(context.body('source_facts'))}\n\n"
            "Each transform node will be configured as declarative steps (no Python): "
            "keep nodes to one clear purpose each.\n\nDo not ask questions: the sources, their "
            "columns and the result wanted are above, and a person approved them. Where a "
            "detail is not said, choose the plain option and write it under `assumptions`."
        )
        produces = _produces(intent)
        if produces:
            request += (
                f"\n\nThe last node writes `{produces}`, the intent's dataset. It is declared "
                "already: write it from that node and leave it out of `datasets`. Read only the "
                "sources above or datasets an earlier node writes."
            )
        try:
            # No person waits for the model's questions here: it assumes and says so.
            draft = design(context.project_root, request, context.require_model(),
                           note="\n".join(context.feedback), ask=False)  # fmt: skip
        except NeedsAnswers as e:
            return Result(questions=list(getattr(e, "questions", None) or [str(e)]))
        save_draft(context.project_root, draft)
        problems = [
            str(p.get("message", p))
            for p in draft.problems or []
            if isinstance(p, dict) and p.get("severity", "error") == "error"
        ]
        try:
            blueprint = blueprint_of(draft)
        except AIConfigError as e:
            # An answer with no readable blueprint goes back to the model with the reason,
            # like any other problem; it does not end the step.
            return Result(body={"draft_id": draft.id, "ok": False,
                                "problems": problems[:10] or [str(e)]})  # fmt: skip
        return Result(
            body={
                "draft_id": draft.id,
                "ok": draft.ok,
                "problems": problems[:10],
                "blueprint": blueprint.to_dict(),
            },  # fmt: skip
            summary=f"{len(blueprint.pipelines)} pipeline(s) proposed",
        )


def _relations(context: Context) -> List[Dict[str, Any]]:
    return list(context.body("source_facts").get("relationships") or [])


def _plan(context: Context, intent: Any, recipe: Any) -> Dict[str, Any]:
    """*recipe* as a plan whose names nobody uses (but the intent's own dataset)."""
    from ducta_server.agents.skeleton import plan_of

    return plan_of(recipe, intent, **engine_access.names_in_use(context.project_root))


def _produces(intent: Dict[str, Any]) -> str:
    """The dataset the accepted intent produces ("" when it says none)."""
    import yaml

    for text in (intent.get("files") or {}).values():
        try:
            data = yaml.safe_load(text) or {}
        except yaml.YAMLError:
            continue
        if isinstance(data, dict) and isinstance(data.get("produces"), str):
            return str(data["produces"])
    return ""


# ── stage configurator (model) ──────────────────────────────────────────────

#: The steps a node may have, and what Ducta's expressions take: in every prompt that asks
#: for steps or expressions.
STEPS_HELP = """\
A step is ONE of these (Spark SQL expressions; only columns that exist at that step):
  {"select": [cols]}  {"drop": [cols]}  {"rename": {old: new}}  {"cast": {col: type}}
  {"filter": "expr" | ["expr", ...]}   {"derive": {new_col: "expr"}}
  {"fill_nulls": {col: value}}
  {"join": {"with": "<input param>", "on": {"<column here>": "<column of that input>"}, "how": "inner|left|right|full", "columns": [right cols]}}
  {"lookup": {"with": "<input param>", "on": {"<column here>": "<column of that input>"}, "columns": [right cols]}}
  {"aggregate": {"by": [cols], "measures": {name: "sum(x)|count(*)|avg(x)|min(x)|max(x)"}}}
  {"deduplicate": {"keys": [cols], "order_by": ["col desc"]}}
  {"union": {"with": ["<input param>"]}}
  {"pivot": {"index": [cols], "column": col, "values": [v1, v2], "value": "sum(x)"}}
  {"unpivot": {"index": [cols], "columns": [cols], "name": "attribute", "value": "value"}}
  {"window": {"column": new, "function": "row_number()|sum(x)|lag(x)", "partition_by": [cols], "order_by": ["col"]}}
  {"split": {"column": col, "separator": ",", "into": [new cols]}}
  {"merge": {"columns": [cols], "into": new, "separator": " "}}
Types for cast: text, integer, double, decimal(p,s), date, timestamp, boolean.
"""
EXPRESSIONS_HELP = """\
Dates may come as text. The month as a date: cast(date_trunc('month', cast(col as date)) as date);
as 'YYYY-MM': substr(cast(col as text), 1, 7). Not available: date_format, to_date, year(),
month(), lpad, rpad.
A share of the rows, as an aggregate: avg(case when status = 'x' then 1.0 else 0.0 end).
"""

NODE_SYSTEM = (
    """\
You configure ONE node of a DUCTA pipeline as declarative steps. You never write code. You
answer with ONE JSON object and nothing else: {"steps": [ <step>, ... ]}

"""
    + STEPS_HELP
    + EXPRESSIONS_HELP
    + """\
The first step applies to the node's FIRST input. The last step leaves exactly the columns
asked for.
"""
)

RECIPE_SYSTEM = (
    """\
You choose how a table is computed. You never write code. You answer with ONE JSON object
and nothing else, with only these fields (leave out the ones that do not apply):

{"main": "<the input each row starts from>",
 "joins": [{"with": "<another input>", "on": {"<main column>": "<its column>"}, "how": "left|inner", "columns": ["<columns to bring>"]}],
 "filters": ["<condition a row must meet to count>"],
 "unique": ["<columns that make two rows the same one: later repeats are dropped>"],
 "keep": ["<which of those rows stays>, e.g. updated_at desc"],
 "derive": {"<new column>": "<expression on one row>"},
 "measures": {"<result column>": "sum(x)|count(*)|count(distinct x)|avg(x)|min(x)|max(x)|sum(x * y)"},
 "top": {"n": 3, "order_by": ["<result column> desc"]}}

They apply in this order: unique, joins, filters, derive, then group by the grain with
`measures`, then top. Grouping is done for you. Without `measures` each row is kept.
"""
    + EXPRESSIONS_HELP
)

#: Times a model corrects one answer inside an attempt, seeing what its last one gave.
_TRIES = 3


class StageConfigurator:
    name = "stage_configurator"
    description = "Configures each node of the design as declarative Ducta steps."
    uses_model = True

    def run(self, context: Context) -> Result:
        design = context.body("blueprint")
        again = bool(context.feedback or context.body("diagnosis"))
        if design.get("plan") and not again:
            # The steps came with the design, proved on the examples.
            plan = dict(design["plan"])
            nodes = len(engine_access.all_nodes(plan))
            return Result(body=plan, by_code=True, summary=f"{nodes} node(s) configured by code")
        # The last attempt writes free steps: the recipe may not be able to say this one.
        if design.get("shape") == "recipe" and not (context.last_attempt and context.attempts > 1):
            return self._recipe(context)
        return self._nodes(context)

    # ── a recipe: a few choices ──────────────────────────────────────────

    def _recipe(self, context: Context) -> Result:
        from dataclasses import replace

        from ducta_server.agents.skeleton import Recipe, steps_of, unasked_duplicates

        intent = _intent_of(context)
        if intent is None:
            return Result(body={"invalid": "there is no intent to configure"})
        inputs = {p: _given_columns(intent, p) for p in intent.inputs}
        rest = [c for c in intent.columns if c not in intent.grain]
        prompt = (
            f"Goal: {context.request}\n\nThe result wanted: {intent.want}\n"
            f"Its grain (one row per): {', '.join(intent.grain) or 'row'}\n"
            f"Its other columns: {', '.join(rest)}\n\nThe inputs and their columns:\n"
            + "\n".join(f"- {p}: {', '.join(cols)}" for p, cols in inputs.items())
            + "\n\nExamples (rows in, rows out):\n"
            + _examples_text(intent)
            + _current_steps(context)
        )

        def read(text: str) -> Dict[str, Any]:
            recipe = Recipe.from_dict(_json_from(text))
            if recipe.main not in intent.inputs:
                raise ValueError(f"`main` is one of: {', '.join(intent.inputs)}")
            strange = [str(j["with"]) for j in recipe.joins if j["with"] not in intent.inputs]
            if strange:
                raise ValueError(f"`joins` names {', '.join(strange)}, which is not an input")
            known = set(inputs[recipe.main]) | set(recipe.derive)
            for j in recipe.joins:
                known |= set(j.get("columns") or inputs[str(j["with"])])
            lost = [c for c in intent.grain if c not in known]
            if lost:
                raise ValueError(f"`derive` must make {', '.join(lost)}: no input has it")
            unmade = [c for c in rest if c not in recipe.measures] if recipe.measures else [c for c in rest if c not in known]  # fmt: skip
            if unmade:
                raise ValueError(f"`measures` must give {', '.join(unmade)}")
            return {"recipe": recipe, "steps": steps_of(recipe, intent)}

        def check(answer: Dict[str, Any]) -> List[str]:
            return _check_result(
                intent, answer["steps"], _main_first(intent, answer["recipe"].main)
            )

        answer, problems = _converse(context, RECIPE_SYSTEM, prompt, read, check)
        if answer is None:
            return Result(body={"invalid": "; ".join(problems)})
        recipe = answer["recipe"]
        said = f"{context.request} {intent.want}"
        if recipe.unique and unasked_duplicates(answer["steps"], said) != answer["steps"]:
            plain = replace(recipe, unique=(), keep=())
            if not check({"recipe": plain, "steps": steps_of(plain, intent)}):
                recipe = plain
        plan = _plan(context, intent, recipe)
        return Result(body=plan, summary=f"{len(engine_access.all_nodes(plan))} node(s) configured")

    # ── node by node ─────────────────────────────────────────────────────

    def _nodes(self, context: Context) -> Result:
        """Each node of the design in the order of its data: its steps are compiled and run on
        the examples before the next one is asked for, so a mistake is met where it is made."""
        from ducta_server.agents.skeleton import unasked_duplicates

        intent = _intent_of(context)
        blueprint = context.body("blueprint").get("blueprint") or {}
        facts = context.body("source_facts")
        sources = {n: [c["name"] for c in d.get("columns", [])]
                   for n, d in (facts.get("datasets") or {}).items()}  # fmt: skip
        known = engine_access.with_read_datasets(
            context.project_root, context.env, blueprint, sources
        )
        nodes = engine_access.all_nodes(blueprint)
        try:
            order = engine_access.plan_order(nodes, list(known))
        except ValueError as e:
            return Result(body={"invalid": f"the design cannot be followed: {e}"})
        frames = _example_frames(intent)
        done: Dict[str, List[Any]] = {}
        contracts = blueprint.get("datasets") or {}
        for name in order:
            node = nodes[name]
            inputs = dict(node.get("inputs") or {})
            output = next(iter(node.get("outputs") or []), "")
            final = intent is not None and output == intent.produces
            wanted = (
                list(intent.columns)  # type: ignore[union-attr]
                if final
                else [str(c) for c in (contracts.get(output) or {}).get("columns") or []]
            )
            prompt = (
                f"Goal: {context.request}\n\nThis node: {name}. "
                f"{node.get('description', '')} {node.get('logic', '')}\n"
                f"It writes {output}"
                + (f" with exactly these columns: {', '.join(wanted)}" if wanted else "")
                + "\n\nIts inputs:\n"
                + "\n".join(_input_text(p, d, known[d], frames) for p, d in inputs.items())
            )
            if final:
                prompt += f"\n\nThe result wanted: {intent.want}\nExpected rows:\n" + "\n".join(  # type: ignore[union-attr]
                    f"- {ex.name}: {json.dumps(ex.expect, default=str)}"
                    for ex in intent.examples  # type: ignore[union-attr]
                )
            prompt += _current_steps(context, name)

            def read(text: str) -> Dict[str, Any]:
                steps = _json_from(text).get("steps")
                if not isinstance(steps, list) or not all(isinstance(s, dict) for s in steps):
                    raise ValueError('answer {"steps": [ ... ]}')
                return {"steps": steps}

            def check(
                answer: Dict[str, Any],
                inputs: Dict[str, str] = inputs,
                wanted: List[str] = wanted,
                final: bool = final,
            ) -> List[str]:
                return _check_node(
                    answer, {p: known[d] for p, d in inputs.items()}, inputs, frames, wanted,
                    intent if final else None,
                )  # fmt: skip

            answer, problems = _converse(context, NODE_SYSTEM, prompt, read, check)
            if answer is None:
                return Result(body={"invalid": f"node {name}: {'; '.join(problems)}"})
            said = f"{context.request} {intent.want if intent is not None else ''}"
            plain = {"steps": unasked_duplicates(answer["steps"], said)}
            if plain["steps"] != answer["steps"] and not check(plain):
                if _same_frames(plain["frames"], answer["frames"]):
                    answer = plain
            done[name] = answer["steps"]
            known[output] = answer["columns"]
            for i, frame in enumerate(answer["frames"]):
                if frame is not None:
                    frames[i][output] = frame
        plan = {
            "pipelines": {
                p: {
                    "description": spec.get("description", ""),
                    "nodes": {
                        n: {
                            "description": node.get("description", ""),
                            "inputs": dict(node.get("inputs") or {}),
                            "outputs": list(node.get("outputs") or []),
                            "steps": done[n],
                        }
                        for n, node in (spec.get("nodes") or {}).items()
                    },
                }
                for p, spec in (blueprint.get("pipelines") or {}).items()
            },
            # Every dataset written, declared by the design or not: Ducta asks for them all.
            "datasets": {
                o: {
                    "description": (contracts.get(o) or {}).get("description")
                    or node.get("description", "")
                }
                for node in nodes.values()
                for o in node.get("outputs") or []
            },
        }
        return Result(body=plan, summary=f"{len(done)} node(s) configured, one by one")


def _converse(
    context: Context, system: str, prompt: str, read: Any, check: Any
) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """Ask, read and check an answer, and show the model what it gave until it is right:
    ``(answer, [])``, or ``(None, problems of the last one)``."""
    problems: List[str] = []
    last = ""
    for n in range(_TRIES):
        asked = prompt
        if n:
            asked += (
                f"\n\nYour last answer:\n{last[:3000]}\n\nWhat is wrong with it:\n- "
                + "\n- ".join(problems)
                + "\nAnswer again with the whole JSON object, corrected."
            )
        last = _ask(context, system, asked)
        try:
            answer = read(last)
        except (ValueError, TypeError, KeyError, AttributeError) as e:
            problems = [f"The answer is not the JSON asked for: {e}"]
            continue
        problems = check(answer)
        if not problems:
            return answer, []
    return None, problems


def _given_columns(intent: Any, param: str) -> List[str]:
    return sorted(
        {k for ex in intent.examples for row in intent.rows_given(ex, param) for k in row}
    )


def _examples_text(intent: Any) -> str:
    return "\n".join(
        f"- {ex.name}\n"
        + "".join(
            f"  {p}: {json.dumps(intent.rows_given(ex, p), default=str)}\n" for p in intent.inputs
        )
        + f"  expected: {json.dumps(ex.expect, default=str)}"
        for ex in intent.examples
    )


def _current_steps(context: Context, node: str = "") -> str:
    """The steps there are, when they were sent back or their run failed."""
    text = ""
    before = engine_access.all_nodes(context.body("stage_plan"))
    if before and (not node or node in before):
        shown = {node: before[node]} if node else before
        steps = {n: s.get("steps") or [] for n, s in shown.items()}
        text += f"\n\nThe steps there are now, to change: {json.dumps(steps, default=str)[:4000]}"
    diagnosis = context.body("diagnosis")
    if diagnosis:
        text += f"\n\nThe last run failed: {json.dumps(diagnosis, default=str)[:3000]}"
    return text


def _main_first(intent: Any, main: str) -> List[str]:
    return [main, *(p for p in intent.inputs if p != main)]


def _check_result(intent: Any, steps: List[Any], order: List[str]) -> List[str]:
    """*steps* run on every example of *intent*, *order* being its inputs, the main first."""
    from ducta import StageError, compile_stages

    from ducta_server.intent.verify import difference, verify_plan

    try:
        compile_stages(steps, {p: _given_columns(intent, p) for p in order})
    except StageError as e:
        return [engine_access.readable(e.message)]
    node = {
        "inputs": {p: intent.inputs[p] for p in order},
        "outputs": [intent.produces],
        "steps": steps,
    }
    result = verify_plan(intent, {"result": node})
    return result.static_errors + [
        f"example '{ex.name}': {difference(intent, ex)}" for ex in result.examples if not ex.ok
    ]


def _example_frames(intent: Any) -> List[Dict[str, Any]]:
    """The rows of each example, by dataset."""
    import pandas as pd

    if intent is None:
        return []
    return [
        {
            dataset: pd.DataFrame(intent.rows_given(ex, p), columns=_given_columns(intent, p))
            for p, dataset in intent.inputs.items()
        }
        for ex in intent.examples
    ]


def _input_text(param: str, dataset: str, columns: List[str], frames: List[Dict[str, Any]]) -> str:
    """An input as the model sees it: its columns, and its rows in the first example."""
    text = f"- {param} ({dataset}): columns {', '.join(columns)}"
    frame = next((f[dataset] for f in frames if dataset in f), None)
    if frame is not None:
        text += f"\n  in an example: {json.dumps(frame.head(6).to_dict('records'), default=str)}"
    return text


def _same_frames(one: List[Any], other: List[Any]) -> bool:
    """Whether two runs of a node gave the same rows on every example, in any order. A node
    that could not run on one is not known to."""
    from ducta_server.intent.verify import normalize

    def rows(frame: Any) -> List[str]:
        return sorted(
            repr(sorted((str(k), str(normalize(v))) for k, v in r.items()))
            for r in frame.to_dict("records")
        )

    if not one or any(f is None for f in [*one, *other]):
        return False
    return all(rows(a) == rows(b) for a, b in zip(one, other, strict=True))


def _check_node(answer: Dict[str, Any], columns: Dict[str, List[str]], inputs: Dict[str, str],
                frames: List[Dict[str, Any]], wanted: List[str], intent: Any) -> List[str]:  # fmt: skip
    """One node's steps: they compile, leave the columns asked for, and run on the examples.
    Adds ``columns`` and each example's ``frames`` to *answer*; *intent* for the last node."""
    from ducta import StageError, compile_stages, run_on_pandas

    from ducta_server.intent.verify import ExampleResult, difference, match_rows, normalize

    try:
        answer["columns"] = list(compile_stages(answer["steps"], columns).columns)
    except StageError as e:
        return [engine_access.readable(e.message)]
    lost = [c for c in wanted if c not in answer["columns"]]
    if lost:
        return [
            f"the steps do not leave {', '.join(lost)}; they leave {', '.join(answer['columns'])}"
        ]
    problems: List[str] = []
    answer["frames"] = []
    for i, frame in enumerate(frames):
        if not all(d in frame for d in inputs.values()):
            answer["frames"].append(None)  # it reads what the examples do not give
            continue
        try:
            out = run_on_pandas(answer["steps"], {p: frame[d] for p, d in inputs.items()})
        except Exception as e:  # noqa: BLE001 — the step's error is what to fix
            return [engine_access.readable(str(e))[:400]]
        answer["frames"].append(out)
        if intent is None:
            continue
        rows = [{k: normalize(v) for k, v in r.items()} for r in out.to_dict("records")]
        want = [{k: normalize(v) for k, v in r.items()} for r in intent.examples[i].expect]
        missing, extra = match_rows(want, rows, {n: s.tolerance for n, s in intent.columns.items()})
        if missing:
            seen = ExampleResult(intent.examples[i].name, False, "", missing, extra, len(rows))
            problems.append(f"example '{seen.name}': {difference(intent, seen)}")
    return problems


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
        from ducta_server.agents.pipeline_runs import run_pipeline

        plan = context.body("stage_plan")
        report: Dict[str, Any] = {}
        ok = True
        try:  # live sources' credentials, for the run's process only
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
