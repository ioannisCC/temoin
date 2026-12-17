"""A checker with no model, for tests and for running Témoin without a key (TEMOIN_FIXTURE=1).

Its answers are labelled `fixture` everywhere they appear. It reports a fixed observation and reads that cover the
whole clip the way the prompt asks Astra to read it, so the verdict rules run exactly as they do live.
"""

from __future__ import annotations

from pathlib import Path

from temoin import media
from temoin.contracts import Mode, Read
from temoin.service import CheckResult
from temoin.verdict import Observation


def whole_clip_reads(duration_s: float, key_s: float | None) -> list[Read]:
    reads = [Read(start_s=0.0, end_s=duration_s, fps=2.0, frames=True, audio=True)]
    if key_s is not None:
        reads.append(Read(start_s=max(0.0, key_s - 1), end_s=min(duration_s, key_s + 1), fps=8.0, frames=True, audio=True))
    return reads


class FakeChecker:
    mode: Mode = "fixture"

    def __init__(self, observation: Observation | None = None, reads: list[Read] | None = None, error: str | None = None) -> None:
        self.observation = observation
        self.reads = reads
        self.error = error
        self.calls = 0

    async def check(self, clip: Path, meta: media.Meta, description: str) -> CheckResult:
        self.calls += 1
        if self.error:
            return CheckResult(None, [], {"steps": 0}, error=self.error)
        obs = self.observation or Observation(
            spoken_code="",
            code_at_s=None,
            action_seen=False,
            action_at_s=None,
            right_place=False,
            sound_heard=False,
            sound_at_s=None,
            end_state_at_start=False,
            one_take=True,
            confidence="low",
            observed="Fixture checker: no model looked at this clip.",
        )
        reads = self.reads if self.reads is not None else whole_clip_reads(meta.duration_s, obs.action_at_s)
        return CheckResult(obs, reads, {"steps": 1, "input_tokens": 0, "output_tokens": 0})
