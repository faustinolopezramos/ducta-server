"""The documentation says what the code does: commands and options, API routes, settings,
links and the web app's addresses. Each check reads the docs and asks the code."""

from __future__ import annotations

import argparse
import re
import shlex
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
USER_DOCS = [
    REPO / "README.md",
    REPO / "SECURITY.md",
    REPO / "CONTRIBUTING.md",
    *sorted(p for p in (REPO / "docs").rglob("*.md") if "_build" not in p.parts),
    *sorted(p for p in (REPO / "docs").rglob("*.rst") if "_build" not in p.parts),
    *sorted((REPO / "skill").rglob("*.md")),
]


def _id(path: Path) -> str:
    return str(path.relative_to(REPO))


docs = pytest.mark.parametrize("path", USER_DOCS, ids=_id)

# ── commands ────────────────────────────────────────────────────────────────


def _children(parser: argparse.ArgumentParser) -> dict:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return dict(action.choices)
    return {}


def _handed_over() -> dict:
    """The ``server`` commands ``main`` gives to a parser of their own."""
    from ducta_server.server.cli import build_rotate_parser, build_user_parser

    return {"user": build_user_parser(), "rotate-secrets": build_rotate_parser()}


def _commands(text: str) -> list:
    """What code blocks run (fenced in Markdown, indented in RST) and what prose quotes."""
    text = re.sub(r"\\\n\s*", " ", text)
    blocks = "\n".join(re.findall(r"```.*?```", text, re.S) + re.findall(r"^ {3,}.*$", text, re.M))
    found = re.findall(r"^[ \t$]*ducta-server ([a-z].*)$", blocks, re.M)
    return found + re.findall(r"`ducta-server ([a-z][^`]*)`", re.sub(r"\n\s*", " ", text))


def _problem(command: str) -> str:
    from ducta_server.cli.parser import build_parser

    command = re.split(r"\s#|\s\||[;&]|…", command)[0]
    try:
        words = shlex.split(command)
    except ValueError:
        words = command.split()
    parser = build_parser()
    for depth, word in enumerate(words):
        children = _children(parser)
        if not children or word.startswith("-"):
            rest = words[depth:]
            break
        if not re.fullmatch(r"[a-z][a-z-]*", word):
            return ""  # `ducta-server 0.3`, a placeholder: not a command line
        if word not in children:
            return f"no command '{word}'"
        parser = _handed_over().get(word, children[word]) if depth else children[word]
    else:
        rest = []
    if parser.prog.endswith("import-env-credentials"):
        known = {"--owner", "--db", "--help"}
    else:
        known = {o for a in parser._actions for o in a.option_strings}
    options = [w.split("=")[0] for w in rest if re.match(r"--?[a-z]", w)]
    unknown = [o for o in options if o.rstrip(".,") not in known and "|" not in o]
    return f"unknown option {', '.join(unknown)}" if unknown else ""


@docs
def test_every_command_exists_with_its_options(path):
    wrong = {c: p for c in _commands(path.read_text(encoding="utf-8")) if (p := _problem(c))}
    assert not wrong


def test_server_help_lists_every_command_it_runs():
    from ducta_server.cli.parser import build_parser

    source = (REPO / "src/ducta_server/cli/__init__.py").read_text(encoding="utf-8")
    handed = set(re.findall(r'argv\[:2\] == \["server", "([a-z-]+)"\]', source))
    listed = set(_children(_children(build_parser())["server"]))
    assert handed == listed - {"start"}


# ── API routes ──────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def routes():
    from ducta_server.server.main import app

    return [
        (method.upper(), re.sub(r"\{[^}]*\}", "{}", path))
        for path, operations in app.openapi()["paths"].items()
        for method in operations
    ]


