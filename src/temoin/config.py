"""Settings, parsed once at boot. The only module that reads the environment, and the only reader of the API key.

Absent, empty and defaulted are three states: public_view() reports each setting's source, secrets by name only.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

VERSION: Final = "0.1.0"

# One allow-list of model ids. Astra is the only model that reads video and sound on one timeline here.
MODELS: Final = ("gpt-6.3-astra",)


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    public_url: str = "http://localhost:8080"
    also_hosts: tuple[str, ...] = ()  # other names this server answers to, e.g. the old Railway address
    data_dir: Path = Path("data")
    model: str = MODELS[0]
    fixture: bool = False
    max_clip_mb: int = 50
    max_clip_s: float = 30.0
    verify_timeout_s: float = 240.0
    max_reads: int = 10
    max_input_tokens: int = 200_000  # xhigh reads more: one tuning clip used 136k
    daily_checks: int = 20  # checks a day on the house key (0 = none); a caller who sends their own key is not counted
    open_per_caller: int = 50  # open tasks one address may hold at once; ChatGPT and Claude users share a few addresses
    reasoning: str = "xhigh"  # owner, 18 Dec: tune 13/14 at xhigh vs 12/14 at medium, both 0 false confirms; ~4x tokens
    openai_api_key: str | None = field(default=None, repr=False)
    commit: str | None = None
    sources: dict[str, str] = field(default_factory=dict, compare=False)

    @property
    def checker_ready(self) -> bool:
        return self.fixture or bool(self.openai_api_key)

    def public_view(self) -> dict[str, object]:
        return {
            "public_url": self.public_url,
            "also_hosts": list(self.also_hosts),
            "data_dir": str(self.data_dir),
            "model": self.model,
            "fixture": self.fixture,
            "max_clip_mb": self.max_clip_mb,
            "max_clip_s": self.max_clip_s,
            "verify_timeout_s": self.verify_timeout_s,
            "max_reads": self.max_reads,
            "reasoning": self.reasoning,
            "daily_checks": self.daily_checks,
            "open_per_caller": self.open_per_caller,
            "openai_api_key": "set" if self.openai_api_key else "absent",
            "commit": self.commit,
            "sources": self.sources,
        }


def _read(env: dict[str, str], name: str, sources: dict[str, str]) -> str | None:
    if name not in env:
        sources[name] = "default"
        return None
    if env[name].strip() == "":
        sources[name] = "empty (default used)"
        return None
    sources[name] = "env"
    return env[name].strip()


def _number(raw: str | None, name: str, default: float, low: float, high: float) -> float:
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError as e:
        raise ConfigError(f"{name} must be a number") from e
    if not low <= value <= high:
        raise ConfigError(f"{name} must be between {low} and {high}")
    return value


def _commit_file() -> str:
    """scripts/ship.sh writes the shipped commit here, since an uploaded deploy has no git metadata."""
    f = Path(__file__).resolve().parents[2] / "COMMIT"
    return f.read_text().strip() if f.is_file() else ""


def from_env(env: dict[str, str] | None = None) -> Settings:
    e = dict(os.environ if env is None else env)
    src: dict[str, str] = {}
    public_url = (_read(e, "TEMOIN_PUBLIC_URL", src) or "http://localhost:8080").rstrip("/")
    if not public_url.startswith(("http://", "https://")):
        raise ConfigError("TEMOIN_PUBLIC_URL must start with http:// or https://")
    model = _read(e, "TEMOIN_MODEL", src) or MODELS[0]
    if model not in MODELS:
        raise ConfigError(f"TEMOIN_MODEL must be one of: {', '.join(MODELS)}")
    reasoning = _read(e, "TEMOIN_REASONING", src) or "xhigh"
    if reasoning not in ("low", "medium", "high", "xhigh"):
        raise ConfigError("TEMOIN_REASONING must be low, medium, high or xhigh")
    fixture_raw = _read(e, "TEMOIN_FIXTURE", src)
    also = tuple(h.strip().lower() for h in (_read(e, "TEMOIN_ALSO_HOSTS", src) or "").split(",") if h.strip())
    if any("/" in h or ":" in h for h in also):
        raise ConfigError("TEMOIN_ALSO_HOSTS takes bare host names, comma-separated")
    return Settings(
        public_url=public_url,
        also_hosts=also,
        data_dir=Path(_read(e, "TEMOIN_DATA_DIR", src) or "data"),
        model=model,
        fixture=fixture_raw == "1",  # fixture only when asked for exactly; anything else is live
        max_clip_mb=int(_number(_read(e, "TEMOIN_MAX_CLIP_MB", src), "TEMOIN_MAX_CLIP_MB", 50, 1, 200)),
        max_clip_s=_number(_read(e, "TEMOIN_MAX_CLIP_S", src), "TEMOIN_MAX_CLIP_S", 30, 3, 120),
        verify_timeout_s=_number(_read(e, "TEMOIN_VERIFY_TIMEOUT_S", src), "TEMOIN_VERIFY_TIMEOUT_S", 240, 20, 900),
        max_reads=int(_number(_read(e, "TEMOIN_MAX_READS", src), "TEMOIN_MAX_READS", 10, 1, 40)),
        max_input_tokens=int(
            _number(_read(e, "TEMOIN_MAX_INPUT_TOKENS", src), "TEMOIN_MAX_INPUT_TOKENS", 200_000, 5_000, 1_000_000)
        ),
        reasoning=reasoning,
        daily_checks=int(_number(_read(e, "TEMOIN_DAILY_CHECKS", src), "TEMOIN_DAILY_CHECKS", 20, 0, 100_000)),
        open_per_caller=int(_number(_read(e, "TEMOIN_OPEN_PER_CALLER", src), "TEMOIN_OPEN_PER_CALLER", 50, 1, 10_000)),
        openai_api_key=_read(e, "OPENAI_API_KEY", src),
        commit=(e.get("RAILWAY_GIT_COMMIT_SHA") or _commit_file())[:7] or None,
        sources=src,
    )
