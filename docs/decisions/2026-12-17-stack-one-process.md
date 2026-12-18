# One Python process on mcp 2.3.0, SQLite on a volume

**Decision.** Témoin is one Python 3.12 service: the low-level `mcp` 2.3.0 Server (stateless Streamable HTTP at
`/mcp`), Starlette pages, ffmpeg for clips, `openai` 3.72.0 for Astra. State is one SQLite file (WAL) on the Railway
volume at `/data`, beside the clips. Exactly one process.

**Context.** Fifteen hours to the cutoff, one builder. The MCP skeleton (the pinned SDK, stateless transport) is a known quantity,
connected from ChatGPT and Claude before. The data is a few tables of tasks; checks run in the same
process as background tasks; clips must sit on a disk ffmpeg can read.

**Consequences.** No Postgres to run or migrate; tests use the real database file. Checks in flight die with a
restart: `Temoin.resume()` re-runs any task left in `checking`. Transitions are single guarded UPDATEs, so a second
clip or a second verdict is refused by the database, not by a check-then-write.

**Revisit when** a second process or instance is needed (checks fan out across workers, or uploads outgrow one disk).
