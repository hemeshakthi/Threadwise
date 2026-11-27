import contextvars
import json
import logging
import random
import sqlite3
import threading
import time
from collections import OrderedDict, deque
from datetime import datetime, timezone
from typing import Any, Callable, TypeVar
from src.backend.config import settings
from src.backend.database import get_db
from src.backend.security import redact_secrets

T = TypeVar("T")

correlation_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("correlation_id", default="-")

_logger = logging.getLogger("project_memory.observability")
if not _logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(message)s"))
    _logger.addHandler(_handler)
    _logger.setLevel(getattr(logging, (settings.LOG_LEVEL or "INFO").upper(), logging.INFO))
    _logger.propagate = False


class ResilientServiceError(Exception):
    """Typed operational error preserving standardized error codes and retryability metadata."""

    def __init__(self, error_code: str, message: str, *, retryable: bool = False, status_code: int = 500):
        super().__init__(redact_secrets(message))
        self.error_code = error_code
        self.message = redact_secrets(message)
        self.retryable = retryable
        self.status_code = status_code


class Observability:
    """Thread-safe structured metrics, redacted logging, and stage timing tracker."""

    def __init__(self):
        self._lock = threading.Lock()
        self.counters: dict[str, int] = {
            "ingestion_count": 0,
            "ingestion_failures": 0,
            "query_count": 0,
            "extraction_count": 0,
            "abstention_count": 0,
            "provider_failures": 0,
            "provider_retries": 0,
            "citation_validation_failures": 0,
            "cache_hits": 0,
            "cache_misses": 0,
            "rate_limited_count": 0,
        }
        self._timings: dict[str, deque[float]] = {}

    def incr(self, name: str, delta: int = 1) -> None:
        with self._lock:
            self.counters[name] = self.counters.get(name, 0) + delta

    def record_timing(self, stage: str, elapsed_ms: float) -> None:
        with self._lock:
            buf = self._timings.setdefault(stage, deque(maxlen=500))
            buf.append(round(float(elapsed_ms), 3))

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            stage_stats: dict[str, dict[str, float | int]] = {}
            for stage, buf in self._timings.items():
                if not buf:
                    continue
                vals = sorted(buf)
                n = len(vals)
                p50 = vals[min(n - 1, int(0.50 * (n - 1)))]
                p95 = vals[min(n - 1, int(0.95 * (n - 1)))]
                stage_stats[stage] = {
                    "count": n,
                    "p50_ms": p50,
                    "p95_ms": p95,
                    "max_ms": vals[-1],
                }
            return {
                "counters": dict(self.counters),
                "stage_timings_ms": stage_stats,
            }

    def reset(self) -> None:
        with self._lock:
            for k in list(self.counters.keys()):
                self.counters[k] = 0
            self._timings.clear()

    def log_event(
        self,
        event: str,
        *,
        level: str = "INFO",
        workspace_id: str | None = None,
        source_id: str | None = None,
        status: str | None = None,
        timings_ms: dict[str, float] | None = None,
        meta: dict[str, Any] | None = None,
    ) -> None:
        """
        Emits a redacted structured log entry containing ONLY IDs, counts, and timings.
        Private message bodies and secret strings are stripped or omitted by policy.
        """
        safe_meta: dict[str, Any] = {}
        for k, v in (meta or {}).items():
            # Never emit fields likely to contain raw user text or secrets
            if k.lower() in {"content", "excerpt", "raw_text", "message_text", "body", "api_key", "token", "secret"}:
                safe_meta[k] = "[OMITTED_PRIVATE_TEXT]"
            elif isinstance(v, str):
                safe_meta[k] = redact_secrets(v)[:240]
            else:
                safe_meta[k] = v

        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": level.upper(),
            "correlation_id": correlation_id_ctx.get(),
            "event": event,
            "workspace_id": workspace_id,
            "source_id": source_id,
            "status": status,
            "timings_ms": timings_ms or {},
            "meta": safe_meta,
        }
        line = redact_secrets(json.dumps(record, ensure_ascii=False))
        log_fn = getattr(_logger, level.lower(), _logger.info)
        log_fn(line)


telemetry = Observability()


