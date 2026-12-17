"""Clip handling with ffmpeg: probe, normalise to one playable MP4, and cut the frames and sound a read asks for.

Decision hidden here: the clip Astra reads and the clip a person plays are the same normalised file, so every
second in a verdict points at the same moment in the player.
"""

from __future__ import annotations

import asyncio
import io
import json
import math
import re
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"
LONG_SIDE = 1280  # the normalised clip's longest side, in pixels


class MediaError(RuntimeError):
    pass


@dataclass(frozen=True)
class Meta:
    duration_s: float
    width: int
    height: int
    source_fps: float
    has_audio: bool


async def _run(args: list[str], timeout_s: float = 120) -> tuple[bytes, bytes]:
    proc = await asyncio.create_subprocess_exec(
        *args, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except TimeoutError as e:
        proc.kill()
        await proc.wait()
        raise MediaError(f"{args[0]} timed out") from e
    if proc.returncode != 0:
        raise MediaError(f"{args[0]} failed: {err.decode(errors='replace')[-300:]}")
    return out, err


def _fps(rate: str) -> float:
    num, _, den = rate.partition("/")
    try:
        return float(num) / float(den or 1) if float(den or 1) else 0.0
    except ValueError:
        return 0.0


async def probe(path: Path) -> Meta:
    out, _ = await _run(
        [
            FFPROBE,
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,width,height,avg_frame_rate",
            "-of",
            "json",
            str(path),
        ],
        timeout_s=30,
    )
    info = json.loads(out or b"{}")
    streams = info.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise MediaError("no video stream")
    try:
        duration = float((info.get("format") or {}).get("duration") or 0)
    except ValueError as e:
        raise MediaError("no duration") from e
    if duration <= 0:
        raise MediaError("no duration")
    return Meta(
        duration_s=round(duration, 3),
        width=int(video.get("width") or 0),
        height=int(video.get("height") or 0),
        source_fps=round(_fps(str(video.get("avg_frame_rate") or "0/1")), 3),
        has_audio=any(s.get("codec_type") == "audio" for s in streams),
    )


async def normalise(src: Path, dst: Path, max_s: float = 60.0) -> Meta:
    """Re-encode to H.264/AAC MP4 (rotation applied, longest side at most 1280 px, at most max_s long) that every
    browser plays and seeks."""
    scale = f"scale='if(gte(iw,ih),min({LONG_SIDE},iw),-2)':'if(gte(iw,ih),-2,min({LONG_SIDE},ih))'"
    await _run(
        [
            FFMPEG, "-hide_banner", "-y", "-i", str(src), "-t", f"{max_s:.3f}",
            "-map", "0:v:0", "-map", "0:a:0?",
            "-vf", scale, "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-ac", "1",
            "-movflags", "+faststart", str(dst),
        ],
        timeout_s=180,
    )  # fmt: skip
    return await probe(dst)


_PTS = re.compile(rb"pts_time:\s*([0-9.]+)")


async def frames(
    path: Path,
    start_s: float,
    end_s: float,
    fps: float,
    *,
    max_width: int | None = None,
    max_height: int | None = None,
    crop: tuple[int, int, int, int] | None = None,
) -> list[tuple[float, bytes]]:
    """JPEG frames in [start_s, end_s) at fps, each with its time in the clip; strictly increasing times."""
    if end_s <= start_s or fps <= 0:
        return []
    limit = max(1, math.ceil((end_s - start_s) * fps))
    filters: list[str] = []
    if crop:
        x, y, w, h = crop
        filters.append(f"crop={w}:{h}:{x}:{y}")
    filters.append(f"fps={fps}")
    if max_width or max_height:
        w = max_width or -2
        h = max_height or -2
        filters.append(
            f"scale='min({w},iw)':-2" if max_width and not max_height else f"scale={w}:{h}:force_original_aspect_ratio=decrease"
        )
    filters.append("showinfo")
    with tempfile.TemporaryDirectory() as tmp:
        _, err = await _run(
            [
                FFMPEG, "-hide_banner", "-ss", f"{start_s:.3f}", "-to", f"{end_s:.3f}", "-i", str(path),
                "-vf", ",".join(filters), "-frames:v", str(limit), "-q:v", "4", f"{tmp}/f%05d.jpg",
            ],
            timeout_s=120,
        )  # fmt: skip
        times = [float(m) for m in _PTS.findall(err)]
        files = sorted(Path(tmp).glob("f*.jpg"))
        out: list[tuple[float, bytes]] = []
        last = -1.0
        for i, f in enumerate(files):
            t = max(start_s, round(start_s + (times[i] if i < len(times) else i / fps), 3))
            if t <= last or t >= end_s:
                continue
            out.append((t, f.read_bytes()))
            last = t
        return out


AUDIO_RATE = 16_000
MIN_AUDIO_SAMPLES = 200  # 12.5 ms at 16 kHz, the shortest recording the API accepts


async def audio(path: Path, start_s: float, end_s: float) -> bytes | None:
    """The sound in [start_s, end_s) as a 16 kHz mono WAV built in memory (correct sizes in its header), or None when
    the interval holds less than 12.5 ms of sound (past the end of the track, say)."""
    pcm, _ = await _run(
        [
            FFMPEG, "-hide_banner", "-ss", f"{start_s:.3f}", "-to", f"{end_s:.3f}", "-i", str(path),
            "-vn", "-ac", "1", "-ar", str(AUDIO_RATE), "-f", "s16le", "pipe:1",
        ],
        timeout_s=60,
    )  # fmt: skip
    if len(pcm) // 2 < MIN_AUDIO_SAMPLES:
        return None
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(AUDIO_RATE)
        w.writeframes(pcm)
    return buf.getvalue()


_YAVG = re.compile(rb"pts_time:([0-9.]+)\s*\n[^\n]*lavfi\.signalstats\.YAVG=([0-9.]+)")
_RMS = re.compile(rb"pts_time:([0-9.]+)\s*\n[^\n]*lavfi\.astats\.Overall\.RMS_level=(-?[0-9.]+|-inf)")
TRACE_STEP_S = 0.1


def _bucket(points: list[tuple[float, float]], duration_s: float) -> list[float]:
    n = max(1, math.ceil(duration_s / TRACE_STEP_S))
    out = [0.0] * n
    for t, v in points:
        i = min(n - 1, max(0, int(t / TRACE_STEP_S)))
        out[i] = max(out[i], v)
    return out


async def traces(path: Path, duration_s: float, has_audio: bool) -> dict[str, object]:
    """Measured, not modelled: how much the picture changes and how loud the clip is, every 0.1 s, each 0 to 1.

    Motion is the mean brightness difference between consecutive frames (scaled to the clip's own peak); sound is
    the RMS level mapped from -60 dB (0) to 0 dB (1). The evidence page draws both on the clip's timeline.
    """
    _, err = await _run(
        [FFMPEG, "-hide_banner", "-i", str(path), "-an", "-vf",
         "scale=96:-2,format=gray,tblend=all_mode=difference,signalstats,metadata=print:key=lavfi.signalstats.YAVG",
         "-f", "null", "-"],
        timeout_s=120,
    )  # fmt: skip
    motion = _bucket([(float(t), float(v)) for t, v in _YAVG.findall(err)], duration_s)
    peak = max(motion) or 1.0
    motion = [round(v / peak, 3) for v in motion]
    sound = [0.0] * len(motion)
    if has_audio:
        _, err = await _run(
            [FFMPEG, "-hide_banner", "-i", str(path), "-vn", "-af",
             "asetnsamples=n=1600,astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level",
             "-f", "null", "-"],
            timeout_s=120,
        )  # fmt: skip
        pts = [(float(t), max(0.0, min(1.0, (float(v) + 60) / 60)) if v != b"-inf" else 0.0) for t, v in _RMS.findall(err)]
        sound = [round(v, 3) for v in _bucket(pts, duration_s)][: len(motion)]
        sound += [0.0] * (len(motion) - len(sound))
    return {"step_s": TRACE_STEP_S, "motion": motion, "sound": sound}


async def frame_at(path: Path, t: float, width: int = 360) -> bytes:
    """One JPEG frame at second t, for the in-chat card."""
    out, _ = await _run(
        [FFMPEG, "-hide_banner", "-ss", f"{max(0.0, t):.3f}", "-i", str(path), "-frames:v", "1", "-vf", f"scale={width}:-2",
         "-q:v", "4", "-f", "image2", "-c:v", "mjpeg", "pipe:1"],
        timeout_s=30,
    )  # fmt: skip
    return out
