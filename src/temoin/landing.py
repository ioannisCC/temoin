"""The home page and the agent-facing text twin (llms.txt).

The page's facts come from where they live: refusal reasons and check names from contracts.py, the endpoint from the
config, and launch facts (phase, pricing, the sealed test, cost per check) from web/facts.json, so the page never
says a number the run did not produce. Layout: Le o brand kit; pacing from the H1DR4 partner page (Taste Engine
reference, scratch/landing/research/decisions.json).
"""

from __future__ import annotations

import json
import math
from typing import Any, Final

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute, Route

from temoin.brand import seal_o, wordmark
from temoin.contracts import REASON_TEXT
from temoin.service import Temoin
from temoin.web import WEB, e, shell

# The fakes a photo check lets through, each with the refusal Témoin returns (keys are contracts.ReasonCode).
FAKES: Final[list[tuple[str, str, str]]] = [
    ("Staged scene", "The parcel was in the bin before the clip began", "staged_scene"),
    ("Dubbed sound", "A thud plays and nothing moves", "sound_without_motion"),
    ("Old clip, new task", "It carries last week's code", "wrong_code"),
    ("Same file twice", "One clip, sent to be paid twice", "reused_clip"),
    ("Filmed screen", "A phone films a laptop playing an old take", "screen_replay"),
    ("Two takes stitched", "The code from one take, the action from another", "not_one_take"),
]


# -- fake signatures: each fake on the same motion-over-sound timeline as the evidence panel, drawn here ----------
SIG_W: Final = 320
SIG_H: Final = 96
SIG_D: Final = 8.0


def _bump(t: float, c: float, w: float) -> float:
    return math.exp(-((t - c) ** 2) / (2 * w * w))


def _motion(t: float, kind: str) -> float:
    rest = 0.05 + 0.03 * abs(math.sin(t * 9.1) * math.sin(t * 2.3))
    if kind in ("staged_scene", "sound_without_motion"):
        return rest
    carry = 0.18 + 0.12 * math.sin((t - 1.6) * 2.2) if 1.6 < t < 4.3 else 0.0
    if kind == "not_one_take" and t >= 2.6:
        carry = 0.34 if 2.6 <= t < 4.3 else carry  # the second take starts mid-reach
    return min(1.0, rest + carry + 0.85 * _bump(t, 4.45, 0.22))


def _sound(t: float, kind: str) -> float:
    room = 0.04 + 0.05 * abs(math.sin(t * 23.7) * math.cos(t * 5.1))
    code = 0.38 + 0.12 * abs(math.sin(t * 31)) if 0.9 < t < 1.55 else 0.0
    thud = 0.0 if kind == "staged_scene" else 0.95 * _bump(t, 4.62, 0.06)
    return min(1.0, room + code + thud)


# (where the mark goes in seconds, its label): the moment each fake gives itself away
SIG_MARK: Final[dict[str, tuple[float, str]]] = {
    "staged_scene": (0.0, "in the bin at 0.0 s"),
    "sound_without_motion": (4.62, "a thud, nothing moves"),
    "wrong_code": (1.2, "“maple eight”, not this task's"),
    "reused_clip": (6.2, "same bytes as an earlier task"),
    "screen_replay": (6.2, "a screen in view"),
    "not_one_take": (2.6, "a cut at 2.6 s"),
}


def _sx(t: float) -> float:
    return t / SIG_D * SIG_W


