# Astra reads the clip in client mode; code decides the verdict

**Decision.** Astra reads the clip through `video_read` with `execution: "client"`: Témoin serves each read (frames
as JPEG at the requested fps and size, sound as 16 kHz WAV) and logs it. Astra returns observations only, as strict
structured output (`verdict.Observation`). `verdict.decide()` turns them into `confirmed` or `unverified` with plain
comparisons. Astra is never told the task's spoken code: it writes down the code it hears and code compares.

**Context.** Server mode is faster to wire but hides which seconds Astra looked at. The brief's coverage guard needs
that log. A model told the expected code may "hear" it in a replayed clip.

**Consequences.** Every verdict carries its reads. A `confirmed` stands only if the whole clip was read at 1 fps or
more with sound, and the evidence second and the code fall inside reads Astra actually made (`coverage_gap`
otherwise). The loop has hard stops: 8 model turns, 10 reads, a token budget, 12 fps and 96 frames per read.

**Revisit when** the sealed set shows a false confirm the rules cannot express, or reads cost far more than the
prototype estimate (log: `usage` on every verdict).
