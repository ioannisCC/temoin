"""The pages people open: the capture page on the worker's phone, the evidence page, the clip, health.

Decision hidden here: the HTTP edge. Uploads are streamed to disk with a byte cap before anything reads them; every
page is server-rendered and complete without script; scripts are same-origin files under a strict CSP.
"""

from __future__ import annotations

import html
import secrets
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final

from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import BaseRoute, Mount, Route
from starlette.staticfiles import StaticFiles

from temoin import media
from temoin.brand import wordmark
from temoin.config import VERSION
from temoin.contracts import VerdictView
from temoin.log import emit
from temoin.service import UPLOAD_TEXT, Temoin, UploadRefusal

WEB: Final = Path(__file__).resolve().parents[2] / "web"
ASSET_V: Final = "19"  # bump on every visible change: new bytes, new URL

CSP: Final = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: https://api.producthunt.com; font-src 'self'; "
    "media-src 'self' blob:; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


def e(s: object) -> str:
    return html.escape(str(s), quote=True)


REFUSAL_STATUS: Final[dict[str, int]] = {
    "not_found": 404,
    "expired": 410,
    "has_clip": 409,
    "too_large": 413,
    "busy": 429,
    "crowded": 503,
}


def shell(
    title: str,
    body: str,
    *,
    script: str | None = None,
    page: str = "",
    status: int = 200,
    css: tuple[str, ...] = ("temoin.css",),
    description: str = "Témoin checks real-world work happened before your agent pays.",
    head: str = "",
) -> HTMLResponse:
    js = f'<script src="/assets/{script}?v={ASSET_V}" defer></script>' if script else ""
    sheets = "".join(f'<link rel="stylesheet" href="/assets/{c}?v={ASSET_V}">' for c in css)
    doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{e(title)}</title>
<meta name="description" content="{e(description)}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(description)}">

