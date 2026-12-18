"""The holes the adversarial review found (2026-12-17), each pinned by a test so it stays closed.

Shared codes and reused clips, a race between two uploads, several codes recited, NaN or out-of-clip seconds, a
screen being filmed, the daily cap, and the client-mode read loop against a fake Responses API.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import math
import wave
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from pydantic import ValidationError

from temoin import astra, codes, media
from temoin.astra import Astra
from temoin.contracts import CreateTaskArgs
from temoin.fixtures import whole_clip_reads
from temoin.service import TooManyOpen
from temoin.verdict import Observation, decide
from test_roundtrip import call, heard, started

CODE = "amber four"


def obs(**over: Any) -> Observation:
    base: dict[str, Any] = heard(CODE).model_dump()
    base.update(action_at_s=4.6, sound_at_s=4.7, code_at_s=1.1)
    base.update(over)
    return Observation(**base)


def reason(o: Observation) -> str | None:
    return decide(o, code=CODE, reads=whole_clip_reads(8.0, 4.6), duration_s=8.0, has_audio=True).reason_code


# -- codes -------------------------------------------------------------------------------------------------------------


def test_a_transcript_must_hold_exactly_the_tasks_code() -> None:
    assert codes.match(CODE, "violet two, ruby six, amber four, onyx nine")[0] == "several_codes"
    assert codes.match(CODE, "amber 44")[0] == "not_heard"
    assert codes.match(CODE, "Amber four. Amber four.") == ("heard", None)
    assert codes.match(CODE, "ruby six") == ("wrong_code", "ruby six")
    assert reason(obs(spoken_code="violet two amber four")) == "several_codes"


def test_new_codes_avoid_every_open_one() -> None:
    every = {f"{w} {n}" for w in codes.ISSUED for n in codes.NUMBERS}
    assert len(every) == 512 and not any(w in codes.UNCLEAR for w in codes.ISSUED)
    assert codes.match(CODE, "pearl five")[0] == "wrong_code"  # an unclear word is never issued, still recognised
    last = sorted(every)[0]
    assert codes.new_code(every - {last}) == last
    assert codes.new_code(every) is None


# -- the report ----------------------------------------------------------------------------------------------------------


def test_nan_and_out_of_clip_seconds_never_confirm() -> None:
    with pytest.raises(ValidationError):
        obs(sound_at_s=math.nan)
    with pytest.raises(ValidationError):
        Observation.model_validate(json.loads(json.dumps({**obs().model_dump(), "sound_at_s": math.nan})))
    assert reason(obs(sound_at_s=99.0, action_at_s=99.0)) == "unsure"
    assert reason(obs(code_at_s=-1.0)) == "unsure"


def test_a_screen_being_filmed_is_refused() -> None:
    assert reason(obs(screen_or_playback=True)) == "screen_replay"


# -- the door ------------------------------------------------------------------------------------------------------------


async def test_the_same_bytes_for_a_second_task_are_refused_without_a_check(tmp_path: Path, clip: Path) -> None:
    async with started(tmp_path) as (c, checker, temoin):
        first = await call(c, "create_task", {"description": "Drop the parcel in the bin"})
        second = await call(c, "create_task", {"description": "Drop the parcel in the bin"})
        assert first["code"] != second["code"]
        assert codes.is_valid(first["code"]) and first["code"] in await temoin.store.recent_codes()
        for t in (first, second):
            k = parse_qs(urlsplit(t["capture_url"]).query)["k"][0]
            checker.observation = heard(t["code"])  # even a checker that hears the right code is never asked
            assert (await c.post(f"/c/{t['task_id']}/clip", params={"k": k}, content=clip.read_bytes())).status_code == 200
            await temoin.drain()
        assert checker.calls == 1
        v = await call(c, "get_verdict", {"task_id": second["task_id"]})
        assert (v["verdict"], v["reason_code"]) == ("unverified", "reused_clip")


async def test_two_uploads_at_once_keep_one_clip_and_its_own_file(tmp_path: Path, clip: Path, silent_clip: Path) -> None:
    async with started(tmp_path) as (c, checker, temoin):
        t = await call(c, "create_task", {"description": "Press the button"})
        k = parse_qs(urlsplit(t["capture_url"]).query)["k"][0]
        checker.observation = heard(t["code"])
        a, b = await asyncio.gather(
            c.post(f"/c/{t['task_id']}/clip", params={"k": k}, content=clip.read_bytes()),
            c.post(f"/c/{t['task_id']}/clip", params={"k": k}, content=silent_clip.read_bytes()),
        )
        assert sorted([a.status_code, b.status_code]) == [200, 409]
        await temoin.drain()
        row = await temoin.store.get(t["task_id"])
        assert row is not None and row.clip_path is not None
        kept = await media.probe(Path(row.clip_path))
        assert kept.duration_s == pytest.approx(row.duration_s or 0, abs=0.05)
        assert len(list((tmp_path / "clips").glob(f"{t['task_id']}-*.mp4"))) == 1  # the loser's file is gone


async def test_the_daily_cap_refuses_before_reading_the_clip(tmp_path: Path, clip: Path, silent_clip: Path) -> None:
    async with started(tmp_path, daily_checks=1) as (c, checker, temoin):
        sent = []
        tasks = [await call(c, "create_task", {"description": "Close the box lid"}) for _ in range(2)]  # both before the cap
        for t, src in zip(tasks, (clip, silent_clip), strict=True):
            k = parse_qs(urlsplit(t["capture_url"]).query)["k"][0]
            checker.observation = heard(t["code"])
            sent.append(await c.post(f"/c/{t['task_id']}/clip", params={"k": k}, content=src.read_bytes()))
            await temoin.drain()
        assert [r.status_code for r in sent] == [200, 429]
        assert sent[1].json()["refusal"] == "busy"


# -- the read loop ---------------------------------------------------------------------------------------------------------


class FakeResponses:
    """Plays the Responses API: a metadata call, a whole-clip read, a read past the end, then the report."""

    def __init__(self, report: dict[str, Any], *, rounds: int = 3, obeys_no_tools: bool = False) -> None:
        self.report = report
        self.rounds = rounds
        self.obeys_no_tools = obeys_no_tools  # answers with the report when tool_choice is "none"
        self.sent: list[dict[str, Any]] = []

    async def create(self, **params: Any) -> dict[str, Any]:
        self.sent.append(params)
        n = len(self.sent)
        usage = {"input_tokens": 1000, "output_tokens": 50}
        if self.obeys_no_tools and params.get("tool_choice") == "none":
            return {"id": "rz", "status": "completed", "usage": usage, "output_text": json.dumps(self.report)}
        if n == 1:
            return {"id": "r1", "usage": usage, "output": [{"type": "video_metadata_call", "call_id": "m"}]}
        if n == 2:
            whole = {"type": "video_read_call", "call_id": "w", "start_seconds": 0, "end_seconds": 99, "frames": {"fps": 2}}
            return {"id": "r2", "usage": usage, "output": [whole]}
        if n <= self.rounds:
            past = {"type": "video_read_call", "call_id": "p", "start_seconds": 3.98, "end_seconds": 4.0, "frames": {"fps": 8}}
            return {"id": f"r{n}", "usage": usage, "output": [past]}
        return {"id": "rz", "status": "completed", "usage": usage, "output_text": json.dumps(self.report)}


def astra_with(fake: FakeResponses) -> Astra:
    a = Astra("sk-test", "gpt-6.3-astra", reasoning="low", max_reads=10, max_input_tokens=100_000)
    a.client = type("C", (), {"beta": type("B", (), {"responses": fake})()})()
    return a


async def test_the_read_loop_serves_reads_by_the_rules_and_parses_the_report(clip: Path) -> None:
    meta = await media.probe(clip)
    report = {**heard(CODE).model_dump(), "code_at_s": 0.5, "action_at_s": 1.0, "sound_at_s": 1.0}
    fake = FakeResponses(report)
    result = await astra_with(fake).check(clip, meta, "Drop the parcel in the bin")
    assert result.error is None and result.observation is not None
    meta_out = fake.sent[1]["input"][0]
    assert meta_out["type"] == "video_metadata_call_output" and meta_out["output"]["duration_seconds"] == meta.duration_s
    read_out = fake.sent[2]["input"][0]["output"]
    times = [f["timestamp_seconds"] for f in read_out["frames"]]
    assert times == sorted(times) and times[0] >= 0 and times[-1] < meta.duration_s
    wav = base64.b64decode(read_out["audio"]["audio_url"].split(",", 1)[1])
    with wave.open(io.BytesIO(wav)) as w:  # a real header, and at least 12.5 ms of sound
        assert w.getframerate() == 16_000 and w.getnframes() >= 200
    past_end = fake.sent[3]["input"][0]["output"]
    assert isinstance(past_end, str) or past_end.get("frames")  # never an output with no frame when frames were asked
    assert result.reads[0].start_s == 0 and result.reads[0].end_s == pytest.approx(meta.duration_s)


async def test_the_last_turn_must_report_from_the_reads_it_has(clip: Path) -> None:
    """A model that keeps asking to read is told, on its last turn, that it may not: it reports instead."""
    meta = await media.probe(clip)
    report = {**heard(CODE).model_dump(), "code_at_s": 0.5, "action_at_s": 1.0, "sound_at_s": 1.0}
    fake = FakeResponses(report, rounds=50, obeys_no_tools=True)
    result = await astra_with(fake).check(clip, meta, "Drop the parcel in the bin")
    assert result.error is None and result.observation is not None
    assert fake.sent[-1].get("tool_choice") == "none" and all("tool_choice" not in p for p in fake.sent[:-1])
    assert len(fake.sent) == astra.MAX_STEPS


async def test_the_step_limit_ends_without_a_report(clip: Path) -> None:
    meta = await media.probe(clip)
    fake = FakeResponses({}, rounds=50)
    result = await astra_with(fake).check(clip, meta, "Drop the parcel in the bin")
    assert result.observation is None and result.error and "step limit" in result.error


async def test_one_caller_cannot_hold_every_code(tmp_path: Path) -> None:
    """Past open_per_caller open tasks, the same address is refused; another address still gets a code."""
    async with started(tmp_path, open_per_caller=2) as (c, _, _):
        ask = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "SendMessage",
            "params": {"message": {"messageId": "m", "role": "ROLE_USER", "parts": [{"text": "Drop the parcel in the bin"}]}},
        }
        a2a = {"content-type": "application/json", "a2a-version": "1.0"}
        bodies = [(await c.post("/a2a", headers={**a2a, "x-real-ip": "203.0.113.7"}, json=ask)).json() for _ in range(3)]
        assert [b["result"]["message"]["parts"][1]["data"]["ok"] for b in bodies] == [True, True, False]
        assert bodies[2]["result"]["message"]["parts"][1]["data"]["refusal"] == "too_many_open"
        other = (await c.post("/a2a", headers={**a2a, "x-real-ip": "198.51.100.4"}, json=ask)).json()
        assert other["result"]["message"]["parts"][1]["data"]["ok"] is True


def test_also_hosts_are_allowed() -> None:
    from temoin.config import from_env
    from temoin.main import transport_security

    cfg = from_env({"TEMOIN_PUBLIC_URL": "https://temoin.dev", "TEMOIN_ALSO_HOSTS": "old.up.railway.app, temoin.dev"})
    assert cfg.also_hosts == ("old.up.railway.app", "temoin.dev")
    ts = transport_security(cfg.public_url, cfg.also_hosts)
    assert "temoin.dev" in ts.allowed_hosts and "old.up.railway.app" in ts.allowed_hosts
    assert "https://old.up.railway.app" in ts.allowed_origins


# -- the Codex launch review (2026-12-18): races past the caps, the read edges, malformed A2A ----------------------------


async def test_uploads_at_once_cannot_pass_the_daily_cap_together(tmp_path: Path, clip: Path) -> None:
    async with started(tmp_path, daily_checks=1) as (c, checker, temoin):
        tasks = [await call(c, "create_task", {"description": "Close the box lid"}) for _ in range(4)]
        checker.observation = heard(tasks[0]["code"])
        sent = await asyncio.gather(
            *(
                c.post(
                    f"/c/{t['task_id']}/clip",
                    params={"k": parse_qs(urlsplit(t["capture_url"]).query)["k"][0]},
                    content=clip.read_bytes() + bytes([i]),
                )  # different bytes: not caught as a reused clip
                for i, t in enumerate(tasks)
            )
        )
        await temoin.drain()
        assert sorted(r.status_code for r in sent) == [200, 429, 429, 429]
        assert await temoin.store.house_clips_today() == 1


async def test_creates_at_once_keep_the_open_task_cap_and_distinct_codes(tmp_path: Path) -> None:
    async with started(tmp_path, open_per_caller=3) as (c, checker, temoin):
        made = await asyncio.gather(
            *(temoin.create_task(CreateTaskArgs(description="Press the button"), caller="1.2.3.4") for _ in range(12)),
            return_exceptions=True,
        )
        ok = [m for m in made if not isinstance(m, BaseException)]
        assert len(ok) == 3 and all(isinstance(m, TooManyOpen) for m in made if isinstance(m, BaseException))
        many = await asyncio.gather(*(temoin.create_task(CreateTaskArgs(description="Press the button")) for _ in range(60)))
        assert len({m.code for m in [*ok, *many]}) == 63


def test_the_reads_must_reach_both_ends_of_the_clip() -> None:
    from temoin.contracts import Read

    def with_reads(*spans: tuple[float, float]) -> str | None:
        reads = [Read(start_s=s, end_s=e, fps=2.0, frames=True, audio=True) for s, e in spans]
        return decide(obs(), code=CODE, reads=reads, duration_s=8.0, has_audio=True).reason_code

    assert with_reads((1.0, 7.0), (3.6, 5.6)) == "coverage_gap"  # skipped the first and last second
    assert with_reads((0.0, 7.0), (3.6, 5.6)) == "coverage_gap"
    assert with_reads((0.0, 8.0), (3.6, 5.6)) is None


async def test_a2a_with_a_skill_that_is_not_a_string_is_refused_not_crashed(tmp_path: Path) -> None:
    async with started(tmp_path) as (c, checker, temoin):
        msg = {"messageId": "m1", "role": "ROLE_USER", "parts": [{"data": {"skill": []}}]}
        r = await c.post(
            "/a2a",
            json={"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {"message": msg}},
            headers={"A2A-Version": "1.0"},
        )
        assert r.status_code == 200 and r.json()["error"]["code"] == -32602
        deep = "[" * 100_000 + "]" * 100_000
        r = await c.post("/a2a", content=deep[:60_000], headers={"A2A-Version": "1.0", "content-type": "application/json"})
        assert r.json()["error"]["code"] in (-32700, -32600)
