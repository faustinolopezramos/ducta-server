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

The ``ducta-server`` command line: what Ducta's ``ducta-server``, ``ducta-server ui``,
``ducta-server server`` and the model step of ``ducta-server compile`` were, as one command.
"""

from __future__ import annotations

import argparse

from ducta_server.server.cli import add_server_options


def _fmt(parser: argparse.ArgumentParser, help_text: str) -> None:
    """``--output-format``: rich (the default) or json, spelled as ``ducta`` spells it."""
    parser.add_argument("--output-format", choices=["rich", "json"], default="rich", help=help_text)


def _discovery(parser: argparse.ArgumentParser) -> None:
    """``--base-path``: where to look for the project, as ``ducta`` looks for it."""
    parser.add_argument(
        "--base-path",
        help="Project directory (default: the current directory or its nearest parent "
        "holding ducta.yaml)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ducta-server",
        description=(
            "The web app and AI assistant for Ducta projects. Choose a model (local: Ollama, LM Studio, "
            "any OpenAI-compatible server; remote: Anthropic, OpenAI) and draft pipelines for "
            "a Ducta project with it; run the web app. A draft is validated like an unsaved "
            "edit and written only when you accept it; nothing is run or committed. Model "
            "settings live in ~/.ducta/ai.toml."
        ),
    )
    parser.add_argument("--version", action="store_true", help="Print the version and exit")
    parser.add_argument("-v", "--verbose", action="store_true", help="Show debug output")
    parser.add_argument("-q", "--quiet", action="store_true", help="Show only errors")
    commands = parser.add_subparsers(dest="ai_command", metavar="<command>")
    _add_ai_commands(commands)
    _add_intent_command(commands)
    _add_compile_command(commands)
    _add_ui_command(commands)
    _add_server_command(commands)
    return parser


def _add_ui_command(commands) -> None:
    ui = commands.add_parser(
        "ui", help="Start the web app and its API on one port (same as `server start`)"
    )
    add_server_options(ui)


def _add_server_command(commands) -> None:
    server = commands.add_parser("server", help="The web server: start it, manage its users")
    sub = server.add_subparsers(dest="server_command", required=True, metavar="<command>")
    add_server_options(sub.add_parser("start", help="Start the web app and its API"))
    # Parsed by ducta_server.server.cli.user_main (main() hands it over before this parser runs).
    sub.add_parser(
        "user", help="Manage the accounts that may sign in (ducta-server server user --help)"
    )
    # Parsed by ducta_server.server.cli.rotate_main, likewise.
    sub.add_parser(
        "rotate-secrets",
        help="Encrypt stored credentials again with the first key of DUCTA_SECRETS_KEY",
    )
    # Parsed by ducta_server.server.cli.import_env_main, likewise.
    sub.add_parser(
        "import-env-credentials",
        help="Move the database logins of a project's .env into encrypted connections",
    )


def _add_ai_commands(ai_sub):
    """The model commands: setup, keys, drafts, reviews, evals and the agents."""

    from ducta_server.ai.config import EFFORTS, PRESETS

    setup = ai_sub.add_parser("setup", help="Choose the provider and model")
    setup.add_argument("--provider", required=True, choices=list(PRESETS))
    setup.add_argument(
        "--model", help="Model name (default: the largest code model a local server serves)"
    )
    setup.add_argument("--base-url", help="Endpoint, e.g. http://localhost:8000/v1")
    setup.add_argument(
        "--api-key-env", help="Name of the variable holding the key (never the key itself)"
    )
    setup.add_argument("--effort", choices=list(EFFORTS), help="Anthropic: reasoning effort")

    login = ai_sub.add_parser("login", help="Keep an API key in the system keychain")
    login.add_argument("--provider", choices=list(PRESETS), help="Default: the configured one")
    logout = ai_sub.add_parser("logout", help="Remove the API key from the keychain")
    logout.add_argument("--provider", choices=list(PRESETS), help="Default: the configured one")

    ai_sub.add_parser("doctor", help="Show the configuration and check the model answers")

    from ducta_server.ai.evals import CASES, SUITES, build_cases

    evaluate = ai_sub.add_parser(
        "eval",
        help="Measure how well the configured model drafts, on Ducta's template projects",
        description=(
            "Runs fixed cases (intents, fixes, extensions, a review, an explanation) on "
            "fresh copies of Ducta's templates (medallion_basic, streaming_basic) in a "
            "temporary folder, and reports which pass Ducta's checks, attempts, tokens "
            "and time. Nothing of yours is read or changed; with a remote model the "
            "templates are sent to it."
        ),
    )
    evaluate.add_argument(
        "--case",
        action="append",
        choices=[c.id for c in [*CASES, *build_cases()]],
        metavar="CASE",
        help="Run only this case (repeatable; default: every case of --suite)",
    )
    evaluate.add_argument(
        "--suite",
        choices=list(SUITES),
        default="drafts",
        help="drafts: the fixed drafting cases (default); build: ten requests carried by the "
        "agents to a checked result; steps: the same ten from an approved intent",
    )
    evaluate.add_argument(
        "--repeat",
        type=int,
        default=1,
        metavar="N",
        help="Run every case N times (1-10): it passes only when every run does",
    )
    evaluate.add_argument("--out", help="Also write the report to this JSON file")
    evaluate.add_argument(
        "--list",
        action="store_true",
        help="List the kept reports (~/.ducta/ai/evals); no model is asked",
    )
    evaluate.add_argument(
        "--compare",
        nargs="+",
        metavar="REPORT",
        help="Compare two reports (ids or files), or one with the model's previous one; "
        "no model is asked",
    )
    evaluate.add_argument(
        "--yes",
        action="store_true",
        help="Do not ask before sending the template to a remote model",
    )
    _fmt(evaluate, "Output format (json prints the report)")

    new = ai_sub.add_parser(
        "new",
        help="Draft an intent from a description (no code: then ducta-server compile)",
        description=(
            "The model drafts intents/<name>.intent.yaml: what the dataset must be, with "
            "examples. It writes no code. Check the examples (they are the contract), "
            "apply the draft, then `ducta-server compile <name>`."
        ),
    )
    new.add_argument(
        "request", help='What the dataset is, e.g. "paid amount per store, no cancelled orders"'
    )
    _discovery(new)
    new.add_argument(
        "--attempts", type=int, help="Times the model may fix validation problems (default 3)"
    )
    new.add_argument(
        "--write",
        action="store_true",
        help="Write the intent once it validates (it is not compiled)",
    )
    new.add_argument("--yes", action="store_true", help="Do not ask before writing")
    new.add_argument("--force", action="store_true", help="Write even if it does not validate")
    _fmt(new, "Output format (json prints the draft)")

    fix = ai_sub.add_parser(
        "fix",
        help="Draft a fix for a pipeline: its validation problems, a run's error, or a note",
    )
    fix.add_argument("pipeline", help="Pipeline to fix")
    fix.add_argument("--note", help='What is wrong, in your words (e.g. "amounts come in cents")')
    fix.add_argument("--error-file", help="File holding the error or traceback a run failed with")
    _discovery(fix)
    fix.add_argument(
        "--attempts", type=int, help="Times the model may fix validation problems (default 3)"
    )
    fix.add_argument("--write", action="store_true", help="Write the draft once it validates")
    fix.add_argument("--yes", action="store_true", help="Do not ask before writing")
    fix.add_argument("--force", action="store_true", help="Write even if it does not validate")
    _fmt(fix, "Output format (json prints the draft)")

    extend_p = ai_sub.add_parser(
        "extend",
        help="Draft new nodes for an existing pipeline (existing nodes stay as they are)",
        description=(
            "The model reads the pipeline's file and the code its nodes run, and adds what "
            "you describe: new nodes, functions and datasets. Ducta checks — without a model "
            "— that every existing node, function and setting is unchanged; the draft is "
            "reviewed and applied like any other."
        ),
    )
    extend_p.add_argument("pipeline", help="Pipeline to add nodes to")
    extend_p.add_argument("request", help="What the new nodes should do")
    _discovery(extend_p)
    extend_p.add_argument(
        "--attempts", type=int, help="Times the model may fix what is found (default 3)"
    )
    extend_p.add_argument("--write", action="store_true", help="Write the draft once it validates")
    extend_p.add_argument("--yes", action="store_true", help="Do not ask before writing")
    extend_p.add_argument("--force", action="store_true", help="Write even if it does not validate")
    _fmt(extend_p, "Output format (json prints the draft)")

    def draft_args(p, what: str = "the draft") -> None:
        _discovery(p)
        p.add_argument(
            "--attempts", type=int, help="Times the model may fix what is found (default 3)"
        )
        p.add_argument("--write", action="store_true", help=f"Write {what} once it validates")
        p.add_argument("--yes", action="store_true", help="Do not ask before writing")
        p.add_argument("--force", action="store_true", help="Write even if it does not validate")
        _fmt(p, "Output format (json prints the draft)")

    quality = ai_sub.add_parser(
        "quality",
        help="Propose the quality checks of a node's output, proven on its data",
        description=(
            "Ducta measures the node's output in --env (column statistics only: the model "
            "never sees a row), the model proposes the node's `quality` block, and Ducta "
            "runs it on that data — a check that would fail goes back to the model."
        ),
    )
    quality.add_argument("pipeline", help="Pipeline holding the node")
    quality.add_argument("node", help="Node whose output to check")
    quality.add_argument("--env", default="dev", help="Environment whose data is measured")
    quality.add_argument("--note", help='What matters to you (e.g. "order_id is the key")')
    draft_args(quality, "the checks")

    document = ai_sub.add_parser(
        "document",
        help="Propose descriptions for undocumented datasets, pipelines and nodes",
        description=(
            "Adds a one-line description where there is none, and lists the columns that "
            "hold personal data (metadata.pii). Only what is missing is added; nothing "
            "else in the files changes."
        ),
    )
    document.add_argument("--env", default="dev", help="Environment whose data gives columns")
    document.add_argument("--note", help='Anything the model should know (e.g. "in Spanish")')
    draft_args(document, "the descriptions")

    explain = ai_sub.add_parser(
        "explain",
        help="Explain why a run failed and what to do, from its error",
        description=(
            "Ducta diagnoses the error (the kind of failure, the line of your code it was "
            "raised on); the model explains it in plain words. Nothing is changed. In the "
            "web app, a failed run's page explains it from the run itself."
        ),
    )
    explain.add_argument(
        "--error-file", required=True, help="File holding the error or traceback (- for stdin)"
    )
    explain.add_argument("--note", help="What you were doing, or what you already tried")
    _discovery(explain)
    _fmt(explain, "Output format (json for scripts)")

    review = ai_sub.add_parser(
        "review",
        help="Review a pipeline, or one of its nodes: what Ducta is sure of, plus the model's view",
        description=(
            "Ducta checks first (a retried node that appends, runs near their timeout, I/O "
            "or collect() inside a function, credentials in the code, a pipeline with no "
            "owner or nothing checking its data…); the model adds what it sees in the code, "
            "the effective settings and the last runs. A finding of the model's that cites "
            "a node, line or setting that does not exist is dropped. Without NODE, the whole "
            "pipeline is reviewed and the model may suggest nodes to add (`ducta-server extend`). "
            "Nothing is changed."
        ),
    )
    review.add_argument("pipeline", help="Pipeline to review (or holding the node)")
    review.add_argument("node", nargs="?", help="Node to review (default: the whole pipeline)")
    review.add_argument("--env", default="dev", help="Environment whose settings and runs to use")
    review.add_argument("--note", help='What worries you (e.g. "it got slow last week")')
    review.add_argument(
        "--no-ai", action="store_true", help="Only Ducta's own checks: no model is asked"
    )
    review.add_argument(
        "--fail-on",
        choices=["high", "medium", "low"],
        help="Exit 3 when a finding is this severe or more (for CI)",
    )
    _discovery(review)
    _fmt(review, "Output format (json for scripts)")

    revise = ai_sub.add_parser("revise", help="Ask for changes to a draft (a new draft)")
    revise.add_argument("draft_id", help="Draft id (or a unique prefix)")
    revise.add_argument("--note", required=True, help='What to change (e.g. "group by day")')
    _discovery(revise)
    revise.add_argument(
        "--attempts", type=int, help="Times the model may fix validation problems (default 3)"
    )
    revise.add_argument("--write", action="store_true", help="Write the draft once it validates")
    revise.add_argument("--yes", action="store_true", help="Do not ask before writing")
    revise.add_argument("--force", action="store_true", help="Write even if it does not validate")
    _fmt(revise, "Output format (json prints the draft)")

    drafts = ai_sub.add_parser("drafts", help="List the project's drafts")
    _discovery(drafts)

    apply = ai_sub.add_parser("apply", help="Write a saved draft to the project")
    apply.add_argument("draft_id", help="Draft id (or a unique prefix), from `ducta-server new`")
    _discovery(apply)
    apply.add_argument("--yes", action="store_true", help="Do not ask before writing")
    apply.add_argument("--force", action="store_true", help="Write even if it does not validate")

    _add_agent_commands(ai_sub)


def _add_agent_commands(ai_sub):
    """``ducta-server architect`` and ``ducta-server sentinel``: Ducta's agents."""
    fmt = _fmt
    discovery = _discovery

    architect = ai_sub.add_parser(
        "architect",
        help="Ducta Architect: design pipelines as a blueprint, then build them",
        description=(
            "The model designs a blueprint (datasets, pipelines, contracts, logic in "
            "words); Ducta checks it without a model, writes the YAML itself and has "
            "the model write only the functions. `check` and `scaffold` need no model."
        ),
    )
    arch = architect.add_subparsers(dest="architect_command", required=True)
    plan = arch.add_parser("plan", help="Design a blueprint for a request (a draft)")
    plan.add_argument("request", help='What to build, e.g. "revenue per store and day"')
    plan.add_argument("--note", help="Answers to the model's questions, or what matters to you")
    plan.add_argument(
        "--attempts", type=int, help="Times the model may fix what is found (default 3)"
    )
    discovery(plan)
    fmt(plan, "Output format (json prints the draft)")
    check = arch.add_parser("check", help="Check a blueprint file without a model")
    check.add_argument("blueprint", help="The blueprint's YAML file")
    discovery(check)
    fmt(check, "Output format (json for scripts and assistants)")
    scaffold = arch.add_parser(
        "scaffold",
        help="Turn a blueprint file into a draft with stub functions, without a model",
    )
    scaffold.add_argument("blueprint", help="The blueprint's YAML file")
    scaffold.add_argument("--write", action="store_true", help="Write the draft once it validates")
    scaffold.add_argument("--yes", action="store_true", help="Do not ask before writing")
    discovery(scaffold)
    fmt(scaffold, "Output format (json prints the draft)")
    build = arch.add_parser(
        "build", help="Build a blueprint into one draft (the model writes the code)"
    )
    build.add_argument("blueprint", help="A blueprint draft id (from `plan`) or a blueprint file")
    build.add_argument(
        "--attempts", type=int, help="Times the model may fix each module (default 3)"
    )
    build.add_argument("--write", action="store_true", help="Write the draft once it validates")
    build.add_argument("--yes", action="store_true", help="Do not ask before writing")
    build.add_argument("--force", action="store_true", help="Write even if it does not validate")
    discovery(build)
    fmt(build, "Output format (json prints the draft)")
    verify = arch.add_parser(
        "verify", help="Validate built pipelines; run them in dev and snapshot their tests"
    )
    verify.add_argument("pipelines", nargs="*", help="Pipelines to verify (default: all)")
    verify.add_argument("--env", default="dev", help="Where to run them (never a protected one)")
    verify.add_argument("--run", action="store_true", help="Run them, in dependency order")
    verify.add_argument("--tests", action="store_true", help="Write snapshot tests once they ran")
    verify.add_argument("--start-date", help="For pipelines that require dates (YYYY-MM-DD)")
    verify.add_argument("--end-date", help="For pipelines that require dates (YYYY-MM-DD)")
    discovery(verify)
    fmt(verify, "Output format (json for scripts)")

    sentinel = ai_sub.add_parser(
        "sentinel",
        help="Ducta Sentinel: incidents for failed and late runs, safe re-runs outside prod",
        description=(
            "Rules decide: a failed run is diagnosed and a fixed table picks what to do. "
            "Re-runs happen only where sentinel: in ducta.yaml allows them, never in a "
            "protected environment; the rest is escalated, with an explanation and a fix "
            "draft from the model when one is configured. Only `watch` acts."
        ),
    )
    sen = sentinel.add_subparsers(dest="sentinel_command", required=True)
    status = sen.add_parser(
        "status", help="Whether Sentinel watches this project, and where it may act"
    )
    discovery(status)
    fmt(status, "Output format (json for scripts)")
    incidents = sen.add_parser("incidents", help="The project's incidents, newest first")
    incidents.add_argument(
        "--status",
        dest="incident_status",
        choices=["active", "open", "remediating", "escalated", "resolved", "ignored"],
        default="active",
        help="Which incidents (default: active)",
    )
    incidents.add_argument("--env", help="Only this environment's")
    discovery(incidents)
    fmt(incidents, "Output format (json for scripts and assistants)")
    show = sen.add_parser("show", help="One incident, with its timeline")
    show.add_argument("incident_id", help="Incident id")
    discovery(show)
    fmt(show, "Output format (json for scripts)")
    triage = sen.add_parser(
        "triage", help="What Sentinel would do about a run, without a model and without acting"
    )
    triage.add_argument("run_id", help="The run's certificate id")
    triage.add_argument("--env", help="Its environment (default: searched)")
    discovery(triage)
    fmt(triage, "Output format (json for scripts and assistants)")
    watch = sen.add_parser("watch", help="Run Sentinel: a pass every --interval seconds")
    watch.add_argument(
        "--env",
        action="append",
        dest="envs",
        help="Environment to watch (repeatable; default: all)",
    )
    watch.add_argument("--interval", type=float, default=60.0, help="Seconds between passes")
    watch.add_argument("--once", action="store_true", help="One pass, then exit (for cron)")
    watch.add_argument(
        "--rerun-timeout",
        type=float,
        default=4 * 3600.0,
        help="Seconds one re-run may take before it is stopped (default: 4 hours)",
    )
    discovery(watch)
    fmt(watch, "Output format (json prints each pass)")
    pause = sen.add_parser("pause", help="Stop Sentinel's re-runs on this project")
    pause.add_argument("--reason", default="", help="Why, for the audit log")
    discovery(pause)
    resume = sen.add_parser("resume", help="Let Sentinel act again")
    discovery(resume)
    for verb, what in (
        ("resolve", "Mark an incident resolved"),
        ("ignore", "Ignore an incident"),
    ):
        p_ = sen.add_parser(verb, help=what)
        p_.add_argument("incident_id", help="Incident id")
        p_.add_argument("--note", default="", help="Why, for its timeline")
        discovery(p_)


