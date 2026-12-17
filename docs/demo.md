# The demo

**One sentence.** An agent in ChatGPT hires a person to drop a parcel in a bin; Témoin confirms the real take at the
second the parcel lands, and catches a staged fake and a replayed clip, each with its reason.

## The cast (frozen)

| Role | Who | Tested or scripted |
|---|---|---|
| The agent | ChatGPT in developer mode, connected to `https://temoin-production.up.railway.app/mcp` | live, unscripted prompt |
| The worker | the owner, on his phone, on the capture page | live |
| The checker | GPT-6.3 Astra, client-mode reads, verdict decided in code | live |
| The task | "Drop the parcel in the bin" | the same physical parcel and bin in every take |

## The 60-second film (sound off works: every verdict is on-screen text)

| Time | Beat | What is on screen | Source |
|---|---|---|---|
| 0:00 | Hook | "Agents now pay people for real-world tasks. How does the agent know it happened?" | type card |
| 0:04 | The ask | ChatGPT: "Hire someone to drop the parcel in the bin, and check it before paying." → `create_task` card: **amber four** | real ChatGPT screen recording |
| 0:12 | The real take | Phone clip: "amber four", the parcel drops, thud. Verdict card **CONFIRMED at 4.6 s** | real footage, real verdict |
| 0:24 | Fake 1, staged | Parcel already in the bin, thud dubbed. **UNVERIFIED**: sound with no motion | real footage, real verdict |
| 0:34 | Fake 2, replay | The real clip sent for a new task. **UNVERIFIED**: wrong code | real verdict |
| 0:44 | The agent holds | ChatGPT: holds payment, asks for a new take (real get_verdict call; no payment shown) | real ChatGPT |
| 0:50 | Numbers | The sealed test as it came out: correct out of total, false confirms | `eval/results/sealed-*.json` |
| 0:56 | Close | "Receipts for the physical world." · temoin URL | type card |

The evidence page (clip, verdict, measured motion and sound timeline, Astra's reads) carries every verdict shot:
clicking the evidence second jumps the player to the moment.

## Mocked right now

- Nothing in the verdict path. The ChatGPT connection is not yet tested by a person (owner to add the connector).
- No payment exists anywhere: the agent "holding payment" is its own words, not a Témoin feature.

## Risks, each with a fallback

1. ChatGPT will not connect or draw the card → film the same calls from Codex CLI (`codex mcp add temoin --url …`),
   text answers are complete without the card.
2. Astra misreads a real take → the sealed numbers say so; the claim narrows to the task types that passed.
3. A verdict takes too long on camera → cut on the "Watching and listening" state; never fake a verdict.
4. Wifi or Railway down while filming → every verdict is stored; the evidence pages replay them.
