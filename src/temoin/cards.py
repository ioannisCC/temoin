"""The in-chat card (MCP Apps, and ChatGPT's own keys beside them): one document draws both tools' answers.

Keys for both hosts come from one place (the pattern from FindLand's connector, credited in DEPENDENCIES.md). The card
fetches nothing but the fonts and the evidence frame from Témoin's own address, declared in its CSP.
Bump VERSION on every visible change: hosts cache cards by URI.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Final

from mcp import types

EXTENSION: Final = "io.modelcontextprotocol/ui"
MIME: Final = "text/html;profile=mcp-app"
VERSION: Final = 1
URI: Final = f"ui://temoin/verdict-v{VERSION}.html"
ANY_VERSION: Final = re.compile(r"ui://temoin/verdict-v\d+\.html")
TEMPLATE: Final = (Path(__file__).parent / "card.html").read_text(encoding="utf-8")
SLOT: Final = '<script id="temoin-card" type="application/json">{}</script>'
if TEMPLATE.count(SLOT) != 1:
    raise RuntimeError("card.html must hold exactly one temoin-card slot")


def tool_meta() -> dict[str, Any]:
    return {"ui": {"resourceUri": URI}, "ui/resourceUri": URI, "openai/outputTemplate": URI}


def content_meta(base: str) -> dict[str, Any]:
    return {
        "ui": {"prefersBorder": False, "csp": {"resourceDomains": [base]}},
        "openai/widgetCSP": {"connect_domains": [], "resource_domains": [base]},
        "openai/widgetDescription": "Témoin's verdict on a task's clip: confirmed or unverified, the evidence second and why.",
    }


def resource(base: str) -> types.Resource:
    return types.Resource(
        uri=URI,
        name="temoin-verdict",
        title="Témoin verdict",
        description="The task's code while it waits, then the verdict with its evidence second.",
        mime_type=MIME,
        _meta=content_meta(base),
    )


def script_json(value: Any) -> str:
    """JSON that cannot close the <script> element it sits in."""
    return json.dumps(value).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def read(address: str, base: str) -> tuple[str, dict[str, Any]] | None:
    """The card at `address`; any version answers with the current document."""
    if not ANY_VERSION.fullmatch(address):
        return None
    page = TEMPLATE.replace(
        SLOT, f'<script id="temoin-card" type="application/json">{script_json({"base": base, "version": VERSION})}</script>'
    )
    return page, content_meta(base)
