"""The home page and the agent-facing text twin. The full landing page is built last; this holds its place."""

from __future__ import annotations

from typing import Final

from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import BaseRoute, Route

from temoin.service import Temoin
from temoin.web import e, shell

LLMS: Final = """# Témoin

> Checks, from a short phone clip, that a real-world task actually happened before an agent pays for it.

MCP server (Streamable HTTP, no auth): {url}/mcp

- create_task(description, window_minutes=30) -> task_id, code, capture_url, expires_at
- get_verdict(task_id, wait=false) -> status, verdict (confirmed | unverified), evidence_s, reason, checks, reads

The worker films the task in one take on capture_url and says the spoken code first. GPT-6.3 Astra reads the clip's
frames and sound on one timeline; code decides the verdict from what it reports. Release payment only on confirmed.
"""


def routes(app: Temoin) -> list[BaseRoute]:
    async def home(request: Request) -> Response:
        body = f"""<main class="home">
<header class="brand"><a href="/" class="wordmark">Témoin</a></header>
<h1 class="task">Receipts for the physical world.</h1>
<p class="lede">Témoin checks, from a short phone clip, that a real-world task actually happened before your agent pays for it.</p>
<p class="mono">MCP: {e(app.cfg.public_url)}/mcp</p>
</main>"""
        return shell("Témoin · Receipts for the physical world", body, page="home")

    async def llms(request: Request) -> Response:
        return PlainTextResponse(LLMS.format(url=app.cfg.public_url))

    return [Route("/", home, methods=["GET", "HEAD"]), Route("/llms.txt", llms, methods=["GET"])]