def _serves(route: str, written: str) -> bool:
    """*written* may leave out the prefix its section gives, and name a fixed value where
    the route has a parameter (``/{id}/suspend`` for ``/{id}/{action}``)."""
    have, want = route.strip("/").split("/"), written.strip("/").split("/")
    tail = have[-len(want) :]
    return len(tail) == len(want) and all(h in ("{}", w) for h, w in zip(tail, want, strict=True))


@docs
def test_every_api_route_exists(path, routes):
    text = path.read_text(encoding="utf-8")
    written = re.findall(r"`(GET|POST|PUT|PATCH|DELETE) +([^`\s]*/[^`\s]*)", text)
    missing = []
    for method, raw in written:
        route = re.sub(r"\{[^}]*\}|<[^>]*>", "{}", re.split(r"[?\[|]", raw)[0])
        route = re.sub(r"^.*?(\.\.\.|…)", "", route).rstrip(".,")
        if route.strip("/") and not any(m == method and _serves(r, route) for m, r in routes):
            missing.append(f"{method} {raw}")
    assert not missing


# ── settings ────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def known_settings():
    import ducta

    from ducta_server.server.config import Settings

    names = {name.upper() for name in Settings.model_fields}
    for root in (REPO / "src", Path(ducta.__file__).parent, REPO / "tests"):
        for file in root.rglob("*.py"):
            if file != Path(__file__):
                names |= set(
                    re.findall(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+", file.read_text("utf-8"))
                )
    return names


@docs
def test_every_ducta_setting_is_read_by_the_code(path, known_settings):
    written = set(re.findall(r"\bDUCTA_[A-Z0-9_]*[A-Z0-9]\b(?!_?\*)", path.read_text("utf-8")))
    assert written <= known_settings, written - known_settings


# ── links and names ─────────────────────────────────────────────────────────


def _anchors(path: Path) -> set:
    raw = path.read_text(encoding="utf-8")
    # A page of the site that only includes another file (docs/security.rst) has its sections.
    included = re.match(r"(?:```\{include\}|\.\. include::) +(\S+)", raw)
    if included:
        return _anchors((path.parent / included.group(1)).resolve())
    text = re.sub(r"```.*?```", "", raw, flags=re.S)
    titles = re.findall(r"^#+ +(.+)$", text, re.M)
    titles += re.findall(r"^(\S.*)\n(?:=+|-+|~+|\^+)$", text, re.M)
    return {re.sub(r"[^\w\- ]", "", t.lower()).strip().replace(" ", "-") for t in titles}


@docs
def test_every_relative_link_and_its_section_exist(path):
    broken = []
    for target in re.findall(r"\]\(([^)\s]+)\)", path.read_text(encoding="utf-8")):
        if re.match(r"[a-z]+:", target):
            continue
        name, _, anchor = target.partition("#")
        file = (path.parent / name).resolve() if name else path
        if not file.exists() or (anchor and anchor not in _anchors(file)):
            broken.append(target)
    assert not broken


@docs
def test_the_docs_name_the_sections_the_web_app_has(path):
    """Sections that moved: Data, Quality › Intents, AI › Ask and AI › Settings replaced them."""
    text = path.read_text(encoding="utf-8")
    old = ["Understand ›", "Settings → AI", "Settings › AI", "Build with AI", "/sources`)"]
    assert not [o for o in old if o in text]


def test_the_docs_do_not_cite_decisions_nobody_can_read():
    """The project keeps no decision records, so no page, comment or file names one."""
    sources = [
        *USER_DOCS,
        REPO / "CHANGELOG.md",
        REPO / "pyproject.toml",
        *sorted((REPO / "src").rglob("*.py")),
        *sorted((REPO / "src").rglob("*.md")),
        *sorted(p for p in (REPO / "tests").rglob("*.py") if p != Path(__file__).resolve()),
    ]
    adr = re.compile(r"\bADR[ -]?\d")
    cited = [_id(p) for p in sources if adr.search(p.read_text(encoding="utf-8"))]
    assert not cited
