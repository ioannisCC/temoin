"""The verdict rules: each kind of fake lands on its own reason; only a clean, fully read clip is confirmed."""

from __future__ import annotations

from typing import Any

from temoin import codes
from temoin.contracts import Read
from temoin.fixtures import whole_clip_reads
from temoin.verdict import Observation, decide

CODE = "amber four"


def obs(**over: Any) -> Observation:
    base: dict[str, Any] = {
        "spoken_code": "Amber 4",
        "code_at_s": 1.1,
        "action_seen": True,
        "action_at_s": 4.6,
        "right_place": True,
        "sound_heard": True,
        "sound_at_s": 4.7,
        "end_state_at_start": False,
        "one_take": True,
        "confidence": "high",
        "observed": "A hand drops a parcel into the bin at 4.6 s.",
    }
    base.update(over)
    return Observation(**base)


def run(
    o: Observation | None, reads: list[Read] | None = None, *, has_audio: bool = True
) -> tuple[str, str | None, float | None]:
    d = decide(o, code=CODE, reads=whole_clip_reads(8.0, 4.6) if reads is None else reads, duration_s=8.0, has_audio=has_audio)
    return d.verdict, d.reason_code, d.evidence_s


def test_a_clean_take_is_confirmed_at_the_action_second() -> None:
    assert run(obs()) == ("confirmed", None, 4.6)


def test_each_fake_gets_its_own_reason() -> None:
    assert run(obs(spoken_code="violet two"))[1] == "wrong_code"  # a replayed clip from another task
    assert run(obs(spoken_code=""))[1] == "code_not_heard"
    assert run(obs(end_state_at_start=True))[1] == "staged_scene"
    assert run(obs(action_seen=False, action_at_s=None))[1] == "sound_without_motion"
    assert run(obs(sound_heard=False, sound_at_s=None))[1] == "motion_without_sound"
    assert run(obs(right_place=False))[1] == "wrong_place"
    assert run(obs(sound_at_s=6.0))[1] == "out_of_sync"
    assert run(obs(code_at_s=5.5))[1] == "code_after_action"
    assert run(obs(one_take=False))[1] == "not_one_take"
    assert run(obs(confidence="low"))[1] == "unsure"


def test_no_report_and_no_sound_track_never_confirm() -> None:
    assert run(None)[:2] == ("unverified", "check_failed")
    assert run(obs(), has_audio=False)[:2] == ("unverified", "no_sound_track")


def test_the_coverage_guard_refuses_a_verdict_from_a_few_frames_near_the_sound() -> None:
    near_the_sound_only = [Read(start_s=3.5, end_s=5.5, fps=8, frames=True, audio=True)]
    assert run(obs(), near_the_sound_only)[1] == "coverage_gap"
    slow = [Read(start_s=0, end_s=8, fps=0.5, frames=True, audio=True)]
    assert run(obs(), slow)[1] == "coverage_gap"
    no_sound_read = [Read(start_s=0, end_s=8, fps=2, frames=True, audio=False)]
    assert run(obs(), no_sound_read)[1] == "coverage_gap"


def test_checks_name_the_failing_step_and_leave_later_ones_unreached() -> None:
    d = decide(obs(right_place=False), code=CODE, reads=whole_clip_reads(8.0, 4.6), duration_s=8.0, has_audio=True)
    by = {c.name: c.passed for c in d.checks}
    assert by["right_place"] is False and by["motion"] is True and by["one_take"] is None


def test_codes_match_spoken_forms_and_refuse_near_misses() -> None:
    assert codes.heard("amber four", "uh, Amber... four!")
    assert codes.heard("amber four", "amber 4")
    assert not codes.heard("amber four", "four amber")
    assert not codes.heard("amber four", "amber five")
    assert codes.is_valid(codes.new_code() or "")
