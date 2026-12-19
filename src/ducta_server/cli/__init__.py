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

``ducta-server``: the entry point (``ducta_server.cli:main``).
"""

from __future__ import annotations

import sys
from typing import List, Optional

from ducta_server.ducta_check import DuctaNotAvailable, check_ducta


def main(argv: Optional[List[str]] = None) -> int:
    """Run ``ducta-server``; returns the process exit code."""
    argv = list(sys.argv[1:] if argv is None else argv)
    # Ducta is a dependency: without it (or with another minor release) say so, not a
    # traceback from the first import of the engine.
    try:
        check_ducta()
    except DuctaNotAvailable as exc:
        print(f"ducta-server: {exc}", file=sys.stderr)
        return 1
    from ducta_server.engine.run import ExitCode, LoggerManager

    if argv[:2] == ["server", "user"]:
        from ducta_server.server.cli import user_main

        return user_main(argv[2:])
    if argv[:2] == ["server", "rotate-secrets"]:
        from ducta_server.server.cli import rotate_main

        return rotate_main(argv[2:])
    if argv[:2] == ["server", "import-env-credentials"]:
        from ducta_server.server.cli import import_env_main

        return import_env_main(argv[2:])

    from ducta_server.cli.parser import build_parser

    parser = build_parser()
    args = parser.parse_args(argv)
    if args.version:
        from ducta_server import __version__

        print(f"ducta-server {__version__}")
        return ExitCode.SUCCESS.value
    if not args.ai_command:
        parser.print_help()
        return ExitCode.VALIDATION_ERROR.value
    LoggerManager.setup(
        level="DEBUG" if args.verbose else "INFO",
        verbose=bool(args.verbose),
        quiet=bool(args.quiet),
        file_logging=False,
    )
    return dispatch(args)


def dispatch(args) -> int:
    """The handler of a parsed ``ducta-server`` command line."""
    command = args.ai_command
    if command == "intent":
        from ducta_server.intent.commands import handle_intent

        return handle_intent(args)
    if command == "compile":
        if args.verify or args.stub:
            from ducta_server.intent.commands import handle_compile as handle_without_model

            return handle_without_model(args)
        from ducta_server.cli.commands.compile_cmds import handle_compile

        return handle_compile(args)
    if command in ("ui", "server"):
        from ducta_server.server.launcher import launch_ui

        return int(
            launch_ui(
                host=args.host,
                port=args.port,
                open_browser=not args.no_browser,
                source=args.source,
                db_path=args.db_path,
                allow_unauthenticated=args.allow_unauthenticated,
            )
        )
    from ducta_server.cli.commands.ai_cmds import AICommands

    return AICommands.handle(args)


if __name__ == "__main__":
    sys.exit(main())
