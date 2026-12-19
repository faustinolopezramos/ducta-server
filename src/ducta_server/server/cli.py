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

``ducta-server server``: start the web server — the API and the web app on one port.

The same server ``ducta-server ui`` starts when both packages are installed; this
command needs only this one (which installs Ducta's engine with it).

``ducta-server server user …`` manages the accounts that may sign in (the web app has no screen
for them): ``add``, ``list``, ``set-role``, ``set-password``, ``disable``, ``enable``,
and per-project roles: ``grant``, ``revoke``, ``members``.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import sys
from pathlib import Path
from typing import Any, Awaitable, Callable, List, Optional

from loguru import logger


def add_server_options(parser: argparse.ArgumentParser) -> None:
    """The web server's options, the same for ``ducta-server ui``, ``ducta-server server start``
    and ``ducta-server-server``: defined once, here."""
    parser.add_argument("--port", type=int, default=8000, help="Port to bind (default: 8000)")
    parser.add_argument("--host", default="127.0.0.1", help="Address to bind (default: 127.0.0.1)")
    parser.add_argument(
        "--no-browser", action="store_true", help="Do not open a browser on the app"
    )
    parser.add_argument("--source", help="Workspace path or Git URL to open")
    parser.add_argument(
        "--db",
        dest="db_path",
        default=None,
        help="SQLite execution-history database (default: ~/.ducta/executions.db)",
    )
    parser.add_argument(
        "--allow-unauthenticated",
        action="store_true",
        help=(
            "Serve on a non-local --host without authentication (AUTH_ENABLED). SECURITY: "
            "anyone who can reach the address can run pipelines. Refused by default."
        ),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ducta-server server start",
        description="Start Ducta's web server: the API and the web app, on one port.",
    )
    parser.add_argument("--version", action="store_true", help="Print the version and exit")
    add_server_options(parser)
    return parser


def build_user_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ducta-server server user",
        description=(
            "Manage the accounts that may sign in. They live in the server's database "
            "(SQLite by default, PostgreSQL with DATABASE_URL). Roles: admin, developer, "
            "operator, viewer."
        ),
    )
    parser.add_argument(
        "--db",
        dest="db_path",
        default=None,
        help="SQLite database (default: ~/.ducta/executions.db; DATABASE_URL wins if set)",
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    def with_password(p: argparse.ArgumentParser) -> None:
        p.add_argument(
            "--password-env",
            metavar="VAR",
            help="Read the password from this environment variable (default: ask, twice)",
        )

    add = commands.add_parser("add", help="Create a user")
    add.add_argument("username")
    add.add_argument("--role", dest="roles", action="append", help="Role (repeat for several)")
    add.add_argument("--email", help="Email (default: <username>@ducta.local)")
    with_password(add)
    commands.add_parser("list", help="List users, their roles and whether they are active")
    role = commands.add_parser("set-role", help="Replace a user's roles")
    role.add_argument("username")
    role.add_argument("roles", nargs="+", help="Role names")
    passwd = commands.add_parser("set-password", help="Change a user's password")
    passwd.add_argument("username")
    with_password(passwd)
    for name, text in (("disable", "Refuse a user's logins"), ("enable", "Allow it again")):
        commands.add_parser(name, help=text).add_argument("username")
    grant = commands.add_parser("grant", help="Give a user a role in one project")
    grant.add_argument("username")
    grant.add_argument("project")
    grant.add_argument("role")
    revoke = commands.add_parser("revoke", help="Take a user's role in one project away")
    revoke.add_argument("username")
    revoke.add_argument("project")
    members = commands.add_parser("members", help="List who holds a role in a project")
    members.add_argument("project")
    return parser


def _read_password(args: argparse.Namespace) -> str:
    """The password from ``--password-env`` or typed twice; never from an argument."""
    if args.password_env:
        value = os.environ.get(args.password_env)
        if not value:
            raise SystemExit(f"ducta-server: environment variable {args.password_env} is not set")
        return value
    if not sys.stdin.isatty():
        raise SystemExit("ducta-server: no terminal to ask the password on: use --password-env VAR")
    first = getpass.getpass("Password: ")
    if first != getpass.getpass("Repeat it: "):
        raise SystemExit("ducta-server: the passwords differ")
    return first


async def _with_store(
    work: Callable[[Any], Awaitable[int]], store: Optional[Callable[[], Any]] = None
) -> int:
    """Run *work* with a store (the user store unless *store* makes another) over the
    server's database, migrated first; the engine is disposed of afterwards."""
    from ducta_server.server.db.engine import get_engine
    from ducta_server.server.db.migrate import run_migrations
    from ducta_server.server.db.stores.user_store import get_db_user_store

    engine = get_engine()
    if engine is None:
        raise SystemExit("ducta-server: no database is configured: set DATABASE_URL or pass --db")
    try:
        await run_migrations(engine)
        return await work((store or get_db_user_store)())
    finally:
        await engine.dispose()
        # One command, one engine: nothing cached for whoever runs the next one in this process.
        from ducta_server.server.db import engine as engine_module
        from ducta_server.server.db import migrate as migrate_module
        from ducta_server.server.db import session as session_module

        engine_module._engine = None
        session_module._session_factory = None
        migrate_module._migrations_run = False


def _use_database(db_path: Optional[str]) -> None:
    """``DATABASE_URL`` if set, else the SQLite file *db_path* (default: the server's)."""
    if "DATABASE_URL" not in os.environ:
        from ducta_server.server.launcher import _DEFAULT_DB_PATH

        db = Path(db_path) if db_path else _DEFAULT_DB_PATH
        db.parent.mkdir(parents=True, exist_ok=True)
        os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{db}"


def build_rotate_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ducta-server server rotate-secrets",
        description=(
            "Encrypt every stored database credential again with the first key of "
            "DUCTA_SECRETS_KEY. Rotate a key: set DUCTA_SECRETS_KEY=<new>,<old>, run this, "
            "then set DUCTA_SECRETS_KEY=<new>."
        ),
    )
    parser.add_argument(
        "--db",
        dest="db_path",
        default=None,
        help="SQLite database (default: ~/.ducta/executions.db; DATABASE_URL wins if set)",
    )
    return parser


