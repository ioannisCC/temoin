<p align="center">
  <img src="web/assets/brand/temoin-blue.svg" alt="témoin" width="320">
</p>

<p align="center"><b>Checks real-world work happened before your agent pays.</b></p>

<p align="center">
  <a href="https://www.producthunt.com/products/temoin?embed=true&utm_source=badge-featured&utm_medium=badge&utm_campaign=badge-temoin"><img alt="Témoin on Product Hunt" width="250" height="54" src="https://api.producthunt.com/widgets/embed-image/v1/featured.svg?post_id=1368744&theme=light&t=1797570292556"></a>
</p>

<p align="center">
  <a href="https://temoin.dev">Live site</a> &nbsp;
  <a href="https://temoin.dev/llms.txt">llms.txt</a> &nbsp;
  <a href="https://youtu.be/53eQMlzJaxk">The launch film</a>
</p>

<p align="center">
  <a href="https://youtu.be/53eQMlzJaxk"><img src="launch/film-poster.png" alt="Watch the 60-second launch film" width="720"></a>
</p>

Agents now pay people for work in the physical world. Témoin is the witness. The agent opens a task, the worker films
it in one take saying a one-time code, GPT-6.3 Astra watches and listens to the clip, and plain code decides:
`confirmed` or `unverified`, the second it happened, and why.

## How it works

1. **The agent opens a task.** `create_task("Drop the parcel in the green bin")` returns a spoken code such as
   `amber four` and a capture link for the worker.
2. **The worker films one take** on that link, in any phone browser: the code first, then the task.
3. **Astra watches and listens.** Témoin serves every read itself: the whole clip at 2 frames a second with its
   sound, then the two seconds around the action at 8. Astra reports what it saw and heard, with seconds. It is
   never told the code.
4. **Code decides.** Seven checks run on that report, in order. Any doubt is `unverified`.
5. **The agent acts.** `get_verdict` returns the verdict, the evidence second, the reason, each check and each
   read. Release payment on `confirmed`; on `unverified`, ask for a new take.
6. **The record builds.** Pass a `worker` id and every verdict adds to that person's track record, which
   `get_track_record` returns before you hire them again.

| A fake | Comes back as |
|---|---|
| The end state was there before the clip began | `unverified`, `staged_scene` |
| A thud plays and nothing moves | `unverified`, `sound_without_motion` |
| Last week's clip sent for today's task | `unverified`, `wrong_code` |
| The same file sent for two tasks | `unverified`, `reused_clip` |
| A phone filming a screen that plays an old take | `unverified`, `screen_replay` |
| The code from one take, the action from another | `unverified`, `not_one_take` |

## Connect

Name the exact object and place in the task ("the call button under the 18 sign", not "the button"): the action is
checked against those words, so a vague task lets the wrong object or place pass.

| Surface | Address |
|---|---|
| MCP (Streamable HTTP, no auth) | `https://temoin.dev/mcp` |
| A2A 1.0 (JSON-RPC) | `/a2a`, card at `/.well-known/agent-card.json` |
| MCP Server Card | `/mcp/server-card` |
| WebMCP | registered on the home page for browser agents |
| llms.txt | `/llms.txt` |

Tools: `create_task(description, window_minutes, worker)`, `get_verdict(task_id, wait)` and `get_track_record(worker)`.
`worker` is your own private id for the person (a UUID is ideal): Témoin keeps their record under its hash, never the id.

Témoin gives 20 free checks a day on launch day. For more, send your own OpenAI key in the `X-OpenAI-Key` header:
it is held in memory only until your clip is checked, and never stored.

## Run it yourself

```bash
uv sync
make check          # ruff, mypy strict, pytest: the gate
make dev-fixture    # no model; every verdict is labelled fixture
make dev            # live; needs OPENAI_API_KEY in .env
```

Deploys as one container (`Dockerfile`) with a volume for the clips and the SQLite file.

## What is tested, honestly

The test set is real stock footage with the code and the action's sound added using ElevenLabs (`eval/SHOOT.md`, the
protocol; `eval/manifest.json`, the labels). Latest run at production settings: 22 of 22 right, 0 false confirms.
Every run is in `eval/results/` and every change to the set is logged in `eval/sealed.txt`. Treat the numbers as a
pipeline test, not a field result. What it does not stop yet, and what comes next: [ROADMAP.md](ROADMAP.md).

## Layout

| Path | What |
|---|---|
| `src/temoin/` | The server: MCP tools, A2A and discovery, capture and evidence pages, the Astra client, the verdict rules |
| `web/` | Styles, scripts, fonts, brand marks, and `facts.json` (the launch facts the home page shows) |
| `eval/` | The test protocol, labels, the seal and the runner |
| `tests/` | The gate: round trip, refusals, the review's holes, discovery and A2A |
| `scripts/` | `ship.sh` (deploy a commit and check it live), `build_wordmark.py` (the logo files) |
| `launch/` | The launch film, the Product Hunt gallery and the social images |

Agents working in this repo: read [AGENTS.md](AGENTS.md).

MIT licence. Credits in [DEPENDENCIES.md](DEPENDENCIES.md).