def signature(kind: str) -> str:
    mid = SIG_H / 2
    pts = " ".join(f"{_sx(i / 80 * SIG_D):.1f},{mid - 2 - _motion(i / 80 * SIG_D, kind) * (mid - 8):.1f}" for i in range(81))
    motion = f'<polygon class="sig-motion" points="0,{mid - 2} {pts} {SIG_W},{mid - 2}"/>'
    bars = "".join(
        f'<rect class="sig-sound" x="{_sx((i + 0.5) * SIG_D / 64) - 1.4:.1f}" y="{mid + 2}" width="2.8" '
        f'height="{max(1.5, _sound((i + 0.5) * SIG_D / 64, kind) * (mid - 8)):.1f}"/>'
        for i in range(64)
    )
    extra = ""
    if kind == "reused_clip":
        ghost = " ".join(
            f"{_sx(i / 80 * SIG_D) + 5:.1f},{mid - 8 - _motion(i / 80 * SIG_D, kind) * (mid - 8):.1f}" for i in range(81)
        )
        extra = f'<polyline class="sig-ghost" points="{ghost}"/>'
    if kind == "screen_replay":
        extra = f'<rect class="sig-screen" x="{_sx(0.6):.1f}" y="6" width="{_sx(6.8):.1f}" height="{SIG_H - 12}" rx="4"/>'
    if kind == "not_one_take":
        extra = f'<rect class="sig-cut" x="{_sx(2.6) - 3:.1f}" y="0" width="6" height="{SIG_H}"/>'
    at, _ = SIG_MARK[kind]
    mx = max(1.5, min(SIG_W - 1.5, _sx(at)))
    mark = f'<line class="sig-mark" x1="{mx:.1f}" y1="4" x2="{mx:.1f}" y2="{SIG_H - 4}"/><circle class="sig-dot" cx="{mx:.1f}" cy="5" r="4"/>'
    return (
        f'<svg class="sig-svg" viewBox="0 0 {SIG_W} {SIG_H}" preserveAspectRatio="none" aria-hidden="true" focusable="false">'
        f"{motion}{bars}{extra}{mark}</svg>"
    )


QUESTIONS: Final[list[tuple[str, str]]] = [
    ("What does the worker need?", "A phone with a browser. No app, no account."),
    ("Does Astra know the code?", "No. It writes down what it hears, and Témoin compares."),
    ("What if Astra isn't sure?", "The answer is unverified. Your agent asks for a new take."),
    (
        "How should my agent word the task?",
        "Name the exact object and place. The action is checked against those words, so a vague task lets the wrong button pass.",
    ),
    ("Why a spoken code?", "It ties the clip to one task. A replayed clip carries the wrong one."),
    ("Which tasks work?", "Tested: a parcel into a bin, a button press, a box lid. Others run the same checks, untested."),
    (
        "What does Témoin keep?",
        "The clip, Astra's reads, the verdict, and a hash of the worker id if you pass one. There are no accounts.",
    ),
]

for _, _, code in FAKES:
    assert code in REASON_TEXT, code  # noqa: S101  a renamed reason must fail at import, not show a stale page


def facts() -> dict[str, Any]:
    try:
        data: dict[str, Any] = json.loads((WEB / "facts.json").read_text())
    except (OSError, ValueError):
        data = {}
    return data


def _measured(f: dict[str, Any]) -> str:
    sealed, head = f.get("sealed"), f.get("headline")
    if head:
        out = f'<p class="figure">{e(head["figure"])}</p><p>{e(head["line"])}</p>'
        if head.get("note"):
            out += f'<p class="measured-note">{e(head["note"])}</p>'
    elif sealed:
        out = (
            f'<p class="figure">{e(sealed["correct"])} of {e(sealed["total"])} right</p>'
            f"<p>On the sealed test, run once. False confirms: {e(sealed['false_confirms'])}.</p>"
        )
        if sealed.get("note"):
            out += f'<p class="measured-note">{e(sealed["note"])}</p>'

    else:
        out = '<p class="figure">Before launch</p><p>The sealed test runs once, on clips it was never tuned on.</p>'
    cost, tokens = f.get("usd_per_check"), f.get("tokens_per_check")
    if cost is not None and tokens is not None:
        out += f'<p class="data">≈ ${e(f"{cost:.2f}")} of model time per clip, {e(f"{tokens:,}")} tokens</p>'
    return out


CODE_PANEL: Final = """<span class="dim">agent  </span>create_task("Drop the parcel in the green bin")
<span class="dim">témoin </span>code        "amber four"
       capture_url "…/c/t_8Hk2pQwz?k=…"

<span class="dim">worker films one take, Astra reads it twice</span>

<span class="dim">agent  </span>get_verdict("t_8Hk2pQwz")
<span class="dim">témoin </span>verdict     "confirmed"
       evidence_s  4.6
       reads       2"""


