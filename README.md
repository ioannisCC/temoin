# Témoin

**Checks real-world work happened before your agent pays.**

Agents now hire people for real-world tasks. Témoin checks the proof clip with GPT-6.3 Astra, watching and listening
at once: `confirmed` or `unverified`, the exact second, and why.

1. The agent calls `create_task("Drop the parcel in the bin")` and gets a one-time spoken code and a capture link.
2. The worker films the task on that link, saying the code on camera first, in one take.
3. Astra reads the clip's frames and sound on one timeline and reports what it saw and heard, with seconds.
4. Code decides: the right code before the action, motion and sound at the same second, the right place, one take,
   and the whole clip read. The agent gets the verdict, the evidence second and a reason it can quote.

A staged scene with dubbed sound, motion with no sound, the action in the wrong place, and a replayed clip with the
wrong code all come back `unverified`, each with its own reason.

## Connect

MCP server (Streamable HTTP, no auth): `https://<host>/mcp`. Tools: `create_task`, `get_verdict`.

## Run

```
uv sync
make check          # lint, types, tests
make dev-fixture    # no model: verdicts labelled fixture
make dev            # live: needs OPENAI_API_KEY in .env
```

MIT licence. Credits in [DEPENDENCIES.md](DEPENDENCIES.md).
