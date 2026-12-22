# Roadmap

What Témoin does not stop yet, and what comes next. Every item names the hole it closes.

## Open holes

| Hole | Today | The fix |
|---|---|---|
| An old real clip of the very same job, with the new code dubbed over it by an AI voice | The capture link accepts any file | Live capture and a visual challenge (next week, 1 and 2) |
| A look-alike object or the wrong place | Témoin checks the named object on sight; a close fake can pass | A reference photo and location at task creation; a printed QR tag on the object for jobs that matter |
| Doing the job, then undoing it after filming | One clip proves an event, not that it stays done | Hold the payout, then a "still there?" re-check |
| Words or text in the clip aimed at the model | Astra fills a strict form and plain code decides; words in the clip are evidence, never instructions | Any speech or text beyond the code makes the clip unverified; attack clips in the test set (next week, 3) |
| 512 codes, so old takes with a matching code can be banked | No code is reissued within a day; exact-byte reuse is caught | Longer codes (word, word, number), a 10-minute expiry, a fingerprint of every clip to catch re-encoded reuse |

## Next week

1. **Live capture.** The page records in the browser and streams to Témoin second by second. The code appears
   only once filming has started, works once, and expires after 10 minutes. Closes the dubbed old clip and banked
   codes. About 2–3 days.
2. **A visual challenge.** At a moment the server picks, the worker shows something on camera ("hold up three
   fingers by the bin"), so dubbing the audio alone cannot pass. About 1 day.
3. **Attack-proofing.** Speech or text beyond the code and the task makes a clip unverified; about 15 attack clips
   (spoken and written instructions, hidden text) join the test set. About 1 day.

## After that

- Payment released on a confirmed verdict, with a hold and a re-check for jobs that can be undone.
- A reference photo and location for each task; a QR tag read by plain code for valuable jobs.
- A record the worker carries to every agent (today the record is per agent, keyed on the agent's worker id).
- A worker id hashed with a server secret, not a plain hash.
- An own OpenAI key checked when the task is created, not after filming.
- Signed capture from a native app (device attestation, content credentials) when the job is worth it.
- Any task you can film, and live video.

## A use case from launch feedback: agents that act when you can't

Tasks someone wants done in private, or set up to happen after they die: you leave money and instructions, your
agent carries them out later, hires someone for each job, and pays only if Témoin saw it happen. What that needs
beyond today:

- **Tasks planned far ahead:** create the task when the job is due, from instructions written months or years
  earlier; the code is still drawn at that moment, so nothing can be filmed in advance.
- **Private evidence:** the clip and the evidence page visible only to the agent that asked, and the clip deleted
  once the verdict is final (today anyone with the task id can open the evidence page).
- **A record that outlives a session:** the track record and every verdict kept as a durable receipt the agent, or
  a person it answers to, can check later.
- **Payment held by the agent, not Témoin:** Témoin stays the witness; the agent or its executor releases the money.

## Operations

- Free checks on the house key are for launch day only: `TEMOIN_DAILY_CHECKS=0` from Saturday 19 December. After
  that, a caller sends their own OpenAI key.
- Decided against for now: the host allow-list on `/a2a`. A2A is meant to be reachable from any client.
