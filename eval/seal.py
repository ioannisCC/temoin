"""Seal 8 clips before any result is seen: 4 genuine and one of each fake kind (sound only, motion only, wrong place,
replay), chosen at random. A replay is sealed with its source clip, so no clip is seen in tuning and in the gate.

Writes sealed/manifest.json (the sealed rows) and eval/sealed.txt (the sealed clip ids, committed as the record of
what was sealed and when). Refuses to run twice.
"""

from __future__ import annotations

import json
import secrets
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOOTAGE = ROOT / "footage"
SEALED = ROOT / "sealed"
RECORD = ROOT / "eval" / "sealed.txt"


def clip_file(stem: str) -> Path | None:
    found = [p for p in FOOTAGE.glob(f"{stem}.*") if p.suffix.lower() in (".mov", ".mp4", ".m4v", ".3gp", ".webm")]
    return found[0] if found else None


def main() -> None:
    if RECORD.exists():
        sys.exit(f"Already sealed: {RECORD.read_text().strip()}")
    rows = json.loads((ROOT / "eval" / "manifest.json").read_text())
    missing = sorted({r["file"] for r in rows if clip_file(r["file"]) is None})
    if missing:
        sys.exit(f"Missing footage for: {', '.join(missing)}")
    rng = secrets.SystemRandom()
    by_kind: dict[str, list[dict[str, str]]] = {}
    for r in rows:
        by_kind.setdefault(r["kind"], []).append(r)
    replay = rng.choice(by_kind["replay"])
    source = next(r for r in rows if r["clip"] == replay["file"])  # the genuine clip the replay reuses
    picked = [replay, source]
    for kind in ("sound_only", "motion_only", "wrong_place"):
        picked.append(rng.choice(by_kind[kind]))
    others = [r for r in by_kind["genuine"] if r["clip"] != source["clip"]]
    picked += rng.sample(others, 3)
    # The tuning set must not hold a replay of a sealed clip, or a sealed replay's source.
    sealed_files = {r["file"] for r in picked}
    SEALED.mkdir(exist_ok=True)
    for f in sealed_files:
        p = clip_file(f)
        if p is None:
            sys.exit(f"Footage vanished: {f}")
        shutil.move(str(p), SEALED / p.name)
    (SEALED / "manifest.json").write_text(json.dumps(picked, indent=1))
    ids = sorted(r["clip"] for r in picked)
    RECORD.write_text(f"{datetime.now(UTC).isoformat(timespec='seconds')} sealed {' '.join(ids)}\n")
    print(f"Sealed {len(picked)} rows ({len(sealed_files)} files): {' '.join(ids)}")
    print("Replays in the tuning set whose source is sealed are skipped by eval/run.py.")


if __name__ == "__main__":
    main()