def rotate_main(argv: List[str]) -> int:
    """``ducta-server server rotate-secrets``: 0 when every credential was rotated, 2 when
    some could not be read by any key (they are listed; the rest are rotated)."""
    from ducta_server.connect import secrets

    args = build_rotate_parser().parse_args(argv)
    if not secrets.configured_keys():
        print(f"ducta-server: set {secrets.KEY_ENV}=<new key>,<old key> first", file=sys.stderr)
        return 2
    _use_database(args.db_path)
    from ducta_server.server.config import get_settings
    from ducta_server.server.db.stores.source_store import SourceStore

    get_settings.cache_clear()
    logger.remove()

    async def work(store: Any) -> int:
        rotated, unreadable = await store.rotate_secrets(
            lambda token: secrets.rotate(token, allow_keychain=False)
        )
        print(f"{rotated} credential(s) encrypted with the first key of {secrets.KEY_ENV}.")
        if unreadable:
            print(
                f"ducta-server: no key reads the credentials of {len(unreadable)} source(s): "
                f"{', '.join(unreadable)}. Enter them again in the app.",
                file=sys.stderr,
            )
            return 2
        return 0

    return asyncio.run(_with_store(work, SourceStore))


def user_main(argv: List[str]) -> int:
    """``ducta-server server user …``. Returns the exit code (2: refused, with the reason)."""
    args = build_user_parser().parse_args(argv)
    _use_database(args.db_path)
    from ducta_server.server.config import get_settings
    from ducta_server.server.db.stores.user_store import UserAdminError

    get_settings.cache_clear()
    logger.remove()  # the command's answer is its output, not the server's log

    async def work(store: Any) -> int:
        if args.command == "list":
            for u in await store.list_users():
                state = "active" if u.is_active else "disabled"
                print(f"{u.username:<20} {','.join(u.roles):<28} {state:<9} {u.email}")
            return 0
        if args.command == "add":
            user = await store.create_user(
                args.username, _read_password(args), args.roles or ["viewer"], args.email
            )
            print(f"Created {user.username} ({', '.join(user.roles)}).")
        elif args.command == "set-role":
            user = await store.set_roles(args.username, args.roles)
            print(f"{user.username} is now {', '.join(user.roles)}.")
        elif args.command in ("grant", "revoke", "members"):
            from ducta_server.server.db.stores.member_store import MemberError, MemberStore

            members = MemberStore()
            try:
                if args.command == "grant":
                    await members.grant(args.project, args.username, args.role, "cli")
                    print(f"{args.username} is {args.role} in {args.project}.")
                elif args.command == "revoke":
                    done = await members.revoke(args.project, args.username)
                    print(
                        f"{args.username} {'no longer has a role' if done else 'had no role'} in {args.project}."
                    )
                else:
                    for m in await members.members(args.project):
                        print(f"{m['username']:<20} {m['role']}")
            except MemberError as exc:
                raise UserAdminError(exc.message) from exc
        elif args.command == "set-password":
            user = await store.set_password(args.username, _read_password(args))
            print(f"Changed the password of {user.username}.")
        else:
            user = await store.set_active(args.username, args.command == "enable")
            print(f"{user.username} is {'active' if user.is_active else 'disabled'}.")
        return 0

    try:
        return asyncio.run(_with_store(work))
    except UserAdminError as exc:
        print(f"ducta-server: {exc}", file=sys.stderr)
        return 2


