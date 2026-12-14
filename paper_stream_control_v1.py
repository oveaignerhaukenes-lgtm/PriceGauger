"""Durable opt-in switches for isolated PAPER producers, never LIVE inputs."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hmac import compare_digest
import logging
import os
from pathlib import Path
import threading
import time

from database import connect

LOGGER = logging.getLogger(__name__)
TABLE = "pg_paper_stream_controls_v1"

@dataclass(frozen=True)
class PaperStream:
    key: str
    name: str
    description: str
    environment_opt_in: str | None = None


PAPER_STREAMS = (
    PaperStream("series", "Historiske strategigrafer", "Automatisk oppdatering av forskningsserier fra lagrede markedsbarer"),
    PaperStream("v3sim", "V3 · SIM", "Bakgrunnssimulering på eksisterende ferdiglukkede 1m-barer"),
    PaperStream("lab", "Live-Sim Lab · standard", "Markedsbarer, makrokalender og PAPER-rapporter"),
    PaperStream("hyper", "Hyper / Chase", "Sekundjobber som leser lagrede bud-/tilbudskurser"),
    PaperStream("mirror", "Mirror / filterpar", "Simulering og sammenligning basert på lagrede LIVE-spor"),
    PaperStream("audit", "Mirror-revisjon · Lab", "Periodisk lesing av revisjonsspor", "PRICEGAUGER_MIRROR_AUDIT_ENABLED"),
    PaperStream("ai_technical", "AI · teknisk PAPER", "Tekniske PAPER-vurderinger", "PRICEGAUGER_LAB_AI_TECH_ENABLED"),
    PaperStream("ai_context", "AI · PAPER med kontekst", "PAPER-vurdering av kontekstpar", "PRICEGAUGER_LAB_AI_PAIRS_ENABLED"),
)
_KEYS = frozenset(stream.key for stream in PAPER_STREAMS)
_TRUE = frozenset(("1", "yes", "on", "true"))


def environment_enabled(key: str) -> bool:
    stream = next(item for item in PAPER_STREAMS if item.key == key)
    return stream.environment_opt_in is None or (
        os.getenv(stream.environment_opt_in, "").strip().lower() in _TRUE
    )


def default_enabled(key: str) -> bool:
    # Keep existing behavior on deploy; operators can opt the worker into a
    # default-OFF profile, whether or not any overrides already exist.
    return environment_enabled(key) and os.getenv(
        "PRICEGAUGER_PAPER_DEFAULT_OFF", ""
    ).strip().lower() not in _TRUE


def _ensure_schema(db_path: str | Path) -> None:
    with connect(db_path) as db:
        db.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE} (
            stream TEXT PRIMARY KEY,
            enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
            changed_at TEXT NOT NULL
        )""")


def _read(db_path: str | Path) -> dict[str, tuple[bool, str]]:
    with connect(db_path) as db:
        rows = db.execute(f"SELECT stream, enabled, changed_at FROM {TABLE}").fetchall()
    return {
        row["stream"]: (bool(row["enabled"]), row["changed_at"])
        for row in rows
        if row["stream"] in _KEYS
    }


def load_paper_stream_overrides(db_path: str | Path = "pricegauger.db") -> dict[str, tuple[bool, str]]:
    # Views must not issue DDL. Startup or an authorized save initializes it.
    return _read(db_path)


def authorized_operator(candidate: str) -> bool:
    secret = os.getenv("PRICEGAUGER_STREAM_CONTROL_TOKEN", "")
    return len(secret) >= 32 and compare_digest(candidate.encode("utf-8"), secret.encode("utf-8"))


def save_paper_stream_override(key: str, enabled: bool, *, token: str,
                               db_path: str | Path = "pricegauger.db") -> None:
    if not authorized_operator(token):
        raise PermissionError("Stream operator authentication required")
    if key not in _KEYS or type(enabled) is not bool:
        raise ValueError("Unknown PAPER producer or invalid value")
    _ensure_schema(db_path)
    with connect(db_path) as db:
        db.execute(f"""INSERT INTO {TABLE} (stream, enabled, changed_at)
            VALUES (?, ?, ?) ON CONFLICT (stream) DO UPDATE SET
            enabled=excluded.enabled, changed_at=excluded.changed_at""",
            (key, int(enabled), datetime.now(timezone.utc).isoformat()),
        )


class PaperStreamGate:
    """One shared, bounded DB poll per worker, not per loop or instrument.

    A failed config read pauses optional work until the next successful read.
    Status rows are policy only; no trade/account state is read or changed.
    """
    def __init__(self, db_path: str | Path, *, poll_seconds: float = 15,
                 clock=time.monotonic):
        self._db_path = db_path
        self._interval = max(5.0, float(poll_seconds))
        self._clock = clock
        self._lock = threading.Lock()
        self._initializer_ok = False
        self._next = float("-inf")
        self._effective: dict[str, bool] = {}

    def __call__(self, key: str) -> bool:
        if key not in _KEYS:
            raise ValueError("Only isolated PAPER producers can use this gate")
        with self._lock:
            now = self._clock()
            if now >= self._next:
                self._next = now + self._interval
                try:
                    if not self._initializer_ok:
                        _ensure_schema(self._db_path)
                        self._initializer_ok = True
                    saved = _read(self._db_path)
                except Exception as exc:
                    self._initializer_ok = False
                    LOGGER.warning("PAPER control read failed; optional work paused: %s", type(exc).__name__)
                    self._effective = {}
                else:
                    effective = {
                        item.key: environment_enabled(item.key)
                        and saved.get(item.key, (default_enabled(item.key), ""))[0]
                        for item in PAPER_STREAMS
                    }
                    if effective != self._effective:
                        LOGGER.info("PAPER control applied: %s", effective)
                    self._effective = effective
            return self._effective.get(key, False)
