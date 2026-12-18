"""Bring your own OpenAI key: the house key is capped each day; a caller's own key checks their clip and is never kept.

The key travels in a header (X-OpenAI-Key, or Authorization: Bearer sk-...), lives in memory until its check, and never
reaches SQLite, a file, a log line, an answer or a page. A task whose key was lost is never checked on the house key.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from temoin.fixtures import FakeChecker
from temoin.mcp_server import OWN_KEY_LINE
from temoin.service import KEY_LOST, Checker, Temoin
from test_roundtrip import HEAD, call, heard, started

KEY = "sk-test-" + "x" * 30  # obviously fake
A2A = {"content-type": "application/json", "a2a-version": "1.0"}


class Factory:
    """Stands in for main.own_checker_for: records each key it is handed and returns one fake checker."""

    def __init__(self) -> None:
        self.checker = FakeChecker()
        self.keys: list[str] = []

    def __call__(self, key: str) -> Checker:
        self.keys.append(key)
        return self.checker


async def create(
    c: httpx.AsyncClient, headers: dict[str, str], description: str = "Drop the parcel in the bin"
) -> tuple[str, dict[str, Any]]:
    """create_task over /mcp with extra request headers: the raw HTTP body and the tool result."""
    ask = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "create_task", "arguments": {"description": description}},
    }
    r = await c.post("/mcp", headers={**HEAD, **headers}, json=ask)
    assert r.status_code == 200, r.text
    result: dict[str, Any] = json.loads(r.text)["result"]
    return r.text, result


async def a2a_create(c: httpx.AsyncClient, headers: dict[str, str]) -> dict[str, Any]:
    ask = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "SendMessage",
        "params": {"message": {"messageId": "m", "role": "ROLE_USER", "parts": [{"text": "Close the box lid"}]}},
    }
    data: dict[str, Any] = (await c.post("/a2a", headers={**A2A, **headers}, json=ask)).json()["result"]["message"]["parts"][1][
        "data"
    ]
    return data


async def send_clip(c: httpx.AsyncClient, temoin: Temoin, t: dict[str, Any], clip: Path) -> None:
    k = parse_qs(urlsplit(t["capture_url"]).query)["k"][0]
    up = await c.post(f"/c/{t['task_id']}/clip", params={"k": k}, content=clip.read_bytes())
    assert up.status_code == 200, up.text
    await temoin.drain()


async def test_a_callers_key_checks_their_clip_and_is_never_kept(
    tmp_path: Path, clip: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    factory = Factory()
    async with started(tmp_path) as (c, house, temoin):
        temoin.own_checker = factory
        raw, created = await create(c, {"x-openai-key": KEY})
        t = created["structuredContent"]
        assert t["ok"] and t["own_key"] is True and created["content"][0]["text"].endswith(OWN_KEY_LINE)
        assert temoin._keys == {t["task_id"]: KEY}  # in memory only while the task waits for its clip

        factory.checker.observation = heard(t["code"])
        await send_clip(c, temoin, t, clip)
        assert factory.keys == [KEY] and factory.checker.calls == 1 and house.calls == 0
        assert temoin._keys == {}  # gone once the check ended
        v = await call(c, "get_verdict", {"task_id": t["task_id"]})
        assert (v["status"], v["verdict"]) == ("done", "confirmed")
        row = await temoin.store.get(t["task_id"])
        assert row is not None and row.own_key

        k = parse_qs(urlsplit(t["capture_url"]).query)["k"][0]
        pages = [await c.get(f"/t/{t['task_id']}"), await c.get(urlsplit(t["capture_url"]).path, params={"k": k})]
        answers = raw + json.dumps(v) + "".join(p.text for p in pages)
    out, err = capfd.readouterr()
    files = [f for f in tmp_path.rglob("*") if f.is_file()]
    assert any(f.name == "temoin.db" for f in files)
    assert KEY not in answers and KEY not in out and KEY not in err
    assert not [f.name for f in files if KEY.encode() in f.read_bytes()]


async def test_past_the_free_checks_only_a_callers_own_key_gets_a_task(tmp_path: Path, clip: Path) -> None:
    factory = Factory()
    async with started(tmp_path, daily_checks=0) as (c, house, temoin):
        temoin.own_checker = factory
        for headers in ({}, {"authorization": "Bearer an-oauth-token-not-an-openai-key"}):  # no key, so the house cap holds
            _, refused = await create(c, headers)
            body = refused["structuredContent"]
            assert refused["isError"] and body["refusal"] == "busy" and "X-OpenAI-Key" in body["next_step"]
        assert (await a2a_create(c, {}))["refusal"] == "busy"

        _, created = await create(c, {"authorization": f"Bearer {KEY}"})
        t = created["structuredContent"]
        assert t["ok"] and t["own_key"] is True
        factory.checker.observation = heard(t["code"])
        await send_clip(c, temoin, t, clip)
        v = await call(c, "get_verdict", {"task_id": t["task_id"]})
        assert (v["verdict"], house.calls, factory.keys) == ("confirmed", 0, [KEY])

        by_a2a = await a2a_create(c, {"x-openai-key": KEY})
        assert by_a2a["ok"] and by_a2a["own_key"] is True and temoin._keys == {by_a2a["task_id"]: KEY}


async def test_a_malformed_key_is_refused_without_being_echoed(tmp_path: Path) -> None:
    bad = ["sk-short", "sk-" + "x" * 24 + "$%^", "sk-" + "y" * 301]
    async with started(tmp_path) as (c, _, temoin):
        for sent in bad:
            raw, refused = await create(c, {"x-openai-key": sent})
            assert refused["isError"] and refused["structuredContent"]["refusal"] == "input_invalid"
            assert sent not in raw
        raw, refused = await create(c, {"authorization": "Bearer sk-" + "z" * 24 + " extra"})
        assert refused["structuredContent"]["refusal"] == "input_invalid" and "zzzz" not in raw
        assert await temoin.store.counts() == {} and temoin._keys == {}  # nothing was created


async def test_a_key_lost_in_a_restart_ends_unverified_never_on_the_house_key(tmp_path: Path, clip: Path) -> None:
    async with started(tmp_path) as (c, _, _temoin):
        _, created = await create(c, {"x-openai-key": KEY})
        t = created["structuredContent"]
    factory = Factory()
    async with started(tmp_path) as (c, house, temoin):  # a new process: the key went with the old one's memory
        temoin.own_checker = factory
        house.observation = heard(t["code"])  # a house check would confirm: it must never run
        await send_clip(c, temoin, t, clip)
        v = await call(c, "get_verdict", {"task_id": t["task_id"]})
        assert (v["verdict"], v["reason_code"]) == ("unverified", "check_failed")
        assert KEY_LOST.capitalize() in v["reason"]
        row = await temoin.store.get(t["task_id"])
        assert row is not None and row.usage["error"] == KEY_LOST
        assert house.calls == 0 and factory.keys == []


async def test_sweep_lets_go_of_keys_whose_window_closed(tmp_path: Path) -> None:
    async with started(tmp_path) as (c, _, temoin):
        _, late = await create(c, {"x-openai-key": KEY})
        _, open_ = await create(c, {"x-openai-key": KEY})
        gone = late["structuredContent"]["task_id"]
        await temoin.store._run("UPDATE tasks SET expires_at = ? WHERE id = ?", ("2000-01-01T00:00:00Z", gone))
        await temoin.sweep()
        assert list(temoin._keys) == [open_["structuredContent"]["task_id"]]