def import_env_main(argv: List[str]) -> int:
    """``ducta-server server import-env-credentials PROJECT_ID PROJECT_ROOT --owner USER``: move
    the project's engine connections out of its .env into encrypted connections."""
    parser = argparse.ArgumentParser(
        prog="ducta-server server import-env-credentials",
        description=(
            "Move the database logins kept in a project's .env into encrypted connections "
            "owned by --owner. The moved lines leave the .env."
        ),
    )
    parser.add_argument("project_id", help="The project's name, as in its address: /p/<project>")
    parser.add_argument("project_root", help="The project's folder")
    parser.add_argument("--owner", required=True, help="The user who will own the connections")
    parser.add_argument(
        "--db",
        "--db-path",
        dest="db_path",
        default=None,
        help="SQLite database (default: ~/.ducta/executions.db; DATABASE_URL wins if set)",
    )
    args = parser.parse_args(argv)
    _use_database(args.db_path)
    from ducta_server.server.config import get_settings
    from ducta_server.server.db.stores.user_store import UserAdminError
    from ducta_server.server.services.env_migration import import_env_credentials

    get_settings.cache_clear()
    logger.remove()

    async def work(store: Any) -> int:
        owner = next((u for u in await store.list_users() if u.username == args.owner), None)
        if owner is None:
            raise UserAdminError(f"No user '{args.owner}'.")
        moved = await import_env_credentials(
            args.project_id, Path(args.project_root), owner,
            allow_keychain=not get_settings().requires_strong_credentials(),
        )  # fmt: skip
        for m in moved:
            print(
                f"{m['name']}: {'moved to an encrypted connection' if m['moved'] else 'kept — ' + m['reason']}"
            )
        if not moved:
            print("No connection keeps its login in .env.")
        return 0

    try:
        return asyncio.run(_with_store(work))
    except UserAdminError as exc:
        print(f"ducta-server: {exc}", file=sys.stderr)
        return 2


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["user"]:
        return user_main(argv[1:])
    if argv[:1] == ["rotate-secrets"]:
        return rotate_main(argv[1:])
    if argv[:1] == ["import-env-credentials"]:
        return import_env_main(argv[1:])
    args = build_parser().parse_args(argv)
    if args.version:
        from ducta_server.server import __version__

        print(f"ducta-server {__version__}")
        return 0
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


if __name__ == "__main__":
    sys.exit(main())
