"""Tasks and their verdicts in one SQLite file. One process owns it (decision 2026-12-17-one-process-sqlite).

Decision hidden here: the state machine of a task. Transitions are single guarded UPDATEs, so a second clip or a
second verdict for the same task is stopped by the WHERE clause, not by a check-then-write.

    awaiting_clip --clip--> checking --verdict--> done
    awaiting_clip --window closes--> expired (derived on read, never written)
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
  id               TEXT PRIMARY KEY,
  description      TEXT NOT NULL,
  code             TEXT NOT NULL,
  capture_token    TEXT NOT NULL,
  created_at       TEXT NOT NULL,
  expires_at       TEXT NOT NULL,
  status           TEXT NOT NULL CHECK (status IN ('awaiting_clip', 'checking', 'done')),
  clip_path        TEXT,
  clip_sha256      TEXT,
  clip_received_at TEXT,
  duration_s       REAL,
  verdict          TEXT CHECK (verdict IN ('confirmed', 'unverified')),
  reason_code      TEXT,
  reason           TEXT,
  evidence_s       REAL,
  observed         TEXT,
  checks_json      TEXT,
  reads_json       TEXT,
  usage_json       TEXT,
  mode             TEXT NOT NULL CHECK (mode IN ('live', 'fixture')),
  updated_at       TEXT NOT NULL,
  caller           TEXT NOT NULL DEFAULT '',
  worker_key       TEXT NOT NULL DEFAULT '',
  own_key          INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS tasks_sha ON tasks (clip_sha256);
CREATE TABLE IF NOT EXISTS events (
  seq     INTEGER PRIMARY KEY AUTOINCREMENT,
  at      TEXT NOT NULL,
  task_id TEXT,
  event   TEXT NOT NULL,
  attrs   TEXT NOT NULL
);
"""


def now_utc() -> datetime:
    return datetime.now(UTC)


def iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


@dataclass(frozen=True)
class TaskRow:
    id: str
    description: str
    code: str
    capture_token: str
    created_at: str
    expires_at: str
    status: str
    clip_path: str | None
    clip_sha256: str | None
    clip_received_at: str | None
    duration_s: float | None
    verdict: str | None
    reason_code: str | None
    reason: str | None
    evidence_s: float | None
    observed: str | None
    checks: list[dict[str, Any]]
    reads: list[dict[str, Any]]
    usage: dict[str, Any]
    mode: str
    updated_at: str
    own_key: bool  # checked on the caller's own OpenAI key; the key itself lives in memory only, never here