<meta name="theme-color" content="#DDD4C5">
<link rel="icon" href="/assets/brand/favicon.svg?v={ASSET_V}" type="image/svg+xml">
<link rel="apple-touch-icon" href="/assets/brand/apple-touch-icon.png?v={ASSET_V}">
<link rel="preload" href="/assets/fonts/Fraunces.woff2" as="font" type="font/woff2" crossorigin>
{head}{sheets}{js}
</head><body class="{e(page)}">{body}</body></html>"""
    return HTMLResponse(
        doc,
        status_code=status,
        headers={"content-security-policy": CSP, "x-content-type-options": "nosniff", "referrer-policy": "no-referrer"},
    )


def _secs(t: float | None) -> str:
    return f"{t:.1f} s" if t is not None else ""


def verdict_block(v: VerdictView) -> str:
    """The verdict as server-rendered HTML; evidence.js re-renders the same shape from /t/{id}.json while checking."""
    if v.status != "done":
        word = {"awaiting_clip": "Waiting for the clip", "checking": "Watching and listening", "expired": "Window closed"}[
            v.status
        ]
        return f'<section class="verdict pending" data-status="{e(v.status)}"><p class="word">{e(word)}</p><p class="reason">{e(v.next_step)}</p></section>'
    tone = "confirmed" if v.verdict == "confirmed" else "unverified"
    at = f'<button class="at" data-seek="{v.evidence_s}">at {_secs(v.evidence_s)}</button>' if v.evidence_s is not None else ""
    rows = "".join(
        f'<li class="check {"pass" if c.passed else "fail" if c.passed is False else "skip"}">'
        f'<span class="mark" aria-hidden="true"></span><span class="label">{e(c.label)}</span>'
        + (f'<button class="t" data-seek="{c.at_s}">{_secs(c.at_s)}</button>' if c.at_s is not None else "<span class=t></span>")
        + f'<span class="sr">{"passed" if c.passed else "failed" if c.passed is False else "not reached"}</span></li>'
        for c in v.checks
    )
    observed = f'<p class="observed"><span>Astra saw</span> {e(v.observed)}</p>' if v.observed else ""
    return (
        f'<section class="verdict {tone}" data-status="done"><p class="word">{e((v.verdict or "").upper())}</p>{at}'
        f'<p class="reason">{e(v.reason or "")}</p>{observed}<ul class="checks">{rows}</ul>'
        f'<p class="next">{e(v.next_step)}</p></section>'
    )


def _path(values: list[float], *, top: float, height: float, up: bool) -> str:
    """An area path over 0..1000 x, for a 0..1 series: up from a baseline (motion) or down from it (sound)."""
    if not values:
        return ""
    n = len(values)
    base = top + (height if up else 0.0)
    pts = [(i * 1000 / max(1, n - 1), base - v * height if up else base + v * height) for i, v in enumerate(values)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    return f"M0,{base:.1f} L{line} L1000,{base:.1f} Z"


def timeline_block(v: VerdictView, traces: dict[str, Any] | None) -> str:
    """The clip's timeline: measured motion above, measured sound below, the code and the evidence second marked, and
    every read Astra made as a lane. Everything is positioned in SVG, so no inline style is needed (strict CSP)."""
    d = v.duration_s
    if not d:
        return ""

    def pct(t: float) -> str:
        return f"{max(0.0, min(1.0, t / d)) * 100:.3f}%"

    motion = [float(x) for x in (traces or {}).get("motion", [])]
    sound = [float(x) for x in (traces or {}).get("sound", [])]
    traces_svg = (
        f'<svg class="traces" x="0" y="0" width="100%" height="120" viewBox="0 0 1000 120" preserveAspectRatio="none">'
        f'<path class="motion" d="{_path(motion, top=4, height=54, up=True)}"/>'
        f'<path class="sound" d="{_path(sound, top=62, height=54, up=False)}"/></svg>'
        if motion
        else ""
    )
    marks = ""
    code_at = next((c.at_s for c in v.checks if c.name == "code" and c.at_s is not None), None)
    if code_at is not None:
        marks += (
            f'<line class="m-code" x1="{pct(code_at)}" x2="{pct(code_at)}" y1="0" y2="120"/>'
            f'<text class="t-code" x="{pct(code_at)}" y="136" text-anchor="middle">code</text>'
        )
    if v.evidence_s is not None:
        marks += (
            f'<line class="m-evidence" x1="{pct(v.evidence_s)}" x2="{pct(v.evidence_s)}" y1="0" y2="120"/>'
            f'<text class="t-evidence" x="{pct(v.evidence_s)}" y="136" text-anchor="middle">{v.evidence_s:.1f} s</text>'
        )
    lanes = "".join(
        f'<rect class="read{" frames" if r.frames else ""}{" audio" if r.audio else ""}" x="{pct(r.start_s)}" '
        f'y="{150 + (i % 4) * 9}" width="{max(0.0, (min(r.end_s, d) - r.start_s) / d) * 100:.3f}%" height="5" rx="2.5">'
        f"<title>{r.start_s:.1f}–{r.end_s:.1f} s{f', {r.fps:g} fps' if r.fps else ''}{', sound' if r.audio else ''}</title></rect>"
        for i, r in enumerate(v.reads)
    )
    rows = "".join(
        f"<li><span>{r.start_s:.1f}–{r.end_s:.1f} s</span><span>{f'{r.fps:g} fps' if r.fps else 'no frames'}</span>"
        f"<span>{'sound' if r.audio else 'no sound'}</span></li>"
        for r in v.reads
    )
    legend = (
        '<p class="legend"><span class="k motion">Motion</span><span class="k sound">Sound</span>'
        '<span class="k read">What Astra read</span><span class="src">Motion and sound measured from the clip by Témoin; '
        "reads logged as Astra made them.</span></p>"
    )
    height = 150 + max(1, min(4, len(v.reads))) * 9 + 6
    return (
        f'<section class="timeline" data-duration="{d}"><svg class="tl" width="100%" height="{height}" role="img" '
        f'aria-label="Motion and sound over {d:.1f} seconds, with the evidence second marked">'
        f'{traces_svg}<line class="axis" x1="0" x2="100%" y1="62" y2="62"/>{marks}{lanes}'
        f'<line class="playhead" x1="0" x2="0" y1="0" y2="120"/></svg>'
        f'<div class="ticks"><span>0 s</span><span>{d:.1f} s</span></div>{legend}<ol class="readlist">{rows}</ol></section>'
    )


def routes(app: Temoin) -> list[BaseRoute]:
    cfg = app.cfg

    async def healthz(request: Request) -> Response:
        counts = await app.store.counts()
        return JSONResponse(
            {
                "ok": True,
                "version": VERSION,
                "commit": cfg.commit,
                "mode": app.mode,
                "checker": "ready" if app.checker else "unavailable (no API key)",
                "model": cfg.model,
                "public_url": cfg.public_url,
                "tasks": counts,
            }
        )

    async def capture_page(request: Request) -> Response:
        task_id = request.path_params["task_id"]
        token = request.query_params.get("k", "")
        row = await app.token_ok(task_id, token)
        if row is None:
            return shell("Témoin", '<main class="capture"><p class="word">This link is not valid.</p></main>', page="capture")
        v = app.view_of(row)
        body = f"""<main class="capture" data-task="{e(task_id)}" data-k="{e(token)}" data-status="{e(v.status)}">