class WorkspaceVersionCache:
    """
    SQLite-versioned derived result cache keyed by
    (workspace_id, workspace_data_version, namespace, normalized_key, config_hash).
    Invalidation bumps workspace_cache_state.data_version atomically in SQLite so no
    stale derived response or stale dense matrix is ever returned across writes/deletes.
    """

    def __init__(self, max_entries: int = 512):
        self._lock = threading.Lock()
        self._max_entries = max_entries
        self._store: OrderedDict[tuple[str, int, str, str, str], Any] = OrderedDict()

    @staticmethod
    def get_data_version(workspace_id: str) -> int:
        with get_db() as conn:
            row = conn.execute(
                "SELECT data_version FROM workspace_cache_state WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchone()
            return int(row[0]) if row else 1

    def invalidate_workspace(self, workspace_id: str) -> int:
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            # Verify workspace still exists before upserting version counter
            ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
            new_ver = 1
            if ws:
                conn.execute(
                    """
                    INSERT INTO workspace_cache_state (workspace_id, data_version, updated_at)
                    VALUES (?, 2, ?)
                    ON CONFLICT(workspace_id) DO UPDATE SET
                        data_version = workspace_cache_state.data_version + 1,
                        updated_at = excluded.updated_at
                    """,
                    (workspace_id, now),
                )
                row = conn.execute(
                    "SELECT data_version FROM workspace_cache_state WHERE workspace_id = ?",
                    (workspace_id,),
                ).fetchone()
                if row:
                    new_ver = int(row[0])

        with self._lock:
            victim_keys = [k for k in self._store if k[0] == workspace_id]
            for k in victim_keys:
                self._store.pop(k, None)
        return new_ver

    def get(
        self,
        workspace_id: str,
        namespace: str,
        normalized_key: str,
        config_hash: str,
    ) -> tuple[Any | None, int, bool]:
        ver = self.get_data_version(workspace_id)
        key = (workspace_id, ver, namespace, normalized_key, config_hash)
        with self._lock:
            if key in self._store:
                self._store.move_to_end(key)
                telemetry.incr("cache_hits")
                return self._store[key], ver, True
        telemetry.incr("cache_misses")
        return None, ver, False

    def put(
        self,
        workspace_id: str,
        data_version: int,
        namespace: str,
        normalized_key: str,
        config_hash: str,
        value: Any,
    ) -> None:
        key = (workspace_id, data_version, namespace, normalized_key, config_hash)
        with self._lock:
            self._store[key] = value
            self._store.move_to_end(key)
            while len(self._store) > self._max_entries:
                self._store.popitem(last=False)

    def clear_all(self) -> None:
        with self._lock:
            self._store.clear()

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {"entries": len(self._store), "max_entries": self._max_entries}


workspace_cache = WorkspaceVersionCache()


def _is_transient_exception(exc: Exception) -> tuple[bool, str]:
    """Classifies exception into (retryable, standardized_error_code)."""
    if isinstance(exc, ResilientServiceError):
        return exc.retryable, exc.error_code
    if isinstance(exc, sqlite3.OperationalError):
        msg = str(exc).lower()
        if "locked" in msg or "busy" in msg:
            return True, "DB_ERROR"
        return False, "DB_ERROR"
    if isinstance(exc, TimeoutError):
        return True, "PROVIDER_TIMEOUT"
    exc_name = type(exc).__name__.lower()
    if "timeout" in exc_name:
        return True, "PROVIDER_TIMEOUT"
    status_code = getattr(getattr(exc, "response", None), "status_code", None)
    if status_code == 429:
        return True, "PROVIDER_RATE_LIMIT"
    if status_code in (502, 503, 504):
        return True, "PROVIDER_TIMEOUT"
    if status_code in (400, 401, 403, 404, 422):
        return False, f"HTTP_{status_code}"
    return False, "PROVIDER_ERROR"


def retry_transient(
    fn: Callable[[], T],
    *,
    idempotency_key: str | None = None,
    max_attempts: int | None = None,
    base_delay: float = 0.15,
    jitter: bool = True,
) -> T:
    """
    Executes fn with bounded exponential backoff ONLY on transient failures
    (timeouts, HTTP 429/502/503/504, SQLite lock). Non-transient errors fail immediately.
    """
    attempts = max(1, max_attempts or settings.PROVIDER_MAX_RETRIES)
    last_exc: Exception | None = None
    last_code = "PROVIDER_ERROR"

    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            retryable, err_code = _is_transient_exception(exc)
            last_code = err_code
            telemetry.incr("provider_failures")
            if not retryable or attempt >= attempts:
                telemetry.log_event(
                    "transient_call_failed",
                    level="WARNING",
                    status=err_code,
                    meta={
                        "idempotency_key": idempotency_key,
                        "attempt": attempt,
                        "retryable": retryable,
                        "error": redact_secrets(str(exc)),
                    },
                )
                raise ResilientServiceError(err_code, str(exc), retryable=retryable, status_code=503 if retryable else 500) from exc

            telemetry.incr("provider_retries")
            delay = base_delay * (2 ** (attempt - 1))
            if jitter:
                delay = delay * random.uniform(0.75, 1.25)
            time.sleep(min(delay, 2.0))

    raise ResilientServiceError(last_code, str(last_exc or "Unknown transient error"), retryable=True, status_code=503)
