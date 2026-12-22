"""The MCP surface as an agent sees it: every advertised tool is covered here, small, strict and annotated, and an
unknown argument is refused before anything is written."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from temoin.mcp_server import instructions
from test_roundtrip import call, rpc, started

COVERED = {"create_task", "get_verdict", "get_track_record"}  # a new tool must be added here, with a call below
WORKER = "w-0123456789abcdef"


async def test_every_listed_tool_is_covered_small_strict_and_annotated(tmp_path: Path) -> None:
    async with started(tmp_path) as (c, _, _):
        tools: list[dict[str, Any]] = (await rpc(c, "tools/list"))["tools"]
        assert {t["name"] for t in tools} == COVERED
        for t in tools:
            assert len(t["description"]) <= 250, t["name"]
            schema = t["inputSchema"]
            assert schema["type"] == "object" and schema.get("additionalProperties") is False, t["name"]
            assert not {"anyOf", "oneOf", "allOf"} & set(schema), t["name"]
            hints = t["annotations"]
            assert hints["readOnlyHint"] is (t["name"] != "create_task") and hints["destructiveHint"] is False, t["name"]


async def test_each_tool_answers_and_unknown_arguments_write_nothing(tmp_path: Path) -> None:
    async with started(tmp_path) as (c, _, temoin):
        made = await call(c, "create_task", {"description": "Press the call button", "worker": WORKER})
        assert made["ok"] and made["code"]
        assert (await call(c, "get_verdict", {"task_id": made["task_id"]}))["status"] == "awaiting_clip"
        assert (await call(c, "get_track_record", {"worker": WORKER}))["tasks"] == 1
        before = len(await temoin.store.open_codes())
        for name, args in (
            ("create_task", {"description": "Press the call button", "pay_to": "x"}),
            ("get_verdict", {"task_id": made["task_id"], "verbose": True}),
            ("get_track_record", {"worker": WORKER, "all": True}),
        ):
            out = await call(c, name, args)
            assert out["ok"] is False and out["refusal"] == "input_invalid", (name, out)
        assert len(await temoin.store.open_codes()) == before == 1  # the refused create wrote no task


def test_the_instructions_follow_the_free_check_setting() -> None:
    assert "20 clips a day" in instructions(20)
    off = instructions(0)
    assert "a day" not in off and "X-OpenAI-Key" in off
