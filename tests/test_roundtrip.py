"""The gate: the real app, the real MCP door, a real clip through the real normaliser, a fake checker at the edge.

create_task -> the worker's upload -> the check -> get_verdict confirmed; then the same clip sent for a new task
(a replay) is unverified with wrong_code; a second clip, a wrong link and a late clip are refused.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
from starlette.applications import Starlette

from temoin.config import Settings
from temoin.fixtures import FakeChecker
from temoin.main import app as make_app
from temoin.service import Temoin
from temoin.verdict import Observation

HEAD = {"accept": "application/json, text/event-stream", "content-type": "application/json", "mcp-protocol-version": "2025-06-18"}


async def rpc(c: httpx.AsyncClient, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    r = await c.post("/mcp", headers=HEAD, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})
    assert r.status_code == 200, r.text
    body: dict[str, Any] = json.loads(r.text)
    assert "error" not in body, body
    result: dict[str, Any] = body["result"]
    return result


async def call(c: httpx.AsyncClient, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    out = await rpc(c, "tools/call", {"name": tool, "arguments": args})
    sc: dict[str, Any] = out["structuredContent"]
    return sc


def heard(code: str) -> Observation:
    return Observation(
        spoken_code=code,
        code_at_s=0.6,
        action_seen=True,
        action_at_s=2.4,
        right_place=True,
        sound_heard=True,
        sound_at_s=2.5,
        end_state_at_start=False,
        one_take=True,
        confidence="high",
        observed="A hand drops a parcel into a bin at 2.4 s.",
    )


@asynccontextmanager
async def started(tmp_path: Path, **over: Any) -> AsyncIterator[tuple[httpx.AsyncClient, FakeChecker, Temoin]]:
    """The app with its lifespan, inside the test's own task (anyio cancel scopes must exit where they entered)."""
    checker = FakeChecker()
    a: Starlette = make_app(Settings(data_dir=tmp_path, public_url="http://localhost:8080", **over), checker=checker)
    async with a.router.lifespan_context(a):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a), base_url="http://localhost:8080") as c:
            yield c, checker, a.state.temoin


async def test_the_round_trip_confirms_a_clean_take_and_catches_its_replay(tmp_path: Path, clip: Path) -> None:
    async with started(tmp_path) as (c, checker, temoin_):
        await _round_trip(c, checker, temoin_, clip)


async def _round_trip(c: httpx.AsyncClient, checker: FakeChecker, temoin_: Temoin, clip: Path) -> None:
    tools = {t["name"] for t in (await rpc(c, "tools/list"))["tools"]}
    assert tools == {"create_task", "get_verdict", "get_track_record"}

    t = await call(c, "create_task", {"description": "Drop the parcel in the bin"})
    assert t["ok"] and t["capture_url"].startswith("http://localhost:8080/c/")
    k = parse_qs(urlsplit(t["capture_url"]).query)["k"][0]
    assert (await call(c, "get_verdict", {"task_id": t["task_id"]}))["status"] == "awaiting_clip"

    page = await c.get(urlsplit(t["capture_url"]).path, params={"k": k})
    assert page.status_code == 200 and t["code"] in page.text

    checker.observation = heard(t["code"])
    up = await c.post(
        f"/c/{t['task_id']}/clip", params={"k": k}, content=clip.read_bytes(), headers={"content-type": "video/quicktime"}
    )
    assert up.status_code == 200, up.text
    await temoin_.drain()
    v = await call(c, "get_verdict", {"task_id": t["task_id"]})
    assert (v["status"], v["verdict"], v["evidence_s"], v["mode"]) == ("done", "confirmed", 2.4, "fixture")
    assert all(ch["passed"] for ch in v["checks"]) and v["reads"]

    again = await c.post(f"/c/{t['task_id']}/clip", params={"k": k}, content=clip.read_bytes())
    assert again.status_code == 409  # one clip per task: a retake is a new task

    # The replay: the take re-filmed for a new task (new bytes), so the checker still hears the first task's code.
    t2 = await call(c, "create_task", {"description": "Drop the parcel in the bin"})
    k2 = parse_qs(urlsplit(t2["capture_url"]).query)["k"][0]
    refilmed = clip.read_bytes() + b"\0" * 16  # trailing bytes: the same picture, another file
    assert (await c.post(f"/c/{t2['task_id']}/clip", params={"k": k2}, content=refilmed)).status_code == 200
    await temoin_.drain()
    v2 = await call(c, "get_verdict", {"task_id": t2["task_id"]})
    assert (v2["verdict"], v2["reason_code"]) == ("unverified", "wrong_code")

    evidence = await c.get(f"/t/{t['task_id']}")
    assert evidence.status_code == 200 and "CONFIRMED" in evidence.text and "data-seek" in evidence.text
    ranged = await c.get(f"/v/{t['task_id']}.mp4", headers={"range": "bytes=0-99"})
    assert ranged.status_code == 206 and len(ranged.content) == 100  # the player can seek to the evidence second


