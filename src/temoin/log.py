"""One log path: emit(event, attrs) writes one JSON line to stdout. Never content, never a secret."""

from __future__ import annotations

import json
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


def emit(event: str, attrs: dict[str, Any] | None = None) -> None:
    line = {"at": datetime.now(UTC).isoformat(timespec="milliseconds"), "event": event, "request_id": request_id.get()}
    line.update(attrs or {})
    sys.stdout.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()