def _add_intent_command(ai_sub):
    """``ducta-server intent new|status``: no model is asked."""
    intent_parser = ai_sub.add_parser(
        "intent",
        help="Write an intent and see whether its code still answers it",
        description=(
            "An intent (intents/<name>.intent.yaml) says what one dataset must be: its "
            "inputs, columns, rules and examples. `ducta-server compile` turns it into code; "
            "these commands create one and compare each with its lock. No model is asked."
        ),
    )
    intent_sub = intent_parser.add_subparsers(
        dest="intent_command", help="Intent commands", required=True
    )
    new = intent_sub.add_parser("new", help="Create intents/<name>.intent.yaml to fill in")
    new.add_argument("name", help="The intent's name: it names the pipeline, node and function")
    new.add_argument(
        "--from",
        dest="sources",
        nargs="+",
        metavar="DATASET",
        help="Input datasets of the catalog (default: a placeholder)",
    )
    new.add_argument("--produces", help="The catalog dataset it writes (default: a placeholder)")
    _discovery(new)

    status = intent_sub.add_parser(
        "status", help="Show each intent's state: in sync, intent changed, code edited..."
    )
    status.add_argument(
        "--deep",
        action="store_true",
        help="Also read the inputs' real schemas (starts Spark) to spot a changed source",
    )
    status.add_argument("--env", default="dev", help="Environment for --deep (default: dev)")
    _fmt(status, "Output format (default: rich)")
    _discovery(status)


