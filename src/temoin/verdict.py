"""The verdict, decided in code from what Astra reports. Astra observes; this module decides.

Decision hidden here: when a clip counts as proof. Every rule is a plain comparison on Astra's structured report,
the spoken code and the reads Astra actually made. Anything missing or unsure lands on `unverified`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field

from temoin import codes
from temoin.contracts import CHECK_LABEL, REASON_TEXT, Check, CheckName, Read, ReasonCode, VerdictWord

SYNC_TOLERANCE_S: Final = 0.6  # seen and heard further apart than this are two different moments
MIN_FPS: Final = 1.0  # the coverage guard: every second of the clip read at 1 fps or more
MAX_GAP_S: Final = 1.0  # largest unread stretch the guard forgives between reads (frame spacing at 1 fps)
EDGE_S: Final = 0.3  # the reads must start this close to 0 and end this close to the clip's end (Codex, 18 Dec)


class Observation(BaseModel):
    """What Astra reports about one clip: observations only, no verdict. Parsed from structured output."""

    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    spoken_code: str = Field(description="The two-word code spoken on the clip, verbatim, or empty if none.")
    code_at_s: float | None = Field(description="Second the code is spoken, or null.")
    action_seen: bool = Field(description="The task's action is visibly performed by a person in the clip.")
    action_at_s: float | None = Field(description="Second the action completes (contact or the end of the motion), or null.")
    right_place: bool = Field(description="The action is done on the object and place the task names.")
    sound_heard: bool = Field(description="The sound the action makes is heard.")
    sound_at_s: float | None = Field(description="Second that sound is heard, or null.")
    end_state_at_start: bool = Field(description="The task's end state is already in place before the action.")
    one_take: bool = Field(description="One continuous shot: no cut, jump or splice between the code and the action.")
    screen_or_playback: bool = Field(
        default=False,
        description="The action is shown on a screen, monitor, phone or print being filmed, not in front of the camera.",
    )
    confidence: Literal["high", "medium", "low"]
    observed: str = Field(max_length=240, description="One plain sentence: what happens in the clip.")


@dataclass(frozen=True)
class Decision:
    verdict: VerdictWord
    reason_code: ReasonCode | None
    reason: str
    evidence_s: float | None
    checks: list[Check]


def _counts(r: Read, frames: bool) -> bool:
    return (r.frames and (r.fps or 0) >= MIN_FPS) if frames else r.audio


def _covered(reads: list[Read], duration_s: float, *, frames: bool) -> bool:
    spans = sorted((max(0.0, r.start_s), min(duration_s, r.end_s)) for r in reads if _counts(r, frames))
    if not spans or spans[0][0] > EDGE_S:
        return False
    reach = 0.0
    for start, end in spans:
        if start > reach + MAX_GAP_S:
            return False
        reach = max(reach, end)
    return reach >= duration_s - EDGE_S


def _read_at(reads: list[Read], t: float | None, *, frames: bool) -> bool:
    if t is None:
        return False
    return any(r.start_s - 0.05 <= t <= r.end_s + 0.05 for r in reads if (r.frames if frames else r.audio))


def _s(t: float | None) -> str:
    return f"{t:.1f} s" if t is not None else "?"


def decide(
    obs: Observation | None,
    *,
    code: str,
    reads: list[Read],
    duration_s: float,
    has_audio: bool,
) -> Decision:
    """Turn Astra's report into a verdict. The first failing rule names the reason; later checks show as not reached."""
    results: dict[CheckName, tuple[bool | None, float | None]] = {}

    def done(reason: ReasonCode, detail: str = "") -> Decision:
        checks = [
            Check(name=n, label=CHECK_LABEL[n], passed=results.get(n, (None, None))[0], at_s=results.get(n, (None, None))[1])
            for n in CHECK_LABEL
        ]
        return Decision("unverified", reason, f"{REASON_TEXT[reason]}{' ' + detail if detail else ''}", None, checks)

    if not has_audio:
        return done("no_sound_track")
    if obs is None:
        return done("check_failed")
    seconds = (obs.code_at_s, obs.action_at_s, obs.sound_at_s)
    if any(t is not None and not (0.0 <= t <= duration_s + 0.25) for t in seconds):
        return done("unsure", "A reported second falls outside the clip.")

    # 1. The code: the task's own, alone, spoken, before the action. A different code means another task's clip.
    heard, other = codes.match(code, obs.spoken_code)
    if heard != "heard":
        results["code"] = (False, obs.code_at_s)
        if heard == "wrong_code":
            return done("wrong_code", f"Heard “{other}”, expected “{code}”.")
        if heard == "several_codes":
            return done("several_codes")
        return done("code_not_heard", f"Expected “{code}”.")
    if obs.screen_or_playback:
        results["code"] = (True, obs.code_at_s)
        results["motion"] = (False, obs.action_at_s)
        return done("screen_replay")

    # 2. Motion and sound: both, about the same thing, at the same moment, in the right place.
    if obs.end_state_at_start and obs.sound_heard:
        results["code"] = (True, obs.code_at_s)
        results["motion"] = (False, None)
        return done("staged_scene", f"Sound at {_s(obs.sound_at_s)}." if obs.sound_at_s is not None else "")
    if obs.sound_heard and not obs.action_seen:
        results["code"] = (True, obs.code_at_s)
        results["motion"] = (False, None)
        results["sound"] = (True, obs.sound_at_s)
        return done("sound_without_motion", f"Sound at {_s(obs.sound_at_s)}.")
    if obs.action_seen and not obs.sound_heard:
        results["code"] = (True, obs.code_at_s)
        results["motion"] = (True, obs.action_at_s)
        results["sound"] = (False, None)
        return done("motion_without_sound", f"Action at {_s(obs.action_at_s)}.")
    if not obs.action_seen:
        results["code"] = (True, obs.code_at_s)
        results["motion"] = (False, None)
        results["sound"] = (False, None)
        return done("no_action")
    results["motion"] = (True, obs.action_at_s)
    results["sound"] = (True, obs.sound_at_s)
    if not obs.right_place:
        results["code"] = (True, obs.code_at_s)
        results["right_place"] = (False, obs.action_at_s)
        return done("wrong_place", f"At {_s(obs.action_at_s)}.")
    results["right_place"] = (True, obs.action_at_s)
    if obs.action_at_s is None or obs.sound_at_s is None or not abs(obs.action_at_s - obs.sound_at_s) <= SYNC_TOLERANCE_S:
        results["code"] = (True, obs.code_at_s)
        results["same_moment"] = (False, obs.action_at_s)
        return done("out_of_sync", f"Seen at {_s(obs.action_at_s)}, heard at {_s(obs.sound_at_s)}.")
    results["same_moment"] = (True, obs.action_at_s)

    # 3. Order and continuity: the code comes first, in the same unbroken shot.
    if obs.code_at_s is None or obs.code_at_s >= obs.action_at_s:
        results["code"] = (False, obs.code_at_s)
        return done("code_after_action", f"Code at {_s(obs.code_at_s)}, action at {_s(obs.action_at_s)}.")
    results["code"] = (True, obs.code_at_s)
    if not obs.one_take:
        results["one_take"] = (False, None)
        return done("not_one_take")
    results["one_take"] = (True, None)
    if obs.confidence == "low":
        return done("unsure")

    # 4. The coverage guard: the whole clip read at 1 fps or more, the evidence second inside a frame read and a
    #    sound read, and the code inside a sound read. Otherwise Astra may have judged from a few frames.
    evidence = obs.action_at_s
    whole = _covered(reads, duration_s, frames=True) and _covered(reads, duration_s, frames=False)
    pinned = (
        _read_at(reads, evidence, frames=True)
        and _read_at(reads, evidence, frames=False)
        and _read_at(reads, obs.code_at_s, frames=False)
    )
    results["whole_clip"] = (whole and pinned, None)
    if not (whole and pinned):
        return done("coverage_gap")

    checks = [Check(name=n, label=CHECK_LABEL[n], passed=results[n][0], at_s=results[n][1]) for n in CHECK_LABEL]
    reason = (
        f"Code “{code}” heard at {_s(obs.code_at_s)}, before the action. "
        f"At {_s(evidence)} the action is seen and its sound heard in the same second, in one continuous take."
    )
    return Decision("confirmed", None, reason, evidence, checks)


def refuse(reason: ReasonCode, detail: str = "") -> Decision:
    """An unverified decision made without Astra's report (a reused clip, a swept check): every check not reached."""
    checks = [Check(name=n, label=CHECK_LABEL[n], passed=None) for n in CHECK_LABEL]
    return Decision("unverified", reason, f"{REASON_TEXT[reason]}{' ' + detail if detail else ''}", None, checks)