<header class="brand"><a href="/" class="home-link">{wordmark("p", small=True)}</a><span class="mode">{e(v.mode)}</span></header>
<p class="kicker">Your task</p>
<h1 class="task">{e(row.description)}</h1>
<div class="say"><p class="kicker">Say this on camera first</p><p class="code">{e(row.code)}</p></div>
<ol class="steps"><li>Start filming.</li><li>Say <b>{e(row.code)}</b> out loud.</li><li>Do the task in the same take, so it can be seen and heard.</li><li>Stop and send.</li></ol>
<form class="send" method="post" enctype="multipart/form-data" action="/c/{e(task_id)}/clip?k={e(token)}">
<label class="record"><input type="file" name="clip" accept="video/*" capture="environment" required><span>Film the task</span></label>
<button type="submit" class="nojs">Send</button>
</form>
<div class="progress" hidden><div class="bar"></div><p class="state">Sending</p></div>
<div class="result">{verdict_block(v) if v.status != "awaiting_clip" else ""}</div>
<p class="fine">Window closes {e(row.expires_at.replace("T", " ").replace("Z", " UTC"))}. The clip is only used to check this task.</p>
</main>"""
        return shell("Film your task | Témoin", body, script="capture.js", page="capture")

    async def upload(request: Request) -> Response:
        task_id = request.path_params["task_id"]
        token = request.query_params.get("k", "")
        limit = cfg.max_clip_mb * 1024 * 1024
        ctype = request.headers.get("content-type", "")
        form_post = ctype.startswith("multipart/form-data")

        def refuse(code: UploadRefusal) -> Response:
            status = REFUSAL_STATUS.get(code, 422)
            if form_post:
                body = f'<main class="capture"><p class="word">{e(UPLOAD_TEXT[code])}</p></main>'
                return shell("Témoin", body, page="capture", status=status)
            return JSONResponse({"ok": False, "refusal": code, "text": UPLOAD_TEXT[code]}, status_code=status)

        # The link, the task's state and today's cap, then the task is claimed: all before any byte is read
        early = await app.begin_upload(task_id, token)
        if early:
            return refuse(early)
        try:
            return await receive(request, task_id, token, limit, refuse)
        finally:
            app.end_upload(task_id)

    async def receive(
        request: Request, task_id: str, token: str, limit: int, refuse: Callable[[UploadRefusal], Response]
    ) -> Response:
        ctype = request.headers.get("content-type", "")
        form_post = ctype.startswith("multipart/form-data")
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > limit + 64 * 1024:
            return refuse("too_large")
        if form_post and not declared.isdigit():  # a form post must state its size: the parser spools it all first
            return refuse("too_large")
        incoming = cfg.data_dir / "incoming"
        incoming.mkdir(parents=True, exist_ok=True)
        tmp = incoming / f"{task_id}-{secrets.token_hex(6)}"
        size = 0
        try:
            if form_post:  # the no-script form post
                form = await request.form(max_files=1, max_fields=2, max_part_size=1024)
                part = form.get("clip")
                if part is None or isinstance(part, str):
                    return refuse("unreadable")
                with tmp.open("wb") as f:
                    while chunk := await part.read(1 << 20):
                        size += len(chunk)
                        f.write(chunk)
            else:  # capture.js sends the file as the raw body
                with tmp.open("wb") as f:
                    async for chunk in request.stream():
                        size += len(chunk)
                        if size > limit:
                            return refuse("too_large")
                        f.write(chunk)
            emit("clip.upload", {"task_id": task_id, "bytes": size, "content_type": ctype[:40]})
            refused = await app.receive_clip(task_id, token, tmp, claimed=True)
        finally:
            tmp.unlink(missing_ok=True)
        if refused:
            return refuse(refused)
        if form_post:
            return Response(status_code=303, headers={"location": f"/t/{task_id}"})
        return JSONResponse({"ok": True, "page_url": f"{cfg.public_url}/t/{task_id}"})

    async def evidence_page(request: Request) -> Response:
        v = await app.view(request.path_params["task_id"])
        if v is None:
            return shell("Témoin", '<main class="evidence"><p class="word">No such task.</p></main>', page="evidence")
        player = (
            f'<video class="clip" src="/v/{e(v.task_id)}.mp4" controls playsinline preload="metadata"></video>'
            if v.status in ("checking", "done")
            else '<div class="clip empty">No clip yet</div>'
        )
        body = f"""<main class="evidence verdict-{e(v.verdict or v.status)}" data-task="{e(v.task_id)}" data-status="{e(v.status)}">