def _add_compile_command(ai_sub):
    """``ducta-server compile <name>``: the model writes an intent's code and it is proved;
    ``--stub`` and ``--verify`` need no model."""
    compile_parser = ai_sub.add_parser(
        "compile",
        help="Compile an intent into code with a model, and prove it",
        description=(
            "Asks the configured model (`ducta-server setup`) for the function an intent needs; "
            "Ducta writes the pipeline YAML itself and proves every attempt against the "
            "intent's examples, types and rules, without a model. The result is a draft you "
            "review and apply; applying writes intents/<name>.lock.json. Without a model: "
            "--stub writes the pipeline YAML and an empty function for you to fill, and "
            "--verify proves the code on disk and updates the lock."
        ),
    )
    compile_parser.add_argument("name", help="The intent (intents/<name>.intent.yaml)")
    compile_parser.add_argument(
        "--verify",
        action="store_true",
        help="Prove the code on disk against the intent, with no model, and update the lock",
    )
    compile_parser.add_argument(
        "--stub",
        action="store_true",
        help="Write the pipeline YAML and an empty function, no model: you write the body, "
        "then run --verify (an existing function is kept; the YAML is refreshed)",
    )
    compile_parser.add_argument(
        "--no-lock",
        action="store_true",
        help="With --verify: report only, leave the lock as it is",
    )
    compile_parser.add_argument(
        "--env",
        default="dev",
        help="Environment whose data the sample is read from (default: dev)",
    )
    compile_parser.add_argument(
        "--sample-rows",
        type=int,
        default=5000,
        metavar="N",
        help="Rows of each real input the rules are checked on (default: 5000)",
    )
    compile_parser.add_argument(
        "--start-date",
        help="requires_dates intents: the window the sample is read with (default: the "
        "earliest start_date of the examples)",
    )
    compile_parser.add_argument(
        "--end-date",
        help="requires_dates intents: the window's end (default: the latest end_date "
        "of the examples)",
    )
    compile_parser.add_argument("--attempts", type=int, help="Most attempts the model gets")
    compile_parser.add_argument("--note", default="", help="A hint for the model")
    compile_parser.add_argument(
        "--yes", action="store_true", help="Apply the draft without asking (CI)"
    )
    _fmt(compile_parser, "Output format (default: rich)")
    _discovery(compile_parser)