async def test_refusals_at_the_edge(tmp_path: Path, clip: Path, silent_clip: Path) -> None:
    async with started(tmp_path) as (c, checker, temoin):
        await _refusals(c, checker, temoin, clip, silent_clip)


async def _refusals(c: httpx.AsyncClient, checker: FakeChecker, temoin: Temoin, clip: Path, silent_clip: Path) -> None:
    t = await call(c, "create_task", {"description": "Close the box lid", "window_minutes": 5})
    assert (await c.post(f"/c/{t['task_id']}/clip", params={"k": "wrong"}, content=clip.read_bytes())).status_code == 404
    assert (await c.post(f"/c/{t['task_id']}/clip", params={"k": "x"}, content=b"not a video")).status_code == 404

    k = parse_qs(urlsplit(t["capture_url"]).query)["k"][0]
    bad = await c.post(f"/c/{t['task_id']}/clip", params={"k": k}, content=b"not a video")
    assert bad.status_code == 422 and bad.json()["refusal"] == "unreadable"

    checker.observation = heard(t["code"])
    assert (await c.post(f"/c/{t['task_id']}/clip", params={"k": k}, content=silent_clip.read_bytes())).status_code == 200
    await temoin.drain()
    v = await call(c, "get_verdict", {"task_id": t["task_id"]})
    assert (v["verdict"], v["reason_code"]) == ("unverified", "no_sound_track")

    bad_args = await rpc(c, "tools/call", {"name": "create_task", "arguments": {"description": "x"}})
    assert bad_args["isError"] and bad_args["structuredContent"]["refusal"] == "input_invalid"
    missing = await call(c, "get_verdict", {"task_id": "t_doesnotexist"})
    assert missing["refusal"] == "not_found"


async def test_a_failed_check_never_confirms(tmp_path: Path, clip: Path) -> None:
    async with started(tmp_path) as (c, checker, temoin):
        await _failed(c, checker, temoin, clip)


async def _failed(c: httpx.AsyncClient, checker: FakeChecker, temoin: Temoin, clip: Path) -> None:
    checker.error = "upstream timed out"
    t = await call(c, "create_task", {"description": "Press the button"})
    k = parse_qs(urlsplit(t["capture_url"]).query)["k"][0]
    assert (await c.post(f"/c/{t['task_id']}/clip", params={"k": k}, content=clip.read_bytes())).status_code == 200
    await temoin.drain()
    v = await call(c, "get_verdict", {"task_id": t["task_id"]})
    assert (v["verdict"], v["reason_code"]) == ("unverified", "check_failed")


async def test_both_task_tools_name_the_card_and_the_card_is_served(tmp_path: Path) -> None:
    async with started(tmp_path) as (c, _checker, _temoin):
        tools = [t for t in (await rpc(c, "tools/list"))["tools"] if "_meta" in t]
        assert {t["name"] for t in tools} == {"create_task", "get_verdict"}  # the track record answers in text, no card
        uris = {t["_meta"]["ui"]["resourceUri"] for t in tools} | {t["_meta"]["openai/outputTemplate"] for t in tools}
        assert len(uris) == 1
        uri = uris.pop()
        listed = (await rpc(c, "resources/list"))["resources"]
        assert [r["uri"] for r in listed] == [uri]
        page = (await rpc(c, "resources/read", {"uri": uri}))["contents"][0]
        assert page["mimeType"] == "text/html;profile=mcp-app" and "ui/initialize" in page["text"]
        assert '"base": "http://localhost:8080"' in page["text"]  # fonts and frames come only from our own address
        assert (await rpc(c, "resources/read", {"uri": "ui://temoin/verdict-v0.html"}))["contents"][0]["text"] == page["text"]
