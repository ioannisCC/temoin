"""The ASGI app: /mcp (stateless Streamable HTTP, JSON answers), the capture and evidence pages, the clip, /healthz.

Run: `uv run uvicorn --factory temoin.main:app --port 8080`. Hosts allowed: the one public address and this
machine.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Final
from urllib.parse import urlsplit

from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.responses import RedirectResponse
from starlette.routing import BaseRoute, Mount
from starlette.types import Receive, Scope, Send

from temoin import landing, web
from temoin.astra import Astra
from temoin.config import Settings, from_env
from temoin.discovery import Discovery
from temoin.fixtures import FakeChecker
from temoin.log import emit
from temoin.mcp_server import build_server
from temoin.service import Checker, Temoin
from temoin.store import Store

LOCAL: Final = ("localhost", "127.0.0.1", "0.0.0.0")  # noqa: S104  Host header names allowed, not a bind
RAILWAY_HEALTH: Final = "healthcheck.railway.app"


def transport_security(public_url: str, also: tuple[str, ...] = ()) -> TransportSecuritySettings:
    url = urlsplit(public_url)
    names = [n for n in (url.hostname, *also, *LOCAL, RAILWAY_HEALTH) if n]
    hosts = [url.netloc, *(h for n in names for h in (n, f"{n}:*"))]
    origins = [f"{url.scheme}://{url.netloc}", *(o for n in LOCAL for o in (f"http://{n}", f"http://{n}:*"))]
    origins += [f"https://{h}" for h in also]
    origins += ["https://chatgpt.com", "https://chat.openai.com", "https://claude.ai"]
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=list(dict.fromkeys(hosts)),
        allowed_origins=list(dict.fromkeys(origins)),
    )


def _astra(cfg: Settings, key: str) -> Astra:
    return Astra(key, cfg.model, reasoning=cfg.reasoning, max_reads=cfg.max_reads, max_input_tokens=cfg.max_input_tokens)


def checker_for(cfg: Settings) -> Checker | None:
    if cfg.fixture:
        return FakeChecker()
    if cfg.openai_api_key:
        return _astra(cfg, cfg.openai_api_key)
    return None  # fail closed: no key, no checks; every clip ends unverified with check_failed


def own_checker_for(cfg: Settings) -> Callable[[str], Checker]:
    """A checker on a caller's own OpenAI key: the same model and settings as the house one. Fixture mode calls no model."""
    if cfg.fixture:
        return lambda _key: FakeChecker()
    return lambda key: _astra(cfg, key)


def app(
    settings: Settings | None = None, checker: Checker | None = None, own_checker: Callable[[str], Checker] | None = None
) -> Starlette:
    cfg = settings or from_env()
    store = Store(cfg.data_dir / "temoin.db")
    temoin = Temoin(cfg, store, checker or checker_for(cfg), own_checker or own_checker_for(cfg))
    server = build_server(temoin)
    mcp_app = server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=transport_security(cfg.public_url, cfg.also_hosts),
        host="0.0.0.0",  # noqa: S104  the container's port; Railway's proxy is the only way in
    )

    @asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncIterator[None]:
        emit("config.resolved", cfg.public_view())
        await temoin.resume()

        async def sweeper() -> None:
            while True:
                await asyncio.sleep(60)
                try:
                    await temoin.sweep()
                except Exception as e:  # noqa: BLE001  a failed sweep is logged and retried next minute
                    emit("sweep.failed", {"error": type(e).__name__})

        sweeping = asyncio.create_task(sweeper())
        async with server.session_manager.run():
            yield
        sweeping.cancel()
        await temoin.drain()
        store.close()

    async def mcp_or_page(scope: Scope, receive: Receive, send: Send) -> None:
        """A person who opens /mcp in a browser lands on the connect steps; MCP clients never ask for HTML."""
        if scope["type"] == "http" and scope["method"] == "GET" and scope["path"] == "/mcp":
            accept = Headers(scope=scope).get("accept", "")
            if "text/html" in accept and "text/event-stream" not in accept:
                await RedirectResponse("/#connect", status_code=303)(scope, receive, send)
                return
        await mcp_app(scope, receive, send)

    routes: list[BaseRoute] = [
        *landing.routes(temoin),
        *Discovery(temoin).routes(),
        *web.routes(temoin),
        Mount("/", app=mcp_or_page),
    ]
    starlette = Starlette(routes=routes, lifespan=lifespan)
    starlette.state.temoin = temoin
    return starlette
