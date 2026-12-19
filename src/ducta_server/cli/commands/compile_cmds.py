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

``ducta-server compile <name>``: the model writes the function an intent needs, Ducta
proves every attempt without a model, and the person applies the draft.

Proving code that is already on disk (``--verify``) and writing the stub (``--stub``)
need no model: :mod:`ducta_server.intent.commands`.
"""

from __future__ import annotations

import json
import sys
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from loguru import logger

from ducta_server.ai.errors import AIError
from ducta_server.cli.commands.ai_cmds import _console, _project_root
from ducta_server.engine.compile import print_verify_result as print_result
from ducta_server.engine.run import ExitCode
from ducta_server.intent.verify import VerifyResult


def handle_compile(parsed_args) -> int:
    return _compile(parsed_args)


def _compile(parsed_args) -> int:
    from ducta_server.ai.config import load_config
    from ducta_server.ai.drafts import save_draft
    from ducta_server.ai.providers import make_provider
    from ducta_server.intent.compile import compile_intent

    try:
        root = _project_root(parsed_args)
    except AIError as e:
        logger.error(e.message)
        return int(e.exit_code)
    name = parsed_args.name
    as_json = getattr(parsed_args, "output_format", "rich") == "json"
    console = _console()
    try:
        config = load_config()
        config.require_model()
        provider = make_provider(config)
        if not as_json:
            where = "locally" if config.is_local else f"at {config.endpoint} (the intent is sent)"
            console.print(
                f"[bold]Compiling[/] intents/{name}.intent.yaml  "
                f"[dim]· {config.provider}/{config.model} {where}[/]"
            )

        def report(attempt: Any) -> None:
            if as_json:
                return
            status = (
                "[green]proved[/]"
                if not attempt.errors and not attempt.rejected
                else f"[yellow]{attempt.errors + len(attempt.rejected)} problem(s)[/]"
            )
            console.print(f"\n  attempt {attempt.number}  {status}")
            for message in attempt.messages[:4]:
                console.print(f"    [dim]{message[:300]}[/]")

        with console.status("Waiting for the model…") if not as_json else nullcontext():
            draft = compile_intent(
                root,
                name,
                provider,
                note=getattr(parsed_args, "note", "") or "",
                env=parsed_args.env,
                sample_rows=max(1, int(parsed_args.sample_rows)),
                start_date=getattr(parsed_args, "start_date", None),
                end_date=getattr(parsed_args, "end_date", None),
                max_attempts=getattr(parsed_args, "attempts", None),
                on_attempt=report,
            )
    except AIError as e:
        logger.error(e.message)
        return int(e.exit_code)
    save_draft(root, draft)
    if as_json:
        print(json.dumps({**draft.to_dict(), "diff": draft.diff(root)}, indent=2, default=str))
        return ExitCode.SUCCESS.value if draft.ok else ExitCode.VALIDATION_ERROR.value
    if draft.verification:
        console.print("")
        print_result(console, VerifyResult.from_dict(draft.verification))
    console.print(f"\n  [bold]Draft {draft.id}[/] · {len(draft.files)} file(s)")
    for rel in draft.files:
        verb = "~" if draft.base.get(rel) else "+"
        console.print(f"    [green]{verb}[/] {rel}")
    if not draft.ok:
        console.print(
            "\n[red]✗[/] Not proved. Ask for a change with "
            f'[bold]ducta-server revise {draft.id} --note "…"[/], try more [bold]--attempts[/], '
            "or apply it with [bold]ducta-server apply "
            f"{draft.id} --force[/], fix it by hand and run [bold]ducta-server compile --verify {name}[/]."
        )
        return ExitCode.VALIDATION_ERROR.value
    return _review(console, root, draft, parsed_args)


def _review(console: Any, root: Path, draft: Any, parsed_args) -> int:
    """``[d]iff [a]pply [r]evise [q]uit`` — or apply straight away with --yes."""
    from ducta_server.ai.apply import apply_draft

    if parsed_args.yes:
        return _apply(console, root, draft, apply_draft)
    if not sys.stdin.isatty():
        console.print(
            f"\nNothing written: not a terminal. Apply it with [bold]ducta-server apply {draft.id} "
            "--yes[/], or pass --yes."
        )
        return ExitCode.VALIDATION_ERROR.value
    while True:
        choice = input("\n  [d]iff  [a]pply  [r]evise with a note  [q]uit  › ").strip().lower()
        if choice in ("d", "diff"):
            from rich.syntax import Syntax

            console.print(Syntax(draft.diff(root) or "(no changes)", "diff", word_wrap=True))
        elif choice in ("a", "apply"):
            return _apply(console, root, draft, apply_draft)
        elif choice in ("r", "revise"):
            note = input("  What should change? ").strip()
            if note:
                return _revise(console, root, draft, note, parsed_args)
        elif choice in ("q", "quit", ""):
            console.print(
                f"Nothing written. Draft {draft.id} is kept: [bold]ducta-server apply {draft.id}[/]."
            )
            return ExitCode.SUCCESS.value


def _apply(console: Any, root: Path, draft: Any, apply_draft: Any) -> int:
    try:
        apply_draft(root, draft)
    except AIError as e:
        logger.error(e.message)
        return int(e.exit_code)
    name = draft.target
    console.print(f"\n[green]✓[/] Applied. Lock written: intents/{name}.lock.json")
    console.print(f"  run it:  [bold]ducta start -e {draft.env or 'dev'} -p {name}[/]")
    return ExitCode.SUCCESS.value


def _revise(console: Any, root: Path, draft: Any, note: str, parsed_args) -> int:
    from ducta_server.ai.config import load_config
    from ducta_server.ai.drafts import save_draft
    from ducta_server.ai.providers import make_provider
    from ducta_server.ai.revise import revise

    try:
        provider = make_provider(load_config())
        with console.status("Waiting for the model…"):
            revised = revise(root, draft, note, provider)
    except AIError as e:
        logger.error(e.message)
        return int(e.exit_code)
    save_draft(root, revised)
    if revised.verification:
        print_result(console, VerifyResult.from_dict(revised.verification))
    if not revised.ok:
        console.print(f"\n[red]✗[/] Revision {revised.id} is not proved.")
        return ExitCode.VALIDATION_ERROR.value
    console.print(f"\n  [bold]Draft {revised.id}[/] (revises {draft.id})")
    return _review(console, root, revised, parsed_args)