<header class="brand"><a href="/" class="home-link">{wordmark("p", small=True)}</a><span class="mode">{e(v.mode)}</span></header>
<p class="kicker">Task <span class="id">{e(v.task_id)}</span></p>
<h1 class="task">{e(v.description)}</h1>
<div class="stage"><figure class="player">{player}<div class="scrub" aria-hidden="true"></div></figure>
<div class="result">{verdict_block(v)}</div></div>
{timeline_block(v, app.traces(v.task_id))}
</main>"""
        return shell(f"{(v.verdict or v.status).title()} | Témoin", body, script="evidence.js", page="evidence")

    async def verdict_json(request: Request) -> Response:
        v = await app.view(request.path_params["task_id"])
        if v is None:
            return JSONResponse({"ok": False, "refusal": "not_found"}, status_code=404)
        return JSONResponse(
            {"ok": True, **v.model_dump(), "html": verdict_block(v), "timeline_html": timeline_block(v, app.traces(v.task_id))},
            headers={"cache-control": "no-store"},
        )

    async def clip(request: Request) -> Response:
        row = await app.store.get(request.path_params["task_id"])
        if row is None or not row.clip_path or not Path(row.clip_path).exists():
            return Response("Not found", status_code=404)
        return FileResponse(row.clip_path, media_type="video/mp4", headers={"cache-control": "private, max-age=3600"})

    async def frame(request: Request) -> Response:
        """The clip's frame at the evidence second (or its middle), for the in-chat card. Cached beside the clip."""
        row = await app.store.get(request.path_params["task_id"])
        if row is None or row.status != "done" or not row.clip_path:
            return Response("Not found", status_code=404)
        cached = Path(row.clip_path).with_suffix(".frame.jpg")
        if not cached.exists():
            t = row.evidence_s if row.evidence_s is not None else (row.duration_s or 0) / 2
            try:
                cached.write_bytes(await media.frame_at(Path(row.clip_path), t))
            except media.MediaError:
                return Response("Not found", status_code=404)
        return FileResponse(cached, media_type="image/jpeg", headers={"cache-control": "public, max-age=86400"})

    return [
        Route("/healthz", healthz, methods=["GET", "HEAD"]),
        Route("/f/{task_id}.jpg", frame, methods=["GET"]),
        Route("/c/{task_id}", capture_page, methods=["GET"]),
        Route("/c/{task_id}/clip", upload, methods=["POST"]),
        Route("/t/{task_id}.json", verdict_json, methods=["GET"]),
        Route("/t/{task_id}", evidence_page, methods=["GET"]),
        Route("/v/{task_id}.mp4", clip, methods=["GET", "HEAD"]),
        Mount("/assets", app=StaticFiles(directory=WEB / "assets"), name="assets"),
    ]