def page(app: Temoin) -> str:
    f = facts()
    url = f"{app.cfg.public_url}/mcp"
    ph = f.get("producthunt") or {}
    ph_badge = (
        f'      <a class="ph-badge" href="{e(ph["url"])}" target="_blank" rel="noopener noreferrer">'
        f'<img alt="Témoin on Product Hunt" width="250" height="54" src="{e(ph["badge"])}"></a>\n'
        if ph.get("url") and ph.get("badge")
        else ""
    )
    fakes = "".join(
        f'<li class="sig"><div class="sig-plot">{signature(code)}<span class="sig-label">{e(SIG_MARK[code][1])}</span></div>'
        f"<h3>{e(t)}</h3><p>{e(what)}</p>"
        f'<p class="sig-verdict"><span class="sig-word">Unverified</span><span class="data">{e(code)}</span></p></li>'
        for t, what, code in FAKES
    )
    questions = "".join(f'<li class="row qa"><h3>{e(q)}</h3><p>{e(a)}</p></li>' for q, a in QUESTIONS)
    tested = f.get("tested_clients") or []
    works = f"Tested with {e(', '.join(tested))}." if tested else "Works with any MCP client."
    stripes = "".join(f'<span class="stripe" data-i="{i}"></span>' for i in range(9))
    ticks = "".join(f'<span class="tick" data-s="{s}">{s} s</span>' for s in range(9))
    repo = e(f.get("repo", ""))

    return f"""<a class="skip" href="#main">Skip to the page</a>
<header class="nav-bar" data-nav><div class="nav wrap">
  <a href="/" class="home-link">{wordmark("nav", small=True)}</a>
  <nav aria-label="Sections"><a href="#how">How it works</a><a href="#evidence">Evidence</a><a href="#today">Today</a><a href="#vision">Vision</a></nav>
  <a class="btn btn-small" href="#connect">Connect your agent</a>
</div></header>
<main id="main">
<section class="hero wrap" aria-labelledby="h1">
  <div class="hero-grid">
    <h1 id="h1">A witness for the work your agent pays for</h1>
    <div class="hero-side">
      <p class="lede">Before your agent pays for work in the real world, Témoin checks the proof. One clip, one spoken code, a verdict to the second.</p>
{ph_badge}    </div>
  </div>
  <figure class="band" id="band" aria-label="A clip read as nine scan lines. GPT-6.3 Astra reads the whole clip, then the two seconds around the drop. At 4.6 seconds the parcel is seen landing and heard, so the lines are cut there: confirmed.">
    <div class="band-top"><span class="band-task">Drop the parcel in the green bin</span><span class="band-status meta" aria-hidden="true">Read twice by GPT-6.3 Astra, 7 of 7 checks passed</span><button class="replay" type="button" hidden>Replay</button></div>
    <div class="strip">
      {stripes}
      <span class="read-2" aria-hidden="true"></span>
      <span class="head" aria-hidden="true"></span>
      <span class="mark mark-code" aria-hidden="true"><span class="meta"><span class="when">1.1 s </span>“amber four”</span></span>
      <span class="cut" aria-hidden="true"></span>
      <span class="cut-line" aria-hidden="true"></span>
      <span class="cut-dot" aria-hidden="true"></span>
    </div>
    <div class="ticks" aria-hidden="true">{ticks}</div>
    <figcaption class="band-verdict"><span class="verdict-word">Confirmed</span><span class="meta">at 4.6 s, seen and heard</span></figcaption>
  </figure>
</section>

<section class="section wrap" id="why" aria-labelledby="why-h">
  <h2 class="statement" id="why-h" data-statement><span class="statement-top">Agents now pay people for real-world work.</span> <span class="statement-soft">The work happens out of sight, and the money moves on proof. A photo is easy to stage and easy to send twice.</span> <mark><span class="statement-lead"><span class="statement-seal">{seal_o("why")}</span>Témoin</span> is the witness in between.</mark></h2>
</section>

<section class="section wrap" id="fakes" aria-labelledby="fakes-h">
  <div class="head-row"><h2 id="fakes-h">Every fake gets its own reason</h2><p>Seven checks run on every clip. Each fake leaves a mark on the timeline, fails one check, and comes back with a reason your agent can quote.</p></div>
  <ul class="sigs">{fakes}</ul>
</section>

<section class="section wrap" id="how" aria-labelledby="how-h">
  <div class="head-row"><h2 id="how-h">Two calls for your agent, one link for the worker</h2></div>
  <div class="how">
    <ol class="steps">
      <li><h3>Your agent opens a task</h3><p>It gets a one-time code and a link for the worker.</p></li>
      <li><h3>The worker films one take</h3><p>Says the code, then does the task. Any phone browser.</p></li>
      <li><h3>Astra watches and listens</h3><p>The whole clip first, then the key two seconds up close. It is never told the code.</p></li>
      <li><h3>Your agent gets the verdict</h3><p>Confirmed: pay. Unverified: ask for a new take.</p></li>
    </ol>
    <pre class="code" aria-label="The two calls and their answers">{CODE_PANEL}</pre>
  </div>
</section>

<section class="section wrap" id="evidence" aria-labelledby="evidence-h">
  <div class="case">
    <div class="case-text">
      <h2 id="evidence-h">Every verdict points to its second</h2>
      <p>The evidence page plays the clip and draws what Témoin measured. Drag the timeline, or jump to the moment that decided it.</p>
    </div>
    <div class="case-panel" data-evidence>
      <div class="ev-top"><span>Example clip</span><span class="meta ev-clock">0.0 s</span></div>
      <div class="ev-plot" role="slider" tabindex="0" aria-label="Clip timeline, 0 to 8 seconds" aria-valuemin="0" aria-valuemax="8" aria-valuenow="0" aria-valuetext="0.0 seconds">
        <svg class="ev-svg" viewBox="0 0 800 240" preserveAspectRatio="none" aria-hidden="true"></svg>
        <span class="ev-mark ev-code" aria-hidden="true"></span>
        <span class="ev-mark ev-hit" aria-hidden="true"><span class="ev-dot"></span></span>
        <span class="ev-playhead" aria-hidden="true"></span>
      </div>
      <div class="ev-legend"><span>Motion</span><span>Sound</span></div>
      <p class="ev-now" aria-live="polite">The bin, and a hand holding the parcel above it.</p>
      <div class="ev-buttons"><button type="button" class="chip" data-t="1.1">The code, 1.1 s</button><button type="button" class="chip" data-t="4.6">The evidence, 4.6 s</button><button type="button" class="chip" data-play>Play</button></div>
    </div>
  </div>
</section>

<section class="section wrap" id="today" aria-labelledby="today-h">
  <div class="head-row"><h2 id="today-h">Where it stands</h2><p>{e(f.get("phase", "Launch build"))}, {e(f.get("phase_date", ""))}. Open source.</p></div>
  <div class="panels">
    <div class="panel"><h3>Live</h3><ul class="plain"><li>MCP server, three tools</li><li>Your agent's record with each worker</li><li>Capture page</li><li>Evidence page</li><li>Verdict card in chat</li></ul></div>
    <div class="panel panel-wide"><h3>Measured</h3>{_measured(f)}</div>
    <div class="panel"><h3>Coming soon</h3><ul class="plain"><li>Live capture: the code appears only once you're filming</li><li>Payment released on confirmed</li><li>A record the worker carries to every agent</li><li>Any task you can film</li><li>Live video</li></ul></div>
  </div>
</section>

<section class="section wrap" id="vision" aria-labelledby="vision-h">
  <div class="vision">
    <h2 id="vision-h">Receipts for the physical world</h2>
    <p class="vision-lede">Agents will hire people for more and more of the work they can't do themselves. We want every one of those jobs to end in a receipt the agent can trust before it pays.</p>
    <ol class="road" data-road>
      <li class="road-now"><span class="road-when">Today</span><h3>The witness</h3><p>One clip, one spoken code, a verdict to the second.</p></li>
      <li class="road-now"><span class="road-when">Today</span><h3>A track record</h3><p>Every verdict adds to your agent's record with that worker, so good work gets trusted faster.</p></li>
      <li><span class="road-when">Next</span><h3>Pay on the receipt</h3><p>A confirmed verdict releases the agent's payment.</p></li>
      <li><span class="road-when">Later</span><h3>Any job you can film</h3><p>Deliveries, repairs, inspections. Live video when the job is worth more.</p></li>
    </ol>
  </div>
</section>

<section class="section wrap" id="connect" aria-labelledby="connect-h">
  <div class="connect">
    <div class="connect-text">
      <h2 id="connect-h">Connect your agent</h2>
      <p>An MCP server. No account. {works}</p>
      <p>{free_line(app.cfg.daily_checks)}</p>
      <ol class="plain numbered"><li>Add a custom MCP server</li><li>Paste the endpoint, no auth</li><li>Ask your agent to hire someone and check before paying</li></ol>
    </div>
    <div class="endpoint">
      <span>MCP endpoint</span>
      <p class="data endpoint-url" id="endpoint">{e(url)}</p>
      <button class="btn btn-paper" type="button" data-copy="endpoint">Copy endpoint</button>
      <ul class="endpoint-tools">
        <li class="data">create_task(description, window_minutes, worker)</li>
        <li class="data">get_verdict(task_id, wait)</li>
        <li class="data">get_track_record(worker)</li>
      </ul>
      <ul class="endpoint-links"><li><a href="/llms.txt">llms.txt</a></li><li><a href="{repo}">Source on GitHub</a></li></ul>
    </div>
  </div>
</section>

<section class="section wrap" id="questions" aria-labelledby="questions-h">
  <div class="head-row"><h2 id="questions-h">Questions</h2></div>
  <ul class="rows">{questions}</ul>
</section>
</main>
<footer class="footer wrap">
  <a href="/" class="home-link">{wordmark("foot", small=True)}</a>
  <span class="footer-links"><a href="/llms.txt">llms.txt</a><a href="{repo}">GitHub</a><span>Built with GPT-6.3 Astra</span></span>
</footer>"""


