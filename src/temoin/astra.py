"""The one port to OpenAI: GPT-6.3 Astra reads the clip through the Responses API `video_read` tool, client mode.

Decision hidden here: Témoin serves every read itself (execution "client"), so it knows exactly which seconds Astra
looked at and listened to, at what frame rate. That log is what the coverage guard in verdict.py stands on.
Vendor types and words stay in this file; the rest of Témoin sees Observation, Read and a usage dict.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any, Final

from openai import AsyncOpenAI
from pydantic import ValidationError

from temoin import media
from temoin.contracts import Mode, Read
from temoin.log import emit
from temoin.prompt import INSTRUCTIONS, PROMPT_VERSION, TEXT_FORMAT, user_text
from temoin.service import CheckResult
from temoin.verdict import Observation

VIDEO_ID: Final = "clip"
TOOLS: Final[list[dict[str, Any]]] = [{"type": "video_read", "execution": "client"}]
MAX_FPS: Final = 12.0  # a read asking for more is served at this rate
MAX_FRAMES_PER_READ: Final = 96
DEFAULT_LONG_SIDE: Final = 768  # frames are this size when a read names none: enough to see a hand, cheap in tokens
MAX_STEPS: Final = 8  # model turns per clip, the loop's hard stop


def _data_url(mime: str, data: bytes) -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def _get(obj: Any, name: str) -> Any:
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


class Astra:
    mode: Mode = "live"

    def __init__(self, api_key: str, model: str, *, reasoning: str, max_reads: int, max_input_tokens: int) -> None:
        self.client = AsyncOpenAI(api_key=api_key, timeout=150, max_retries=1)
        self.model = model
        self.reasoning = reasoning
        self.max_reads = max_reads
        self.max_input_tokens = max_input_tokens

    async def _create(self, **kw: Any) -> Any:
        params: dict[str, Any] = {
            "model": self.model,
            "instructions": INSTRUCTIONS,
            "tools": TOOLS,
            "text": TEXT_FORMAT,
            "reasoning": {"effort": self.reasoning},
            "max_output_tokens": 6000,
            "store": True,
            **kw,
        }
        create: Any = self.client.beta.responses.create  # plain dicts on the wire; vendor types stay out of our code
        return await create(**params)

    async def check(self, clip: Path, meta: media.Meta, description: str) -> CheckResult:
        reads: list[Read] = []
        usage: dict[str, Any] = {
            "model": self.model,
            "prompt_version": PROMPT_VERSION,
            "input_tokens": 0,
            "output_tokens": 0,
            "steps": 0,
        }
        resp = await self._create(
            input=[
                {
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": user_text(description)},
                        {"type": "input_video_reference", "execution": "client", "video_id": VIDEO_ID},
                    ],
                }
            ]
        )
        while True:  # stops: a report, MAX_STEPS model turns, the token budget, the read limit (in _serve)
            usage["steps"] += 1
            u = _get(resp, "usage")
            usage["input_tokens"] += int(_get(u, "input_tokens") or 0)
            usage["output_tokens"] += int(_get(u, "output_tokens") or 0)
            calls = [it for it in (_get(resp, "output") or []) if _get(it, "type") in ("video_read_call", "video_metadata_call")]
            if not calls:
                break
            if usage["steps"] >= MAX_STEPS:
                return CheckResult(None, reads, usage, error="step limit reached before a report")
            if usage["input_tokens"] > self.max_input_tokens:
                return CheckResult(None, reads, usage, error="token budget reached before a report")
            outputs = [await self._serve(c, clip, meta, reads) for c in calls]
            # The last turn may not read again: it must report from the reads it has (sealed C1 and C8 ran out of
            # turns with no report at all, 2026-12-17).
            last = {"tool_choice": "none"} if usage["steps"] >= MAX_STEPS - 1 else {}
            resp = await self._create(previous_response_id=_get(resp, "id"), input=outputs, **last)

        if _get(resp, "status") not in (None, "completed"):
            return CheckResult(None, reads, usage, error=f"response {_get(resp, 'status')}")  # e.g. hit the token limit
        text = _get(resp, "output_text") or _text_of(resp)
        try:
            data = json.loads(text or "{}")
            data["observed"] = str(data.get("observed") or "")[:240]
            obs = Observation.model_validate(data)
        except (json.JSONDecodeError, ValidationError, AttributeError) as e:
            return CheckResult(None, reads, usage, error=f"report unreadable: {type(e).__name__}")
        emit("astra.report", {"reads": len(reads), **usage})
        return CheckResult(obs, reads, usage)

    async def _serve(self, call: Any, clip: Path, meta: media.Meta, reads: list[Read]) -> dict[str, Any]:
        call_id = _get(call, "call_id")
        if _get(call, "type") == "video_metadata_call":
            return {
                "type": "video_metadata_call_output",
                "call_id": call_id,
                "execution": "client",
                "output": {
                    "duration_seconds": meta.duration_s,
                    "width": meta.width,
                    "height": meta.height,
                    "source_fps": meta.source_fps or 30.0,  # required in client mode; 30 when the file states none
                    "has_audio": meta.has_audio,
                },
            }
        base = {"type": "video_read_call_output", "call_id": call_id, "execution": "client", "status": "completed"}
        if len(reads) >= self.max_reads:
            return {**base, "output": "Read limit reached. Report from the reads already made."}
        start = max(0.0, float(_get(call, "start_seconds") or 0.0))
        end = min(meta.duration_s, float(_get(call, "end_seconds") or meta.duration_s))
        if end <= start:
            return {**base, "output": f"Empty interval. The clip runs from 0 to {meta.duration_s:.3f} seconds."}
        modalities = list(_get(call, "modalities") or ["frames", "audio"])
        try:
            out, fps_used = await self._media(call, clip, meta, start, end, modalities)
        except media.MediaError:
            out, fps_used = {}, None
        if "frames" in modalities and "frames" not in out:  # the API needs a frame whenever frames were asked for
            reads.append(Read(start_s=round(start, 3), end_s=round(end, 3), fps=None, frames=False, audio=False))
            return {
                **base,
                "output": f"No frame could be decoded between {start:.3f} and {end:.3f} seconds of a {meta.duration_s:.3f} s clip.",
            }
        reads.append(
            Read(start_s=round(start, 3), end_s=round(end, 3), fps=fps_used, frames="frames" in out, audio="audio" in out)
        )
        if not out:
            return {**base, "output": "Nothing could be read in this interval."}
        return {**base, "output": out}

    async def _media(
        self, call: Any, clip: Path, meta: media.Meta, start: float, end: float, modalities: list[str]
    ) -> tuple[dict[str, Any], float | None]:
        out: dict[str, Any] = {}
        fps_used: float | None = None
        if "frames" in modalities:
            opts = _get(call, "frames")
            fps_used = min(MAX_FPS, float(_get(opts, "fps") or 1.0), MAX_FRAMES_PER_READ / (end - start))
            box = _crop(_get(opts, "crop"), meta)
            src_w, src_h = (box[2], box[3]) if box else (meta.width, meta.height)
            size = _get(opts, "size")
            if size:  # never larger than the source (or its crop): a bigger frame shows nothing new and costs more
                mw, mh = min(int(_get(size, "width") or src_w), src_w), min(int(_get(size, "height") or src_h), src_h)
            elif src_w >= src_h:
                mw, mh = min(DEFAULT_LONG_SIDE, src_w), 0
            else:
                mw, mh = 0, min(DEFAULT_LONG_SIDE, src_h)
            got = await media.frames(clip, start, end, fps_used, max_width=mw or None, max_height=mh or None, crop=box)
            if got:
                out["frames"] = [{"timestamp_seconds": t, "image_url": _data_url("image/jpeg", jpg)} for t, jpg in got]
        if "audio" in modalities and meta.has_audio and end - start >= 0.0125:
            wav = await media.audio(clip, start, end)
            if wav is not None:
                out["audio"] = {"start_seconds": start, "audio_url": _data_url("audio/wav", wav)}
        return out, fps_used if "frames" in out else None


def _crop(crop: Any, meta: media.Meta) -> tuple[int, int, int, int] | None:
    """A requested crop clamped inside the frame, or None when it is absent or empty."""
    if not crop:
        return None
    x = max(0, min(int(_get(crop, "x") or 0), meta.width - 1))
    y = max(0, min(int(_get(crop, "y") or 0), meta.height - 1))
    w = max(0, min(int(_get(crop, "width") or 0), meta.width - x))
    h = max(0, min(int(_get(crop, "height") or 0), meta.height - y))
    return (x, y, w, h) if w >= 16 and h >= 16 else None


def _text_of(resp: Any) -> str:
    for item in _get(resp, "output") or []:
        if _get(item, "type") == "message":
            for part in _get(item, "content") or []:
                if _get(part, "type") == "output_text":
                    return str(_get(part, "text") or "")
    return ""
