"""The engine: create a task, take its one clip, run the check, and build the one view every surface shows.

Decision hidden here: the order of a task's life and what an agent is told to do next at each step. The MCP tools,
the capture page and the evidence page all read VerdictView from view(); none builds its own.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
import shutil
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any, Final, Literal, Protocol

from temoin import codes, media
from temoin.config import Settings
from temoin.contracts import (
    CreateTaskArgs,
    Mode,
    Outcome,
    Read,
    ReasonCode,
    RecordEntry,
    TaskCreated,
    TrackRecord,
    VerdictView,
)
from temoin.log import emit
from temoin.store import Store, TaskRow, WorkerTask, iso, now_utc, parse_iso
from temoin.verdict import Decision, Observation, decide, refuse


@dataclass(frozen=True)
class CheckResult:
    observation: Observation | None
    reads: list[Read]
    usage: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


class Checker(Protocol):
    """Looks at a clip and reports what it saw and heard. It is never told the task's code."""

    mode: Mode

    async def check(self, clip: Path, meta: media.Meta, description: str) -> CheckResult: ...


UploadRefusal = Literal["not_found", "expired", "has_clip", "too_large", "unreadable", "too_long", "busy", "crowded"]
UPLOAD_TEXT: dict[UploadRefusal, str] = {
    "not_found": "No such task, or the link is not this task's.",
    "expired": "This task's window has closed. Ask for a new link.",
    "has_clip": "This task already has its clip. A new take needs a new task.",
    "too_large": "The clip is too large.",
    "unreadable": "The file could not be read as a video.",
    "too_long": "The clip is too long. Film just the code and the action.",
    "busy": "Témoin has reached today's limit of checks. Please try again tomorrow.",
    "crowded": "Témoin is receiving many clips right now. Send it again in a minute; the link still works.",
}
RECENT: Final = 10  # tasks a track record lists one by one
ENCODES_AT_ONCE: Final = 2  # ffmpeg is CPU-bound; more at once only slows each down
UPLOADS_AT_ONCE: Final = 8  # bodies being received at once, all tasks together: bounds the disk a burst can fill
CHECKS_AT_ONCE: Final = 4  # live checks in flight; the rest wait their turn inside their own deadline
KEY_LOST: Final = "your key was not kept across a restart; create a new task"


class Busy(Exception):
    """Every code is taken by an open task (512 open at once): refuse the new task rather than reuse a code."""


class TooManyOpen(Exception):
    """This caller already holds `open_per_caller` open tasks."""


class DailyCapReached(Exception):
    """Today's checks on the house key are used up; a caller who sends their own key is not held by the cap."""


def _expired(row: TaskRow | WorkerTask) -> bool:
    return row.status == "awaiting_clip" and now_utc() >= parse_iso(row.expires_at)


def worker_key(worker: str) -> str:
    """The key a worker's record is kept under. The id itself is never stored or logged: holding it is the only way in."""
    return hashlib.sha256(worker.encode()).hexdigest()[:32]


def _outcome(row: WorkerTask) -> Outcome:
    if row.status == "done":
        return "confirmed" if row.verdict == "confirmed" else "unverified"  # only a written confirm counts as one
    if row.status == "checking":
        return "checking"
    return "expired" if _expired(row) else "open"


def _error_name(e: BaseException) -> str:
    """An error's type and HTTP status only: provider messages can quote part of a key, so they never reach a log."""
    status = getattr(e, "status_code", None)
    return f"{type(e).__name__}{f' {status}' if status else ''}"