@dataclass(frozen=True)
class WorkerTask:
    """One task under a worker key: only what the track record needs."""

    id: str
    created_at: str
    expires_at: str
    status: str
    verdict: str | None
    reason_code: str | None
    evidence_s: float | None


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA busy_timeout=5000")
        self._db.executescript(SCHEMA)
        columns = {r["name"] for r in self._db.execute("PRAGMA table_info(tasks)")}
        if "caller" not in columns:  # a database from before 17 Dec
            self._db.execute("ALTER TABLE tasks ADD COLUMN caller TEXT NOT NULL DEFAULT ''")
        if "worker_key" not in columns:  # a database from before the track record (17 Dec, night)
            self._db.execute("ALTER TABLE tasks ADD COLUMN worker_key TEXT NOT NULL DEFAULT ''")
        if "own_key" not in columns:  # a database from before callers could send their own key (18 Dec): a flag, never the key
            self._db.execute("ALTER TABLE tasks ADD COLUMN own_key INTEGER NOT NULL DEFAULT 0")
        self._db.execute("CREATE INDEX IF NOT EXISTS tasks_caller ON tasks (caller, status)")
        self._db.execute("CREATE INDEX IF NOT EXISTS tasks_worker ON tasks (worker_key, created_at)")
        self._lock = asyncio.Lock()

    async def _run(self, sql: str, args: tuple[Any, ...] = ()) -> sqlite3.Cursor:
        async with self._lock:
            return await asyncio.to_thread(self._db.execute, sql, args)

    async def create(
        self,
        *,
        id: str,
        description: str,
        code: str,
        capture_token: str,
        expires_at: str,
        mode: str,
        caller: str = "",
        worker_key: str = "",
        own_key: bool = False,
    ) -> None:
        at = iso(now_utc())
        await self._run(
            "INSERT INTO tasks (id, description, code, capture_token, created_at, expires_at, status, mode, updated_at, caller,"
            " worker_key, own_key) VALUES (?, ?, ?, ?, ?, ?, 'awaiting_clip', ?, ?, ?, ?, ?)",
            (id, description, code, capture_token, at, expires_at, mode, at, caller, worker_key, int(own_key)),
        )

    async def by_worker(self, worker_key: str) -> list[WorkerTask]:
        """Every task under this worker key, newest first. The empty key (tasks with no worker) is nobody's record."""
        if not worker_key:
            return []
        cur = await self._run(
            "SELECT id, created_at, expires_at, status, verdict, reason_code, evidence_s FROM tasks"
            " WHERE worker_key = ? ORDER BY created_at DESC, rowid DESC",
            (worker_key,),
        )
        return [WorkerTask(**dict(r)) for r in cur.fetchall()]

    async def open_by(self, caller: str) -> int:
        """How many open tasks (still holding a code) this caller has."""
        cur = await self._run(
            "SELECT COUNT(*) AS n FROM tasks WHERE caller = ? AND (status = 'checking' OR (status = 'awaiting_clip' AND expires_at > ?))",
            (caller, iso(now_utc())),
        )
        return int(cur.fetchone()["n"])

    async def get(self, task_id: str) -> TaskRow | None:
        cur = await self._run("SELECT * FROM tasks WHERE id = ?", (task_id,))
        row = cur.fetchone()
        return _row(row) if row else None

    async def attach_clip(self, task_id: str, *, clip_path: str, sha256: str, duration_s: float, received_at: str) -> bool:
        """awaiting_clip -> checking. False when the task already has a clip (one clip per task)."""
        cur = await self._run(
            "UPDATE tasks SET status = 'checking', clip_path = ?, clip_sha256 = ?, duration_s = ?, clip_received_at = ?,"
            " updated_at = ? WHERE id = ? AND status = 'awaiting_clip' AND clip_path IS NULL",
            (clip_path, sha256, duration_s, received_at, iso(now_utc()), task_id),
        )
        return cur.rowcount == 1

    async def finish(
        self,
        task_id: str,
        *,
        verdict: str,
        reason_code: str | None,
        reason: str,
        evidence_s: float | None,
        observed: str | None,
        checks: list[dict[str, Any]],
        reads: list[dict[str, Any]],
        usage: dict[str, Any],
    ) -> bool:
        """checking -> done. False when the task is not being checked (a verdict is written once)."""
        cur = await self._run(
            "UPDATE tasks SET status = 'done', verdict = ?, reason_code = ?, reason = ?, evidence_s = ?, observed = ?,"
            " checks_json = ?, reads_json = ?, usage_json = ?, updated_at = ? WHERE id = ? AND status = 'checking'",
            (
                verdict,
                reason_code,
                reason,
                evidence_s,
                observed,
                json.dumps(checks),
                json.dumps(reads),
                json.dumps(usage),
                iso(now_utc()),
                task_id,
            ),
        )
        return cur.rowcount == 1

    async def stuck(self, older_than_s: float = 0) -> list[str]:
        """Tasks in 'checking' (since a restart, or longer than older_than_s): a check runs in memory only."""
        cutoff = iso(datetime.fromtimestamp(now_utc().timestamp() - older_than_s, UTC))
        cur = await self._run("SELECT id FROM tasks WHERE status = 'checking' AND updated_at <= ? ORDER BY created_at", (cutoff,))
        return [r["id"] for r in cur.fetchall()]

    async def open_codes(self) -> set[str]:
        """Codes held by tasks still open (no clip yet and inside their window, or being checked)."""
        cur = await self._run(
            "SELECT code FROM tasks WHERE status = 'checking' OR (status = 'awaiting_clip' AND expires_at > ?)", (iso(now_utc()),)
        )
        return {r["code"] for r in cur.fetchall()}

    async def recent_codes(self, hours: float = 24) -> set[str]:
        """Codes handed out in the last `hours`, whatever became of their tasks: a finished task's code rests."""
        since = iso(datetime.fromtimestamp(now_utc().timestamp() - hours * 3600, UTC))
        cur = await self._run("SELECT DISTINCT code FROM tasks WHERE created_at >= ?", (since,))
        return {r["code"] for r in cur.fetchall()}

    async def clip_with_sha(self, sha256: str) -> str | None:
        """The task that already holds a clip with these exact bytes, if any."""
        cur = await self._run("SELECT id FROM tasks WHERE clip_sha256 = ? ORDER BY clip_received_at LIMIT 1", (sha256,))
        row = cur.fetchone()
        return str(row["id"]) if row else None

    async def house_clips_today(self) -> int:
        """Clips received since midnight UTC for tasks on the house key: the daily cap counts these, not own-key ones."""
        cur = await self._run(
            "SELECT COUNT(*) AS n FROM tasks WHERE clip_received_at >= ? AND own_key = 0",
            (now_utc().strftime("%Y-%m-%dT00:00:00Z"),),
        )
        return int(cur.fetchone()["n"])

    async def recent_done(self, limit: int = 12) -> list[TaskRow]:
        cur = await self._run("SELECT * FROM tasks WHERE status = 'done' ORDER BY updated_at DESC LIMIT ?", (limit,))
        return [_row(r) for r in cur.fetchall()]

    async def counts(self) -> dict[str, int]:
        cur = await self._run("SELECT COALESCE(verdict, status) AS k, COUNT(*) AS n FROM tasks GROUP BY k")
        return {r["k"]: r["n"] for r in cur.fetchall()}

    async def event(self, event: str, task_id: str | None, attrs: dict[str, Any]) -> None:
        await self._run(
            "INSERT INTO events (at, task_id, event, attrs) VALUES (?, ?, ?, ?)",
            (iso(now_utc()), task_id, event, json.dumps(attrs, default=str)),
        )

    def close(self) -> None:
        self._db.close()


def _row(r: sqlite3.Row) -> TaskRow:
    return TaskRow(
        id=r["id"],
        description=r["description"],
        code=r["code"],
        capture_token=r["capture_token"],
        created_at=r["created_at"],
        expires_at=r["expires_at"],
        status=r["status"],
        clip_path=r["clip_path"],
        clip_sha256=r["clip_sha256"],
        clip_received_at=r["clip_received_at"],
        duration_s=r["duration_s"],
        verdict=r["verdict"],
        reason_code=r["reason_code"],
        reason=r["reason"],
        evidence_s=r["evidence_s"],
        observed=r["observed"],
        checks=json.loads(r["checks_json"] or "[]"),
        reads=json.loads(r["reads_json"] or "[]"),
        usage=json.loads(r["usage_json"] or "{}"),
        mode=r["mode"],
        updated_at=r["updated_at"],
        own_key=bool(r["own_key"]),
    )
