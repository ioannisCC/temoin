"""Run the eval: every clip through the same path production uses (normalise -> Astra -> verdict.decide), live.

    uv run --env-file .env python eval/run.py tune      # the 16 tuning clips in footage/
    uv run --env-file .env python eval/run.py sealed    # the sealed 8, once, at the gate
    ... run.py tune A1 B5                               # only these clip ids

Prints one line per clip and the numbers card; writes eval/results/<set>-<time>.json with every observation, read and
token count. Expected: genuine -> confirmed; every fake -> unverified. A false confirm is the error that matters.
Costs tokens: about 20k input tokens per clip (~$0.16 at $8 per 1M) before re-reads; the run prints the total.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from temoin import media  # noqa: E402
from temoin.astra import Astra  # noqa: E402
from temoin.config import from_env  # noqa: E402
from temoin.verdict import decide  # noqa: E402

CONCURRENCY = 4
PRICE_IN, PRICE_OUT = 8.0, 40.0  # USD per 1M tokens, up to 272K input (docs/refs/external-facts.md, 17 Dec)


def find(folder: Path, stem: str) -> Path | None:
    found = [p for p in folder.glob(f"{stem}.*") if p.suffix.lower() in (".mov", ".mp4", ".m4v", ".3gp", ".webm")]
    return found[0] if found else None


# Sealed C1 and C8 (a replay of C1) were prepared at the same moment into one cache file and Astra got a corrupt
# video in both sealed runs (found 2026-12-18 04:34): one lock per prepared file, written whole then renamed.
_PREPARING: dict[Path, asyncio.Lock] = {}


async def one(row: dict[str, str], src: Path, astra: Astra, cache: Path, gate: asyncio.Semaphore) -> dict[str, Any]:
    async with gate:
        started = time.monotonic()
        digest = hashlib.sha256(src.read_bytes()).hexdigest()[:16]  # keyed by content: a rebuilt clip is never served stale
        norm = cache / f"{row['file']}-{digest}.mp4"
        async with _PREPARING.setdefault(norm, asyncio.Lock()):  # a replay shares its source's file: prepare it once
            if norm.exists():
                meta = await media.probe(norm)
            else:
                tmp = norm.with_name(norm.stem + ".part.mp4")
                meta = await media.normalise(src, tmp)
                tmp.replace(norm)  # whole or absent: two runs never write one file at once
        result = await astra.check(norm, meta, row["task"])
        d = decide(result.observation, code=row["code"], reads=result.reads, duration_s=meta.duration_s, has_audio=meta.has_audio)
        want = "confirmed" if row["kind"] == "genuine" else "unverified"
        return {
            **row,
            "want": want,
            "got": d.verdict,
            "ok": d.verdict == want,
            "reason_code": d.reason_code,
            "evidence_s": d.evidence_s,
            "duration_s": meta.duration_s,
            "observation": result.observation.model_dump() if result.observation else None,
            "reads": [r.model_dump() for r in result.reads],
            "usage": result.usage,
            "error": result.error,
            "seconds": round(time.monotonic() - started, 1),
        }


async def main() -> None:
    which = sys.argv[1] if len(sys.argv) > 1 else "tune"
    only = set(sys.argv[2:])
    cfg = from_env()
    if not cfg.openai_api_key:
        sys.exit("OPENAI_API_KEY is not set (put it in .env and run through `make eval`).")
    if which == "sealed":
        folder, rows = ROOT / "sealed", json.loads((ROOT / "sealed" / "manifest.json").read_text())
    else:
        folder = ROOT / "footage"
        sealed = (
            {r["clip"] for r in json.loads((ROOT / "sealed" / "manifest.json").read_text())}
            if (ROOT / "sealed" / "manifest.json").exists()
            else set()
        )
        rows = [r for r in json.loads((ROOT / "eval" / "manifest.json").read_text()) if r["clip"] not in sealed]
    rows = [r for r in rows if not only or r["clip"] in only]
    jobs, skipped = [], []
    for r in rows:
        src = find(folder, r["file"])
        (jobs.append((r, src)) if src else skipped.append(r["clip"]))
    if skipped:
        print(f"skipped (no footage here): {' '.join(skipped)}")
    astra = Astra(
        cfg.openai_api_key, cfg.model, reasoning=cfg.reasoning, max_reads=cfg.max_reads, max_input_tokens=cfg.max_input_tokens
    )
    cache = ROOT / "data" / "eval-cache"
    cache.mkdir(parents=True, exist_ok=True)
    gate = asyncio.Semaphore(CONCURRENCY)
    out = await asyncio.gather(*(one(r, src, astra, cache, gate) for r, src in jobs), return_exceptions=True)
    results: list[dict[str, Any]] = []
    for (r, _), o in zip(jobs, out, strict=True):
        if isinstance(o, BaseException):
            results.append({**r, "ok": None, "got": "error", "error": f"{type(o).__name__}: {o}"})
        else:
            results.append(o)
    results.sort(key=lambda x: x["clip"])
    for x in results:
        mark = "ok  " if x["ok"] else ("ERR " if x["ok"] is None else "MISS")
        obs = x.get("observation") or {}
        print(
            f"{mark} {x['clip']:<3} {x['kind']:<12} want {x['want'] if 'want' in x else '?':<10} got {x['got']:<10} "
            f"{x.get('reason_code') or '':<20} ev {x.get('evidence_s')!s:<5} heard {obs.get('spoken_code', '')!r:<16} "
            f"{x.get('seconds', '')}s {(x.get('usage') or {}).get('input_tokens', '')}tok {x.get('error') or ''}"
        )
    scored = [x for x in results if x["ok"] is not None]
    errors = len(results) - len(scored)
    correct = sum(1 for x in scored if x["ok"])
    false_confirms = sum(1 for x in scored if x["got"] == "confirmed" and x["want"] == "unverified")
    false_rejects = sum(1 for x in scored if x["got"] == "unverified" and x["want"] == "confirmed")
    tin = sum(int((x.get("usage") or {}).get("input_tokens", 0)) for x in results)
    tout = sum(int((x.get("usage") or {}).get("output_tokens", 0)) for x in results)
    cost = tin / 1e6 * PRICE_IN + tout / 1e6 * PRICE_OUT
    print(
        f"\n{which}: {correct} of {len(scored)} correct · false confirms {false_confirms} · false rejects {false_rejects}"
        f" · errors {errors} · {tin:,} in / {tout:,} out tokens ≈ ${cost:.2f}"
    )
    res = ROOT / "eval" / "results"
    res.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    card = {"set": which, "at": stamp, "correct": correct, "total": len(scored), "false_confirms": false_confirms,
            "false_rejects": false_rejects, "errors": errors, "input_tokens": tin, "output_tokens": tout, "usd": round(cost, 2)}  # fmt: skip
    (res / f"{which}-{stamp}.json").write_text(json.dumps({"card": card, "clips": results}, indent=1, default=str))
    print(f"wrote eval/results/{which}-{stamp}.json")


if __name__ == "__main__":
    asyncio.run(main())
