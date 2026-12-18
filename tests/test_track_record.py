"""A worker's track record: what became of every task created under the agent's own private id for that worker.

There are no accounts, so the id is the only key to the record. It is kept as a hash: never in the database, the
events or the log.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from temoin import service
from temoin.fixtures import FakeChecker
from temoin.service import Temoin
from temoin.store import SCHEMA, Store, now_utc
from test_discovery import A2A, send
from test_roundtrip import call, heard, rpc, started

WORKER = "w_3f9c2a7e5b1d4e08a6c1"
NEVER_ISSUED = "pearl five"  # an unclear word is never handed out, so hearing it is always the wrong code


async def film(
    c: httpx.AsyncClient, checker: FakeChecker, temoin: Temoin, t: dict[str, Any], src: bytes, spoken: str | None = None
) -> None:
    """The worker sends `src` for task t; the checker hears `spoken` (the task's own code unless told otherwise)."""
    k = parse_qs(urlsplit(t["capture_url"]).query)["k"][0]
    checker.observation = heard(spoken or t["code"])
    up = await c.post(f"/c/{t['task_id']}/clip", params={"k": k}, content=src)
    assert up.status_code == 200, up.text
    await temoin.drain()


async def record(c: httpx.AsyncClient, worker: str = WORKER) -> tuple[str, dict[str, Any]]:
    out = await rpc(c, "tools/call", {"name": "get_track_record", "arguments": {"worker": worker}})
    assert not out["isError"], out
    text: str = out["content"][0]["text"]
    return text, out["structuredContent"]


async def test_confirmed_open_and_expired_tasks_are_counted(tmp_path: Path, clip: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async with started(tmp_path) as (c, checker, temoin):
        done = await call(c, "create_task", {"description": "Drop the parcel in the bin", "worker": WORKER})
        await film(c, checker, temoin, done, clip.read_bytes())
        waiting = await call(c, "create_task", {"description": "Close the box lid", "worker": WORKER, "window_minutes": 5})
        await call(c, "create_task", {"description": "Press the button"})  # no worker: in nobody's record

        text, r = await record(c)
        assert (r["ok"], r["tasks"], r["confirmed"], r["unverified"], r["expired"], r["open"]) == (True, 2, 1, 0, 0, 1)
        assert text == "Worker record: 2 tasks. 1 confirmed, 1 still open."
        assert [(e["task_id"], e["outcome"]) for e in r["recent"]] == [
            (waiting["task_id"], "open"),
            (done["task_id"], "confirmed"),
        ]
        assert r["recent"][1]["evidence_s"] == 2.4 and r["recent"][1]["page_url"] == f"http://localhost:8080/t/{done['task_id']}"
        assert r["first_seen"] <= r["last_seen"] and r["reasons"] == {} and r["mode"] == "fixture"

        later = now_utc() + timedelta(minutes=6)
        monkeypatch.setattr(service, "now_utc", lambda: later)  # the five-minute window closes with no clip
        text, r = await record(c)
        assert (r["tasks"], r["confirmed"], r["unverified"], r["expired"], r["open"]) == (2, 1, 0, 1, 0)
        assert r["recent"][0]["outcome"] == "expired" and r["recent"][0]["reason_code"] is None
        assert text == "Worker record: 2 tasks. 1 confirmed, 1 expired without a clip."


async def test_unverified_reasons_are_counted(tmp_path: Path, clip: Path, silent_clip: Path) -> None:
    async with started(tmp_path) as (c, checker, temoin):
        tasks = [await call(c, "create_task", {"description": "Press the button", "worker": WORKER}) for _ in range(4)]
        await film(c, checker, temoin, tasks[0], clip.read_bytes(), NEVER_ISSUED)
        await film(c, checker, temoin, tasks[1], clip.read_bytes() + b"\0" * 16, NEVER_ISSUED)  # new bytes, same take
        await film(c, checker, temoin, tasks[2], clip.read_bytes())  # tasks[0]'s exact bytes: reused_clip
        await film(c, checker, temoin, tasks[3], silent_clip.read_bytes())

        text, r = await record(c)
        assert (r["tasks"], r["confirmed"], r["unverified"], r["expired"], r["open"]) == (4, 0, 4, 0, 0)
        assert r["reasons"] == {"wrong_code": 2, "no_sound_track": 1, "reused_clip": 1}
        assert [e["reason_code"] for e in r["recent"]] == ["no_sound_track", "reused_clip", "wrong_code", "wrong_code"]
        assert text == "Worker record: 4 tasks. 0 confirmed, 4 unverified (wrong_code ×2, no_sound_track, reused_clip)."


async def test_create_task_returns_the_record_as_it_stood_before(tmp_path: Path, clip: Path) -> None:
    async with started(tmp_path) as (c, checker, temoin):
        args = {"description": "Drop the parcel in the bin", "worker": WORKER}
        first = await rpc(c, "tools/call", {"name": "create_task", "arguments": args})
        assert first["structuredContent"]["track_record"]["tasks"] == 0
        assert first["content"][0]["text"].endswith("\nWorker record before this task: no tasks yet under this id.")
        await film(c, checker, temoin, first["structuredContent"], clip.read_bytes())

        second = await rpc(c, "tools/call", {"name": "create_task", "arguments": args})
        before = second["structuredContent"]["track_record"]
        assert (before["tasks"], before["confirmed"], before["open"]) == (1, 1, 0)
        assert [e["task_id"] for e in before["recent"]] == [first["structuredContent"]["task_id"]]
        assert second["content"][0]["text"].endswith("\nWorker record before this task: 1 task. 1 confirmed.")

        plain = await rpc(c, "tools/call", {"name": "create_task", "arguments": {"description": "Drop the parcel in the bin"}})
        assert plain["structuredContent"]["track_record"] is None
        assert len(plain["content"][0]["text"].splitlines()) == 2 and "Worker record" not in plain["content"][0]["text"]

        other = await call(c, "create_task", {**args, "worker": "w_someone_else_0001"})
        assert other["track_record"]["tasks"] == 0  # one worker's tasks are never another's
        assert (await record(c))[1]["tasks"] == 2


async def test_the_worker_id_is_never_written_anywhere(tmp_path: Path, clip: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def nowhere() -> None:
        files = [f for f in tmp_path.rglob("*") if f.is_file()]
        assert any(f.name == "temoin.db" for f in files)
        for f in files:  # the database, its WAL, the clips and their traces
            assert WORKER.encode() not in f.read_bytes(), f.name

    async with started(tmp_path) as (c, checker, temoin):
        t = await call(c, "create_task", {"description": "Drop the parcel in the bin", "worker": WORKER})
        await film(c, checker, temoin, t, clip.read_bytes())
        assert (await record(c))[1]["confirmed"] == 1
        with closing(sqlite3.connect(tmp_path / "temoin.db")) as db:
            assert db.execute("SELECT worker_key FROM tasks").fetchall() == [(hashlib.sha256(WORKER.encode()).hexdigest()[:32],)]
        nowhere()
    nowhere()  # and after the store is closed and its WAL folded in
    logged = capsys.readouterr()
    assert "task.created" in logged.out and WORKER not in logged.out + logged.err


async def test_a_bad_worker_id_is_refused_and_an_unknown_one_reads_zeros(tmp_path: Path) -> None:
    async with started(tmp_path) as (c, _, _):
        for bad in ("short_id", "has spaces in it", "x" * 65, "w_3f9c2a7e/5b1d"):
            for tool, args in (
                ("get_track_record", {"worker": bad}),
                ("create_task", {"description": "Press it", "worker": bad}),
            ):
                out = await rpc(c, "tools/call", {"name": tool, "arguments": args})
                assert out["isError"] and out["structuredContent"]["refusal"] == "input_invalid", (tool, bad)
        missing = await rpc(c, "tools/call", {"name": "get_track_record", "arguments": {}})
        assert missing["isError"] and missing["structuredContent"]["refusal"] == "input_invalid"

        text, r = await record(c)
        assert (r["ok"], r["tasks"], r["confirmed"], r["unverified"], r["expired"], r["open"]) == (True, 0, 0, 0, 0, 0)
        assert (r["reasons"], r["recent"], r["first_seen"], r["last_seen"]) == ({}, [], None, None)
        assert text == "Worker record: no tasks yet under this id."


async def test_a2a_opens_a_task_for_a_worker_and_reads_the_record_from_a_data_part(tmp_path: Path) -> None:
    async with started(tmp_path) as (c, _, _):
        made = await c.post(
            "/a2a", headers=A2A, json=send(data={"skill": "create_task", "description": "Close the lid", "worker": WORKER})
        )
        assert made.json()["result"]["message"]["parts"][1]["data"]["track_record"]["tasks"] == 0
        read = await c.post("/a2a", headers=A2A, json=send(data={"skill": "get_track_record", "worker": WORKER}))
        text, data = read.json()["result"]["message"]["parts"]
        assert text["text"] == "Worker record: 1 task. 0 confirmed, 1 still open."
        assert (data["data"]["skill"], data["data"]["ok"], data["data"]["open"]) == ("get_track_record", True, 1)
        bad = await c.post("/a2a", headers=A2A, json=send(data={"skill": "get_track_record", "worker": "short"}))
        assert bad.json()["result"]["message"]["parts"][1]["data"]["refusal"] == "input_invalid"


async def test_an_old_database_gains_the_worker_key_in_place(tmp_path: Path) -> None:
    old = re.sub(r",\s*caller[^\n]*\n\s*worker_key[^\n]*\n\s*own_key[^\n]*", "", SCHEMA)
    assert "caller" not in old and "worker_key" not in old and "own_key" not in old
    path = tmp_path / "temoin.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript(old)
        db.execute(
            "INSERT INTO tasks (id, description, code, capture_token, created_at, expires_at, status, mode, updated_at)"
            " VALUES ('t_oldtask01', 'x', 'amber four', 'k', '2026-12-17T10:00:00Z', '2026-12-17T10:30:00Z',"
            " 'awaiting_clip', 'live', '2026-12-17T10:00:00Z')"
        )
        db.commit()
    store = Store(path)
    try:
        with closing(sqlite3.connect(path)) as db:
            assert {r[1] for r in db.execute("PRAGMA table_info(tasks)")} >= {"caller", "worker_key", "own_key"}
            assert "tasks_worker" in {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
            assert db.execute("SELECT worker_key FROM tasks").fetchall() == [("",)]
        assert await store.by_worker("") == []  # tasks with no worker are nobody's record
        old_row = await store.get("t_oldtask01")
        assert old_row is not None and old_row.own_key is False  # an old task was checked on the house key
    finally:
        store.close()
