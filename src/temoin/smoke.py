"""Smoke a running server with a scripted MCP client and no model: `uv run python -m temoin.smoke https://<host>`.

Checks health, the tool list, one create_task (a test task nobody films; it expires unused) and its get_verdict, the
capture page and llms.txt. One line per check; exit code 1 when any fails.
"""

from __future__ import annotations

import json
import sys
from typing import Any
from urllib.parse import urlsplit

import httpx

HEAD = {"accept": "application/json, text/event-stream", "content-type": "application/json", "mcp-protocol-version": "2025-06-18"}


def rpc(h: httpx.Client, base: str, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    r = h.post(f"{base}/mcp", headers=HEAD, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})
    r.raise_for_status()
    answer: dict[str, Any] = json.loads(r.text)
    if "error" in answer:
        raise RuntimeError(str(answer["error"].get("message")))
    result: dict[str, Any] = answer["result"]
    return result


def main() -> None:
    base = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8080").rstrip("/")
    failed = 0

    def check(name: str, ok: bool, said: str = "") -> None:
        nonlocal failed
        failed += 0 if ok else 1
        sys.stdout.write(f"{'ok  ' if ok else 'FAIL'} {name}{': ' + said if said else ''}\n")

    with httpx.Client(timeout=60) as h:
        health = h.get(f"{base}/healthz").json()
        check(
            "healthz",
            health.get("ok") is True,
            f"commit {health.get('commit')}, mode {health.get('mode')}, checker {health.get('checker')}",
        )
        tools = {t["name"] for t in rpc(h, base, "tools/list")["tools"]}
        check("tools/list", tools == {"create_task", "get_verdict", "get_track_record"}, ", ".join(sorted(tools)))
        made = rpc(
            h, base, "tools/call", {"name": "create_task", "arguments": {"description": "Smoke test task", "window_minutes": 5}}
        )
        sc = made.get("structuredContent", {})
        check("create_task", bool(sc.get("ok")) and sc.get("capture_url", "").startswith(base), sc.get("task_id", ""))
        got = rpc(h, base, "tools/call", {"name": "get_verdict", "arguments": {"task_id": sc.get("task_id", "")}})
        check("get_verdict", got.get("structuredContent", {}).get("status") == "awaiting_clip", got["content"][0]["text"][:60])
        url = urlsplit(sc.get("capture_url", ""))
        page = h.get(f"{base}{url.path}?{url.query}")
        check("capture page", page.status_code == 200 and sc.get("code", "?") in page.text)
        check("llms.txt", h.get(f"{base}/llms.txt").status_code == 200)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
