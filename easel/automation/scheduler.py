"""Scheduler process: claim due tasks and launch runner subprocesses.

Runs either as a sidecar spawned by ``easel web`` or as a standalone service
(``easel scheduler`` under systemd). Both share the SQLite store, so the Web
UI can manage tasks regardless of which process is ticking.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from easel.paths import outputs_dir

from .schedule import next_run_at
from .store import AutomationStore

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TICK_SECONDS = 15
LOCK_EXIT_CODE = 3


class InstanceLock:
    """Exclusive per-project lock so sidecar and standalone scheduler never both run."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._handle = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(self.path, "a+b")
        try:
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        try:
            handle.seek(0)
            handle.truncate()
            handle.write(f"{os.getpid()}\n".encode())
            handle.flush()
        except OSError:
            pass
        self._handle = handle
        return True

    def release(self) -> None:
        if self._handle is None:
            return
        try:
            if os.name == "nt":
                import msvcrt
                self._handle.seek(0)
                msvcrt.locking(self._handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            self._handle.close()
        except OSError:
            pass
        self._handle = None


def _spawn_runner(run_id: str, root: Path) -> subprocess.Popen:
    run_dir = outputs_dir(root) / "_automation" / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    spawn_log = run_dir / "scheduler-spawn.log"
    env = {**os.environ, "EASEL_ROOT": str(root)}
    with spawn_log.open("ab") as stream:
        return subprocess.Popen(
            [sys.executable, "-m", "easel.automation.runner", "--run-id", run_id, "--root", str(root)],
            cwd=str(root), stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT, env=env)


def tick(root: Path | str = PROJECT_ROOT, store: AutomationStore | None = None, *,
         spawn=None, now: datetime | None = None, now_ts: float | None = None,
         log=None) -> dict:
    """Run one scheduling pass. Safe to run alongside a daemon (SQLite claims serialize)."""
    root = Path(root)
    store = store or AutomationStore(outputs_dir(root) / "_automation" / "automation.db")
    spawn = spawn or _spawn_runner
    moment = now or datetime.now()
    moment_ts = time.time() if now_ts is None else now_ts
    summary: dict = {"launched": [], "stale": [], "errors": [], "processes": []}

    def note(text: str) -> None:
        if log:
            try:
                log(text)
            except Exception:  # noqa: BLE001
                pass

    store.heartbeat(os.getpid(), moment_ts)

    for run in store.stale_running(moment_ts):
        store.finish_run(run["id"], "timeout", error="运行超时（调度器兜底回收）",
                         log_tail=run.get("log_tail") or "")
        summary["stale"].append(run["id"])
        note(f"回收超时运行：{run['id']}")

    def launch(run: dict) -> None:
        try:
            store.mark_started(run["id"], None)
            proc = spawn(run["id"], root)
            pid = getattr(proc, "pid", None)
            if pid:
                store.set_run_pid(run["id"], int(pid))
            summary["launched"].append(run["id"])
            summary["processes"].append((run["id"], proc))
            note(f"启动任务：{run.get('name', '')}（{run['id']}）")
        except Exception as error:  # noqa: BLE001
            store.finish_run(run["id"], "failed", error=f"启动失败：{type(error).__name__}")
            summary["errors"].append(run["id"])

    now_iso = moment.isoformat(timespec="seconds")
    for task in store.due_tasks(now_iso):
        try:
            upcoming = next_run_at(task["timing"], moment).isoformat(timespec="seconds")
        except ValueError:
            note(f"任务 {task['id']} 定时配置无效，跳过")
            continue
        run = store.claim_scheduled(task["id"], task["next_run_at"], upcoming, moment_ts)
        if run:
            launch(run)

    for run in store.claim_queued(moment_ts):
        launch(run)

    return summary


def run_scheduler(root: Path | str = PROJECT_ROOT, tick_seconds: int = DEFAULT_TICK_SECONDS,
                  log=None) -> int:
    """Long-running scheduler loop; returns 3 when another scheduler already owns the lock."""
    root = Path(root)
    tick_seconds = max(1, int(tick_seconds))

    def note(text: str) -> None:
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{stamp}] {text}"
        if log:
            try:
                log(line)
            except Exception:  # noqa: BLE001
                pass
        else:
            print(line, flush=True)

    lock = InstanceLock(outputs_dir(root) / "_automation" / "scheduler.lock")
    if not lock.acquire():
        note("已有调度进程在运行，当前进程退出")
        return LOCK_EXIT_CODE

    store = AutomationStore(outputs_dir(root) / "_automation" / "automation.db")
    stop = threading.Event()

    def handle(_signum, _frame):
        stop.set()

    previous = {}
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            previous[sig] = signal.signal(sig, handle)
        except (ValueError, OSError):
            pass
    children: dict[str, subprocess.Popen] = {}
    note(f"自动化调度器已启动（tick={tick_seconds}s）")
    try:
        while not stop.is_set():
            for run_id, proc in list(children.items()):
                code = proc.poll()
                if code is None:
                    continue
                children.pop(run_id, None)
                if code != 0:
                    row = store.get_run(run_id)
                    if row and row.get("status") == "running":
                        store.finish_run(run_id, "failed",
                                         error=f"执行进程异常退出（code {code}）",
                                         log_tail=row.get("log_tail") or "")
            summary = tick(root, store, log=note)
            for run_id, proc in summary.get("processes", []):
                if hasattr(proc, "poll"):
                    children[run_id] = proc
            for run_id in summary.get("stale", []):
                proc = children.pop(run_id, None)
                if proc is not None and proc.poll() is None:
                    try:
                        proc.terminate()
                    except OSError:
                        pass
            deadline = time.monotonic() + tick_seconds
            while not stop.is_set() and time.monotonic() < deadline:
                stop.wait(min(1.0, max(0.0, deadline - time.monotonic())))
    finally:
        for sig, handler in previous.items():
            try:
                signal.signal(sig, handler)
            except (ValueError, OSError):
                pass
        lock.release()
        note("自动化调度器已停止")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="easel.automation.scheduler")
    parser.add_argument("--root", default=str(PROJECT_ROOT))
    parser.add_argument("--tick-seconds", type=int, default=DEFAULT_TICK_SECONDS)
    args = parser.parse_args(argv)
    return run_scheduler(Path(args.root), tick_seconds=args.tick_seconds)


if __name__ == "__main__":
    sys.exit(main())