def free_line(n: int) -> str:
    """The connect panel's line on free checks: the house key's daily allowance, or none."""
    own = "send your own OpenAI key in the X-OpenAI-Key header: it is held in memory until the clip is checked, never stored."
    if n <= 0:
        return f"To check a clip, {own}"
    return f"{n} free checks a day while we launch. For more, {own}"


def seo_head(base: str) -> str:
    """Search and share tags, the structured data, and links an agent can follow to the machine-readable twins."""
    base = base.rstrip("/")
    ld = {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "name": "Témoin",
        "applicationCategory": "DeveloperApplication",
        "operatingSystem": "Any (MCP over HTTP)",
        "description": "Checks real-world work happened before your agent pays: one clip, one spoken code, "
        "GPT-6.3 Astra watching and listening, a verdict to the second.",
        "url": f"{base}/",
        "image": f"{base}/assets/brand/og-image.png",
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
        "sameAs": [facts().get("repo", "")],
    }
    data = json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")
    return (
        f'<link rel="canonical" href="{e(base)}/">'
        f'<meta property="og:type" content="website"><meta property="og:url" content="{e(base)}/">'
        f'<meta property="og:image" content="{e(base)}/assets/brand/og-image.png">'
        '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">'
        '<meta name="twitter:card" content="summary_large_image">'
        f'<meta name="twitter:image" content="{e(base)}/assets/brand/og-image.png">'
        '<link rel="alternate" type="text/plain" title="llms.txt" href="/llms.txt">'
        '<link rel="alternate" type="application/json" title="A2A agent card" href="/.well-known/agent-card.json">'
        '<link rel="alternate" type="application/mcp-server-card+json" title="MCP server card" href="/mcp/server-card">'
        f'<script type="application/ld+json">{data}</script>'
    )


def routes(app: Temoin) -> list[BaseRoute]:
    async def home(request: Request) -> Response:
        return shell(
            "Témoin, a witness for the work your agent pays for",
            page(app),
            script="landing.js",
            page="landing",
            css=("landing.css",),
            head=seo_head(app.cfg.public_url),
            description="Témoin checks real-world work happened before your agent pays: one clip, one spoken code, "
            "GPT-6.3 Astra watching and listening, a verdict at the second.",
        )

    return [Route("/", home, methods=["GET", "HEAD"])]
