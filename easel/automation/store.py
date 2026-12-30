"""SQLite state for scheduled automation tasks, runs and scheduler heartbeat."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import json
import sqlite3
import time
import uuid
from pathlib import Path

from .schedule import next_run_at, validate_timing

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    prompt TEXT NOT NULL DEFAULT '',
    config TEXT NOT NULL DEFAULT '{}',
    timing TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    next_run_at TEXT,
    last_run_at TEXT,
    last_status TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    trigger TEXT NOT NULL DEFAULT 'scheduled',
    scheduled_for TEXT,
    status TEXT NOT NULL DEFAULT 'queued',
    created_at REAL NOT NULL,
    started_at REAL,
    ended_at REAL,
    pid INTEGER,
    timeout_seconds INTEGER NOT NULL DEFAULT 1800,
    result_path TEXT,
    log_tail TEXT NOT NULL DEFAULT '',
    error TEXT,
    UNIQUE(task_id, scheduled_for)
);
CREATE INDEX IF NOT EXISTS idx_runs_task ON runs(task_id, created_at);
CREATE INDEX IF NOT EXISTS idx_runs_status ON runs(status, created_at);
CREATE TABLE IF NOT EXISTS scheduler_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    heartbeat_at REAL,
    pid INTEGER
);
"""

DEFAULT_TIMEOUT = 1800
MIN_TIMEOUT = 60
MAX_TIMEOUT = 7200
RUN_STATUSES = ("queued", "running", "ok", "failed", "timeout", "cancelled")
MAX_LOG_TAIL = 12000


def _now_iso(moment: datetime | None = None) -> str:
    return (moment or datetime.now()).isoformat(timespec="seconds")


def _timeout_for(config: dict) -> int:
    raw = config.get("timeout_seconds") if isinstance(config, dict) else None
    try:
        value = int(raw) if raw not in (None, "") else DEFAULT_TIMEOUT
    except (TypeError, ValueError):
        value = DEFAULT_TIMEOUT
    return max(MIN_TIMEOUT, min(MAX_TIMEOUT, value))


def _task_row(row: sqlite3.Row) -> dict:
    data = dict(row)
    try:
        data["config"] = json.loads(data.get("config") or "{}")
    except ValueError:
        data["config"] = {}
    try:
        data["timing"] = json.loads(data.get("timing") or "{}")
    except ValueError:
        data["timing"] = {}
    data["enabled"] = bool(data.get("enabled"))
    return data


class AutomationStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    def _connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn

    @contextmanager
    def _connect(self):
        conn = self._connection()
        try:
            yield conn
        finally:
            conn.close()

    # ---- tasks ----

    def list_tasks(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM tasks ORDER BY created_at ASC").fetchall()
        return [_task_row(row) for row in rows]

    def get_task(self, task_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return _task_row(row) if row else None

    def create_task(self, *, name: str, kind: str, timing: dict, config: dict | None = None,
                    prompt: str = "", enabled: bool = True, now: datetime | None = None) -> dict:
        normalized = validate_timing(timing)
        moment = now or datetime.now()
        now_ts = time.time()
        task_id = uuid.uuid4().hex[:12]
        next_run = next_run_at(normalized, moment).isoformat(timespec="seconds") if enabled else None
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO tasks (id, name, kind, prompt, config, timing, enabled, created_at, updated_at, next_run_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (task_id, name, kind, prompt, json.dumps(config or {}, ensure_ascii=False),
                 json.dumps(normalized, ensure_ascii=False), 1 if enabled else 0,
                 now_ts, now_ts, next_run))
        task = self.get_task(task_id)
        assert task is not None
        return task

    def update_task(self, task_id: str, changes: dict, *, now: datetime | None = None) -> dict | None:
        existing = self.get_task(task_id)
        if existing is None:
            return None
        moment = now or datetime.now()
        name = changes.get("name", existing["name"])
        kind = changes.get("kind", existing["kind"])
        prompt = changes.get("prompt", existing["prompt"])
        config = changes.get("config", existing["config"])
        timing = existing["timing"]
        if "timing" in changes and changes["timing"] is not None:
            timing = validate_timing(changes["timing"])
        enabled = bool(changes.get("enabled", existing["enabled"]))
        recompute = ("timing" in changes) or (enabled != existing["enabled"])
        next_run = existing.get("next_run_at")
        if recompute:
            next_run = next_run_at(timing, moment).isoformat(timespec="seconds") if enabled else None
        elif not enabled:
            next_run = None
        with self._connect() as conn:
            conn.execute(
                "UPDATE tasks SET name = ?, kind = ?, prompt = ?, config = ?, timing = ?, enabled = ?, "
                "updated_at = ?, next_run_at = ? WHERE id = ?",
                (name, kind, prompt, json.dumps(config or {}, ensure_ascii=False),
                 json.dumps(timing, ensure_ascii=False), 1 if enabled else 0,
                 time.time(), next_run, task_id))
        return self.get_task(task_id)

    def delete_task(self, task_id: str) -> bool:
        with self._connect() as conn:
            conn.execute("DELETE FROM runs WHERE task_id = ?", (task_id,))
            cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            return cursor.rowcount > 0

    def due_tasks(self, now_iso: str) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM tasks WHERE enabled = 1 AND next_run_at IS NOT NULL AND next_run_at <= ? "
                "ORDER BY next_run_at ASC", (now_iso,)).fetchall()
        return [_task_row(row) for row in rows]

    def claim_scheduled(self, task_id: str, expected_next: str, next_iso: str, now_ts: float) -> dict | None:
        """Advance a due task and insert its scheduled run atomically."""
        conn = self._connection()
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None or not row["enabled"] or row["next_run_at"] != expected_next:
                conn.execute("ROLLBACK")
                return None
            config = {}
            try:
                config = json.loads(row["config"] or "{}")
            except ValueError:
                pass
            run_id = uuid.uuid4().hex[:16]
            conn.execute(
                "UPDATE tasks SET next_run_at = ?, updated_at = ? WHERE id = ?",
                (next_iso, now_ts, task_id))
            try:
                conn.execute(
                    "INSERT INTO runs (id, task_id, kind, name, trigger, scheduled_for, status, created_at, timeout_seconds) "
                    "VALUES (?, ?, ?, ?, 'scheduled', ?, 'queued', ?, ?)",
                    (run_id, task_id, row["kind"], row["name"], expected_next, now_ts, _timeout_for(config)))
            except sqlite3.IntegrityError:
                conn.execute("COMMIT")
                return None
            conn.execute("COMMIT")
            return self.get_run(run_id)
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    # ---- runs ----

    def enqueue_manual(self, task_id: str, max_pending: int = 3) -> dict:
        task = self.get_task(task_id)
        if task is None:
            raise KeyError("任务不存在")
        conn = self._connection()
        conn.execute("BEGIN IMMEDIATE")
        try:
            pending = conn.execute(
                "SELECT COUNT(*) AS n FROM runs WHERE task_id = ? AND status IN ('queued', 'running')",
                (task_id,)).fetchone()["n"]
            if pending >= max_pending:
                conn.execute("ROLLBACK")
                raise ValueError("该任务已有排队或运行中的执行，请稍后再试")
            run_id = uuid.uuid4().hex[:16]
            conn.execute(
                "INSERT INTO runs (id, task_id, kind, name, trigger, scheduled_for, status, created_at, timeout_seconds) "
                "VALUES (?, ?, ?, ?, 'manual', NULL, 'queued', ?, ?)",
                (run_id, task_id, task["kind"], task["name"], time.time(), _timeout_for(task["config"])))
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()
        run = self.get_run(run_id)
        assert run is not None
        return run

    def claim_queued(self, now_ts: float, limit: int = 3) -> list[dict]:
        conn = self._connection()
        conn.execute("BEGIN IMMEDIATE")
        claimed: list[str] = []
        try:
            rows = conn.execute(
                "SELECT * FROM runs WHERE status = 'queued' ORDER BY created_at ASC LIMIT ?",
                (max(limit * 3, limit),)).fetchall()
            for row in rows:
                if len(claimed) >= limit:
                    break
                busy = conn.execute(
                    "SELECT 1 FROM runs WHERE task_id = ? AND status = 'running' LIMIT 1",
                    (row["task_id"],)).fetchone()
                if busy:
                    continue
                cursor = conn.execute(
                    "UPDATE runs SET status = 'running', started_at = ? WHERE id = ? AND status = 'queued'",
                    (now_ts, row["id"]))
                if cursor.rowcount == 1:
                    claimed.append(row["id"])
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
        runs = [self.get_run(run_id) for run_id in claimed]
        return [run for run in runs if run is not None]

    def get_run(self, run_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        return dict(row) if row else None

    def list_runs(self, task_id: str | None = None, limit: int = 50) -> list[dict]:
        limit = max(1, min(200, int(limit)))
        with self._connect() as conn:
            if task_id:
                rows = conn.execute(
                    "SELECT * FROM runs WHERE task_id = ? ORDER BY created_at DESC LIMIT ?",
                    (task_id, limit)).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def set_run_pid(self, run_id: str, pid: int) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE runs SET pid = ? WHERE id = ?", (int(pid), run_id))

    def mark_started(self, run_id: str, pid: int | None = None) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE runs SET status = 'running', "
                "started_at = COALESCE(started_at, ?), pid = COALESCE(?, pid) WHERE id = ?",
                (time.time(), pid, run_id))

    def finish_run(self, run_id: str, status: str, *, result_path: str | None = None,
                   log_tail: str | None = None, error: str | None = None) -> None:
        if status not in RUN_STATUSES:
            raise ValueError(f"未知运行状态：{status}")
        now_ts = time.time()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute("SELECT task_id FROM runs WHERE id = ?", (run_id,)).fetchone()
                if row is None:
                    conn.execute("ROLLBACK")
                    return
                conn.execute(
                    "UPDATE runs SET status = ?, ended_at = ?, "
                    "result_path = COALESCE(?, result_path), log_tail = COALESCE(?, log_tail), error = ? "
                    "WHERE id = ?",
                    (status, now_ts, result_path, None if log_tail is None else log_tail[-MAX_LOG_TAIL:],
                     error, run_id))
                conn.execute(
                    "UPDATE tasks SET last_run_at = ?, last_status = ?, updated_at = ? WHERE id = ?",
                    (_now_iso(), status, now_ts, row["task_id"]))
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def stale_running(self, now_ts: float, grace: int = 60) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM runs WHERE status = 'running' AND started_at IS NOT NULL "
                "AND started_at + timeout_seconds + ? < ?", (grace, now_ts)).fetchall()
        return [dict(row) for row in rows]

    # ---- scheduler heartbeat ----

    def heartbeat(self, pid: int | None = None, now_ts: float | None = None) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO scheduler_state (id, heartbeat_at, pid) VALUES (1, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET heartbeat_at = excluded.heartbeat_at, pid = excluded.pid",
                (now_ts if now_ts is not None else time.time(), pid))

    def scheduler_status(self) -> dict:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM scheduler_state WHERE id = 1").fetchone()
        return dict(row) if row else {}
