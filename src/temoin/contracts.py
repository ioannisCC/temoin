"""The public contract: tool arguments, the verdict, its checks and the closed list of reasons. No logic.

Once an agent reads a field or a code it is permanent: add, never rename or reuse.
"""

from __future__ import annotations

from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field

Status = Literal["awaiting_clip", "checking", "done", "expired"]
VerdictWord = Literal["confirmed", "unverified"]
Mode = Literal["live", "fixture"]

# Why a clip is unverified, most telling first. The order is the order verdict.decide() checks them in.
ReasonCode = Literal[
    "expired",
    "clip_unreadable",
    "clip_too_long",
    "no_sound_track",
    "reused_clip",
    "wrong_code",
    "several_codes",
    "code_not_heard",
    "screen_replay",
    "staged_scene",
    "sound_without_motion",
    "motion_without_sound",
    "no_action",
    "wrong_place",
    "out_of_sync",
    "code_after_action",
    "not_one_take",
    "unsure",
    "coverage_gap",
    "check_failed",
]

REASON_TEXT: Final[dict[str, str]] = {
    "expired": "The clip arrived after the task's window closed.",
    "clip_unreadable": "The clip could not be read as a video.",
    "clip_too_long": "The clip is longer than the limit.",
    "no_sound_track": "The clip has no sound track, so the sound of the action cannot be checked.",
    "reused_clip": "This exact clip was already sent for another task.",
    "wrong_code": "A different code was spoken: this clip was made for another task, or replayed.",
    "several_codes": "More than one code was spoken: reciting codes in the hope one matches is not the code.",
    "code_not_heard": "The task's code was not heard in the clip.",
    "screen_replay": "The action is shown on a screen or a print being filmed, not happening in front of the camera.",
    "staged_scene": "The end state was already in place before the action: a staged scene.",
    "sound_without_motion": "The sound of the action is heard, but nothing in view makes it.",
    "motion_without_sound": "The action is seen, but the sound it makes is not heard.",
    "no_action": "The task's action is neither seen nor heard.",
    "wrong_place": "The action happens, but not on the object or place the task names.",
    "out_of_sync": "What is seen and what is heard do not happen at the same moment.",
    "code_after_action": "The code was spoken after the action, not before it.",
    "not_one_take": "The clip is cut: the code and the action are not in one continuous shot.",
    "unsure": "The check could not tell with confidence, so it does not confirm.",
    "coverage_gap": "The checker did not read the whole clip, so the verdict cannot stand.",
    "check_failed": "The check did not complete.",
}

CheckName = Literal["code", "motion", "sound", "same_moment", "right_place", "one_take", "whole_clip"]
CHECK_LABEL: Final[dict[CheckName, str]] = {
    "code": "Code heard before the action",
    "motion": "Action seen",
    "sound": "Action heard",
    "same_moment": "Seen and heard at the same second",
    "right_place": "Right object and place",
    "one_take": "One continuous take",
    "whole_clip": "Whole clip read",
}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CreateTaskArgs(Strict):
    description: str = Field(
        min_length=3,
        max_length=200,
        description="The physical task the worker must film, in plain words, e.g. 'Drop the parcel in the bin'.",
    )
    window_minutes: int = Field(
        default=30,
        ge=5,
        le=1440,
        description="How long the worker has to film and send the clip, in minutes. Default 30.",
    )


class GetVerdictArgs(Strict):
    task_id: str = Field(pattern=r"^t_[A-Za-z0-9_-]{8,32}$", description="The task_id that create_task returned.")
    wait: bool = Field(
        default=False,
        description="If true and the verdict is not ready, wait up to 20 seconds for the status to change before answering.",
    )


class Read(Strict):
    """One read Astra made of the clip: which seconds, at what frame rate, frames and/or sound."""

    start_s: float
    end_s: float
    fps: float | None
    frames: bool
    audio: bool


class Check(Strict):
    name: CheckName
    label: str
    passed: bool | None  # None: not reached, because an earlier check already decided
    at_s: float | None = None


class TaskCreated(Strict):
    task_id: str
    code: str
    capture_url: str
    expires_at: str
    say: str


class VerdictView(Strict):
    task_id: str
    description: str
    status: Status
    verdict: VerdictWord | None = None
    evidence_s: float | None = None
    reason_code: ReasonCode | None = None
    reason: str | None = None
    observed: str | None = None
    checks: list[Check] = []
    reads: list[Read] = []
    duration_s: float | None = None
    page_url: str
    next_step: str
    mode: Mode
