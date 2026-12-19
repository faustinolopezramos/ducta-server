# Configuration file for the Sphinx documentation builder: ducta-server.
#
# The same theme, extensions and palette as Ducta's documentation, so the two sites read
# as one product. https://www.sphinx-doc.org/en/master/usage/configuration.html

import os
import pathlib
import re
import sys

# -- Project information -----------------------------------------------------

project = "ducta-server"
copyright = "2024-2026, Faustino Lopez Ramos"
author = "Faustino Lopez Ramos"


def _get_version():
    """The version in pyproject.toml, so the docs never name another."""
    pyproject = pathlib.Path(__file__).parent.parent / "pyproject.toml"
    if not pyproject.exists():
        return "unknown"
    match = re.search(
        r'^version\s*=\s*["\']([^"\']+)["\']', pyproject.read_text(encoding="utf-8"), re.MULTILINE
    )
    return match.group(1) if match else "unknown"


release = _get_version()
version = release

rst_epilog = f".. |release| replace:: {release}"

# -- General configuration ---------------------------------------------------

extensions = [
    "sphinx.ext.intersphinx",
    "myst_parser",
    "sphinx_copybutton",
    "sphinx_design",
]

templates_path = []

# Every page is reStructuredText (.rst). README.rst is the folder's index on GitHub; vision.md is the product's internal
# direction, not documentation for users.
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store", "README.rst", "vision.rst"]

# Only the repository's CHANGELOG.md and SECURITY.md are Markdown: changelog.rst and
# security.rst include them with MyST's parser.
source_suffix = {".rst": "restructuredtext"}

master_doc = "index"

# -- Options for HTML output -------------------------------------------------

html_theme = "furo"
html_static_path = ["_static", "img"]
html_css_files = ["custom.css"]
html_title = "ducta-server"
html_favicon = "img/ducta-favicon.svg"

# Palette: read from the web app's own theme, ui/src/theme/ducta-theme.css
# (docs/_palette.py), so the docs and the app always share their colours.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _palette import furo_palette, read_tokens  # noqa: E402

_FONT_SANS = (
    "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
)
_FONT_MONO = "'JetBrains Mono', 'Fira Code', 'SFMono-Regular', Menlo, Consolas, monospace"
_FONTS = {"font-stack": _FONT_SANS, "font-stack--monospace": _FONT_MONO}

_light_tokens, _dark_tokens = read_tokens()
_LIGHT_PALETTE = {**_FONTS, **furo_palette(_light_tokens)}
_DARK_PALETTE = {**_FONTS, **furo_palette(_dark_tokens)}

pygments_style = "_pygments_ducta.DuctaLight"
pygments_dark_style = "_pygments_ducta.DuctaDark"

html_theme_options = {
    "light_logo": "ducta-logo.svg",
    "dark_logo": "ducta-logo-dark.svg",
    "sidebar_hide_name": False,
    "light_css_variables": _LIGHT_PALETTE,
    "dark_css_variables": _DARK_PALETTE,
    "source_repository": "https://github.com/faustinolopezramos/ducta-server/",
    "source_branch": "main",
    "source_directory": "docs/",
    "footer_icons": [
        {
            "name": "GitHub",
            "url": "https://github.com/faustinolopezramos/ducta-server",
            "html": (
                '<svg stroke="currentColor" fill="currentColor" '
                'stroke-width="0" viewBox="0 0 16 16" width="1em" height="1em">'
                '<path fill-rule="evenodd" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 '
                "6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01."
                "37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-"
                ".01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52."
                "28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15"
                "-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-."
                "27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.0"
                "8 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.5"
                "4.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8."
                '013 0 0 0 16 8c0-4.42-3.58-8-8-8z"></path></svg>'
            ),
            "class": "",
        },
    ],
}

# -- Intersphinx: pipelines, configuration and quality are Ducta's ----------------
#
# :doc:`ducta:configuration` and :ref:`ducta:<label>` link to the engine's documentation.

intersphinx_mapping = {
    "ducta": ("https://ducta.readthedocs.io/en/stable/", None),
}
# Only explicit `ducta:` references go to Ducta's site: a typo in a local reference
# stays an error instead of quietly resolving there.
intersphinx_disabled_reftypes = ["*"]

# -- Options for MyST --------------------------------------------------------

myst_enable_extensions = [
    "colon_fence",
    "deflist",
    "fieldlist",
    "substitution",
]

myst_heading_anchors = 3