class Temoin:
    def __init__(
        self, cfg: Settings, store: Store, checker: Checker | None, own_checker: Callable[[str], Checker] | None = None
    ) -> None:
        self.cfg = cfg
        self.store = store
        self.checker = checker  # the house key's checker
        self.own_checker = own_checker  # builds a checker on a caller's own key
        # task_id -> the caller's own OpenAI key. Memory only: never written to SQLite, an event, a log or an answer. A
        # key leaves when its check starts (the check holds it until it ends), when the task ends, or by sweep().
        self._keys: dict[str, str] = {}
        self.clips = cfg.data_dir / "clips"
        self.clips.mkdir(parents=True, exist_ok=True)
        self._running: set[asyncio.Task[Any]] = set()
        self._receiving: set[str] = set()  # one process (decision 2026-12-17): an upload claims its task here first
        self._encode = asyncio.Semaphore(ENCODES_AT_ONCE)
        self._check = asyncio.Semaphore(CHECKS_AT_ONCE)
        # Count-then-write steps run one at a time, so callers racing in at once cannot all pass a cap (Codex, 18 Dec)
        self._create = asyncio.Lock()  # the open-task cap, the code draw and the insert
        self._admit = asyncio.Lock()  # the daily cap and attaching the clip

    @property
    def mode(self) -> Mode:
        return self.checker.mode if self.checker else "live"

    # -- tasks -------------------------------------------------------------------------------------------------------

    async def create_task(self, args: CreateTaskArgs, *, caller: str = "", key: str | None = None) -> TaskCreated:
        """key: the caller's own OpenAI key, shape-checked at the edge. Without one, the task is checked on the house key."""
        async with self._create:
            return await self._create_task(args, caller=caller, key=key)

    async def _create_task(self, args: CreateTaskArgs, *, caller: str, key: str | None) -> TaskCreated:
        if key is None and await self.store.house_clips_today() >= self.cfg.daily_checks:
            raise DailyCapReached
        if caller and await self.store.open_by(caller) >= self.cfg.open_per_caller:
            raise TooManyOpen
        task_id = "t_" + secrets.token_urlsafe(9)
        token = secrets.token_urlsafe(12)
        # Never a code an open task holds; and no code handed out in the last day while any other is left, so a
        # re-filmed old take does not carry a code a new task drew again.
        open_codes = await self.store.open_codes()
        code = codes.new_code(open_codes | await self.store.recent_codes()) or codes.new_code(open_codes)
        if code is None:
            raise Busy
        wkey = worker_key(args.worker) if args.worker else ""
        before = await self._record(wkey) if wkey else None  # the record as it stood before this task
        expires = now_utc() + timedelta(minutes=args.window_minutes)
        await self.store.create(
            id=task_id,
            description=args.description.strip(),
            code=code,
            capture_token=token,
            expires_at=iso(expires),
            mode=self.mode,
            caller=caller,
            worker_key=wkey,
            own_key=key is not None,
        )
        if key is not None:
            self._keys[task_id] = key
        attrs = {"window_minutes": args.window_minutes, "worker": bool(wkey), "own_key": key is not None}
        await self.store.event("task.created", task_id, attrs)
        emit("task.created", {"task_id": task_id, **attrs})
        return TaskCreated(
            task_id=task_id,
            code=code,
            capture_url=f"{self.cfg.public_url}/c/{task_id}?k={token}",
            expires_at=iso(expires),
            say=f"Film the task in one take and say “{code}” on camera before doing it.",
            track_record=before,
            own_key=key is not None,
        )

    async def track_record(self, worker: str) -> TrackRecord:
        """What became of every task created under this worker id. A worker with no tasks has a record of zeros."""
        return await self._record(worker_key(worker))

    async def _record(self, key: str) -> TrackRecord:
        rows = await self.store.by_worker(key)
        entries = [self._entry(r) for r in rows]
        counts = Counter(e.outcome for e in entries)
        reasons = Counter(e.reason_code for e in entries if e.outcome == "unverified" and e.reason_code)
        return TrackRecord(
            tasks=len(entries),
            confirmed=counts["confirmed"],
            unverified=counts["unverified"],
            expired=counts["expired"],
            open=counts["open"] + counts["checking"],
            reasons=dict(reasons.most_common()),
            first_seen=rows[-1].created_at if rows else None,
            last_seen=rows[0].created_at if rows else None,
            recent=entries[:RECENT],
        )

    def _entry(self, row: WorkerTask) -> RecordEntry:
        outcome = _outcome(row)
        return RecordEntry(
            task_id=row.id,
            created_at=row.created_at,
            outcome=outcome,
            reason_code=row.reason_code if outcome == "unverified" else None,
            evidence_s=row.evidence_s,
            page_url=self.page_url(row.id),
        )

    async def token_ok(self, task_id: str, token: str) -> TaskRow | None:
        row = await self.store.get(task_id)
        if row is None or not secrets.compare_digest(row.capture_token.encode(), token.encode()):
            return None
        return row

    async def may_upload(self, task_id: str, token: str, *, claimed: bool = False) -> UploadRefusal | None:
        """The checks that need no bytes: run before an upload is read at all. claimed: this upload holds the task."""
        row = await self.token_ok(task_id, token)
        if row is None:
            return "not_found"
        if row.status != "awaiting_clip" or row.clip_path or (task_id in self._receiving and not claimed):
            return "has_clip"
        if _expired(row):
            return "expired"
        if not row.own_key and await self.store.house_clips_today() >= self.cfg.daily_checks:
            return "busy"
        return None

    # -- the clip ----------------------------------------------------------------------------------------------------

    async def begin_upload(self, task_id: str, token: str) -> UploadRefusal | None:
        """Claim the task before any byte is read: one upload per task, and at most UPLOADS_AT_ONCE in all.
        Pair every None with end_upload()."""
        refused = await self.may_upload(task_id, token)
        if refused:
            return refused
        if task_id in self._receiving:  # checked and claimed with no await between
            return "has_clip"
        if len(self._receiving) >= UPLOADS_AT_ONCE:
            return "crowded"
        self._receiving.add(task_id)
        return None

    def end_upload(self, task_id: str) -> None:
        self._receiving.discard(task_id)

    async def receive_clip(self, task_id: str, token: str, upload: Path, *, claimed: bool = False) -> UploadRefusal | None:
        """Normalise and attach the task's one clip, then start the check. None means accepted.
        claimed: the caller already holds the task through begin_upload()."""
        refused = await self.may_upload(task_id, token, claimed=claimed)
        if refused:
            return refused
        if upload.stat().st_size > self.cfg.max_clip_mb * 1024 * 1024:
            return "too_large"
        if claimed:
            return await self._receive(task_id, upload)
        if task_id in self._receiving:  # checked and claimed with no await between: one upload per task at a time
            return "has_clip"
        self._receiving.add(task_id)  # claimed: a second upload for this task is refused until this one ends
        try:
            return await self._receive(task_id, upload)
        finally:
            self._receiving.discard(task_id)

    async def _receive(self, task_id: str, upload: Path) -> UploadRefusal | None:
        received = iso(now_utc())
        sha = await asyncio.to_thread(_sha256, upload)
        dst = self.clips / f"{task_id}-{secrets.token_hex(4)}.mp4"  # each upload its own file: nothing is overwritten
        try:
            async with self._encode:
                raw = await media.probe(upload)
                if raw.duration_s > self.cfg.max_clip_s + 0.5:
                    return "too_long"
                meta = await media.normalise(upload, dst, max_s=self.cfg.max_clip_s + 0.5)
                if meta.duration_s > self.cfg.max_clip_s + 1.0:
                    dst.unlink(missing_ok=True)
                    return "too_long"
                try:
                    measured: dict[str, Any] = await media.traces(dst, meta.duration_s, meta.has_audio)
                except media.MediaError:  # the traces only draw the evidence page; the check does not need them
                    measured = {}
        except media.MediaError as e:
            dst.unlink(missing_ok=True)
            emit("clip.unreadable", {"task_id": task_id, "error": str(e)[:120]})
            return "unreadable"
        reused = await self.store.clip_with_sha(sha)
        async with self._admit:  # the last look at today's cap and the attach, one upload at a time
            row = await self.store.get(task_id)
            if row is not None and not row.own_key and await self.store.house_clips_today() >= self.cfg.daily_checks:
                dst.unlink(missing_ok=True)
                return "busy"
            attached = await self.store.attach_clip(
                task_id, clip_path=str(dst), sha256=sha, duration_s=meta.duration_s, received_at=received
            )
        if not attached:
            dst.unlink(missing_ok=True)
            return "has_clip"
        await asyncio.to_thread(self.traces_path(task_id).write_text, json.dumps(measured))
        await self.store.event(
            "clip.received", task_id, {"bytes": upload.stat().st_size, "duration_s": meta.duration_s, "has_audio": meta.has_audio}
        )
        emit(
            "clip.received",
            {"task_id": task_id, "duration_s": meta.duration_s, "has_audio": meta.has_audio, "w": meta.width, "h": meta.height},
        )
        if reused and reused != task_id:  # the same bytes another task already sent: no model needed to say no
            await self._finish(task_id, refuse("reused_clip"), CheckResult(None, [], {"steps": 0}), 0.0)
            return None
        self.start_check(task_id)
        return None

    def start_check(self, task_id: str) -> None:
        job = asyncio.create_task(self.run_check(task_id), name=f"check:{task_id}")
        self._running.add(job)
        job.add_done_callback(self._running.discard)

    async def run_check(self, task_id: str) -> Decision | None:
        """One check per clip. Any failure ends as `unverified` with check_failed: the agent holds payment."""
        key = self._keys.pop(task_id, None)  # out of the table now; this call holds it until the check ends
        row = await self.store.get(task_id)
        if row is None or row.status != "checking" or not row.clip_path:
            return None
        if row.own_key and key is None:  # the key lived in this process's memory only: never fall back to the house key
            lost = refuse("check_failed", f"{KEY_LOST.capitalize()}.")
            await self._finish(task_id, lost, CheckResult(None, [], {"steps": 0}, error=KEY_LOST), 0.0)
            return lost
        clip = Path(row.clip_path)
        loop = asyncio.get_running_loop()
        started = loop.time()
        meta = media.Meta(row.duration_s or 0, 0, 0, 0, True)
        result = CheckResult(None, [], error="check did not run")
        try:
            meta = await media.probe(clip)
            checker = self.checker
            if key is not None:
                checker = self.own_checker(key) if self.own_checker else None
            if checker is None:
                result = CheckResult(None, [], error="checker unavailable: no API key")
            else:
                async with self._check:
                    result = await asyncio.wait_for(checker.check(clip, meta, row.description), timeout=self.cfg.verify_timeout_s)
        except TimeoutError:
            result = CheckResult(None, [], error="timed out")
        except Exception as e:  # noqa: BLE001  the boundary: any failure becomes a refusal value, never a confirm
            result = CheckResult(None, [], error=_error_name(e))
        decision = decide(
            result.observation, code=row.code, reads=result.reads, duration_s=meta.duration_s, has_audio=meta.has_audio
        )
        await self._finish(task_id, decision, result, round(loop.time() - started, 1))
        return decision

    async def _finish(self, task_id: str, decision: Decision, result: CheckResult, seconds: float) -> None:
        self._keys.pop(task_id, None)  # every way a task ends comes through here
        usage = {**result.usage, "seconds": seconds, **({"error": result.error} if result.error else {})}
        await self.store.finish(
            task_id,
            verdict=decision.verdict,
            reason_code=decision.reason_code,
            reason=decision.reason,
            evidence_s=decision.evidence_s,
            observed=result.observation.observed if result.observation else None,
            checks=[c.model_dump() for c in decision.checks],
            reads=[r.model_dump() for r in result.reads],
            usage=usage,
        )
        await self.store.event("verdict", task_id, {"verdict": decision.verdict, "reason_code": decision.reason_code, **usage})
        emit(
            "verdict",
            {
                "task_id": task_id,
                "verdict": decision.verdict,
                "reason_code": decision.reason_code,
                "reads": len(result.reads),
                **usage,
            },
        )

    async def resume(self) -> None:
        """After a restart, re-run the checks the old process was in the middle of."""
        for task_id in await self.store.stuck():
            emit("check.resumed", {"task_id": task_id})
            self.start_check(task_id)

    async def sweep(self) -> None:
        """A check that outlived its deadline with nothing running for it ends as check_failed, never stays checking.
        A caller's key goes once its task is done or its window closed with no clip."""
        late = await self.store.stuck(older_than_s=self.cfg.verify_timeout_s + 120)
        running = {t.get_name() for t in self._running}
        for task_id in late:
            if f"check:{task_id}" not in running:
                emit("check.swept", {"task_id": task_id})
                await self._finish(task_id, refuse("check_failed"), CheckResult(None, [], error="swept"), 0.0)
        for task_id in list(self._keys):
            if task_id in self._receiving:  # a clip is arriving: its check takes the key
                continue
            row = await self.store.get(task_id)
            if row is None or row.status == "done" or _expired(row):
                self._keys.pop(task_id, None)

    async def drain(self) -> None:
        if self._running:
            await asyncio.gather(*self._running, return_exceptions=True)

    def traces_path(self, task_id: str) -> Path:
        return self.clips / f"{task_id}.traces.json"

    def traces(self, task_id: str) -> dict[str, Any] | None:
        """The measured motion and sound traces drawn on the evidence page (not part of the agents' contract)."""
        f = self.traces_path(task_id)
        try:
            data: dict[str, Any] = json.loads(f.read_text())
        except (OSError, ValueError):
            return None
        return data

    # -- the one view ------------------------------------------------------------------------------------------------

    async def wait_for(self, task_id: str, *, up_to_s: float = 20.0, every_s: float = 1.0) -> VerdictView | None:
        """The view once its status changes, or after up_to_s: one cheap read per second, safe under heavy polling."""
        first = await self.view(task_id)
        if first is None or first.status in ("done", "expired"):
            return first
        loop = asyncio.get_running_loop()
        deadline = loop.time() + up_to_s
        while loop.time() < deadline:
            await asyncio.sleep(every_s)
            now = await self.view(task_id)
            if now is None or now.status != first.status:
                return now
        return await self.view(task_id)

    async def view(self, task_id: str) -> VerdictView | None:
        row = await self.store.get(task_id)
        if row is None:
            return None
        return self.view_of(row)

    def page_url(self, task_id: str) -> str:
        """The task's evidence page."""
        return f"{self.cfg.public_url}/t/{task_id}"

    def view_of(self, row: TaskRow) -> VerdictView:
        page = self.page_url(row.id)
        status = "expired" if _expired(row) else row.status
        if status == "awaiting_clip":
            nxt = "Send the worker the capture_url. They film the task in one take and say the code on camera first. Then call get_verdict again."
        elif status == "checking":
            nxt = "Astra is watching and listening to the clip, usually under a minute. Call get_verdict again shortly."
        elif status == "expired":
            nxt = "The window closed with no clip. Hold payment; create a new task if the work is still wanted."
        elif row.verdict == "confirmed":
            nxt = f"The clip shows the task done. Release payment if your own rules agree; the evidence is at {row.evidence_s:.1f} s on {page}."
        else:
            nxt = "Hold payment. Call create_task again for a fresh code and ask the worker for a new take."
        reason_code: ReasonCode | None = row.reason_code  # type: ignore[assignment]  # written from the closed list only
        return VerdictView(
            task_id=row.id,
            description=row.description,
            status=status,  # type: ignore[arg-type]
            verdict=row.verdict,  # type: ignore[arg-type]
            evidence_s=row.evidence_s,
            reason_code=reason_code,
            reason=row.reason,
            observed=row.observed,
            checks=row.checks,  # type: ignore[arg-type]
            reads=row.reads,  # type: ignore[arg-type]
            duration_s=row.duration_s,
            page_url=page,
            next_step=nxt,
            mode=row.mode,  # type: ignore[arg-type]
        )


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def keep(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
