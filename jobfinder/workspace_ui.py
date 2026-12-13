"""Shared navigation, appearance and quick search in each server-rendered screen."""

import base64
import hashlib
from html import escape
from pathlib import Path

from .hosted_access import is_hosted

_UI = Path(__file__).with_name("ui")
STYLE = (_UI / "workspace.css").read_text(encoding="utf-8")
_NAV = (_UI / "workspace.html").read_text(encoding="utf-8")
_SCRIPT = (_UI / "workspace.js").read_text(encoding="utf-8")
_THEME = (_UI / "theme.js").read_text(encoding="utf-8")
THEME_HEAD = '<script data-workspace-theme>' + _THEME + '</script>'
# The paste/import preview admits just the two immutable shared scripts.
SHELL_HASHES = " ".join(
    "'sha256-" + base64.b64encode(hashlib.sha256(script.encode()).digest()).decode("ascii") + "'"
    for script in (_THEME, _SCRIPT)
)


def navigation(active: str) -> str:
    """Keep the current feed link available for catalog navigation."""
    html = _NAV.replace('data-page="' + escape(active) + '"', 'aria-current="page"', 1)
    hosted = is_hosted()
    if hosted:
        html = html.partition("<!-- LOCAL -->")[0] + html.partition("<!-- END LOCAL -->")[2]
    mode = "Private cloud workspace" if hosted else "Local workspace"
    expanded = active in {"autofill", "outreach", "leads", "markets", "setup"}
    return (html.replace("<!-- PAGE -->", escape(active)).replace("<!-- WORKSPACE MODE -->", mode)
            .replace("<!-- EXPAND -->", " open" if expanded else "") + "<script data-rt-shell>" + _SCRIPT + "</script>")


def workspace(markup: str, active: str) -> str:
    """Call on a trusted page template before substituting user-supplied data."""
    return (markup.replace("</head>", f"{THEME_HEAD}<style>{STYLE}</style></head>", 1)
            .replace("<!-- WORKSPACE -->", navigation(active), 1))
