"""Deployment operations for the Web maintenance panel.

Backs the settings page "更新与运维" card: repository status, check for updates,
fast-forward update, rollback, service restart and journal logs. Long-running
steps run in a background thread and persist their progress to
``outputs/_deploy/ops/<id>.json`` so the UI can re-read state after the Web
process restarts itself.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

from easel.paths import outputs_dir

WEB_SERVICE = "easel-web"
SCHEDULER_SERVICE = "easel-scheduler"
DEFAULT_BRANCH = "deepseek"
MAX_OP_LINES = 80

DEPLOY_LOCK = threading.Lock()


class DeployError(RuntimeError):
    """User-facing deployment failure."""


def _run(argv: list[str], cwd: Path, timeout: int = 120, env=None):
    return subprocess.run(argv, cwd=str(cwd), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, env=env)


def _git(root: Path, *args: str, timeout: int = 30):
    return _run(["git", *args], root, timeout=timeout)


def _tail(result, limit: int = 300) -> str:
    text = (result.stderr or result.stdout or "").strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return (" | ".join(lines[-2:]) or f"exit {result.returncode}")[:limit]


def _ops_dir(root: Path) -> Path:
    return outputs_dir(root) / "_deploy" / "ops"


def _write_op(root: Path, op: dict) -> None:
    directory = _ops_dir(root)
    try:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{op['id']}.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(op, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
        keep = sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[20:]
        for old in keep:
            try:
                old.unlink()
            except OSError:
                pass
    except OSError:
        pass


def _read_op_file(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _normalize_op(root: Path, op: dict | None) -> dict | None:
    """Finalize an op left in ``restarting`` once the new Web process is running."""
    if not op:
        return op
    if op.get("state") == "restarting":
        head = git_info(root).get("commit", "")
        target = op.get("toCommit") or ""
        if target and head == target:
            updated = dict(op)
            updated["state"] = "ok"
            updated["detail"] = "服务已重启完成"
            updated["ended"] = updated.get("ended") or time.time()
            return updated
    return op


def latest_op(root: Path) -> dict | None:
    directory = _ops_dir(root)
    if not directory.is_dir():
        return None
    files = sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in files:
        op = _read_op_file(path)
        if op is not None:
            return _normalize_op(root, op)
    return None


def git_info(root: Path) -> dict:
    info = {"branch": "", "commit": "", "short": "", "subject": "", "dirty": False,
            "ahead": None, "behind": None, "originKnown": False,
            "latestCommit": "", "latestShort": "", "latestSubject": "",
            "previousCommit": ""}
    root = Path(root)
    try:
        branch_result = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
        info["branch"] = branch_result.stdout.strip() if branch_result.returncode == 0 else ""
        head_result = _git(root, "rev-parse", "HEAD")
        head = head_result.stdout.strip() if head_result.returncode == 0 else ""
        info["commit"] = head
        info["short"] = head[:9]
        if head:
            log_result = _git(root, "log", "-1", "--pretty=%s", "HEAD")
            info["subject"] = log_result.stdout.strip() if log_result.returncode == 0 else ""
        status_result = _git(root, "status", "--porcelain", "--untracked-files=no")
        info["dirty"] = bool(status_result.stdout.strip()) if status_result.returncode == 0 else False
        branch = info["branch"]
        if branch and branch != "HEAD":
            ref = f"origin/{branch}"
            remote_result = _git(root, "rev-parse", "--verify", ref)
            if remote_result.returncode == 0:
                info["originKnown"] = True
                latest = remote_result.stdout.strip()
                info["latestCommit"] = latest
                info["latestShort"] = latest[:9]
                subject_result = _git(root, "log", "-1", "--pretty=%s", ref)
                info["latestSubject"] = subject_result.stdout.strip() if subject_result.returncode == 0 else ""
                counts = _git(root, "rev-list", "--left-right", "--count", f"HEAD...{ref}")
                parts = counts.stdout.split() if counts.returncode == 0 else []
                if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                    info["ahead"], info["behind"] = int(parts[0]), int(parts[1])
    except (OSError, subprocess.TimeoutExpired):
        pass
    previous_file = outputs_dir(root) / "_deploy" / "previous_commit"
    try:
        if previous_file.is_file():
            info["previousCommit"] = previous_file.read_text(encoding="utf-8").strip()
    except OSError:
        pass
    return info


def check_update(root: Path, branch: str | None = None) -> dict:
    """Fetch ``origin/<branch>`` then report how far behind HEAD is."""
    root = Path(root)
    info = git_info(root)
    target = (branch or info.get("branch") or DEFAULT_BRANCH).strip() or DEFAULT_BRANCH
    if not re.fullmatch(r"[A-Za-z0-9._/-]{1,80}", target):
        raise DeployError("分支名无效")
    fetch = _git(root, "fetch", "origin", target, timeout=60)
    if fetch.returncode != 0:
        raise DeployError("拉取远程失败：" + _tail(fetch))
    info = git_info(root)
    info["checkedBranch"] = target
    if info.get("branch") != target:
        ref = f"origin/{target}"
        counts = _git(root, "rev-list", "--left-right", "--count", f"HEAD...{ref}")
        parts = counts.stdout.split() if counts.returncode == 0 else []
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            info["ahead"], info["behind"] = int(parts[0]), int(parts[1])
        latest = _git(root, "log", "-1", "--pretty=%s", ref)
        info["latestSubject"] = latest.stdout.strip() if latest.returncode == 0 else ""
    return info


def _unit_file(name: str) -> Path:
    return Path("/etc/systemd/system") / f"{name}.service"


def systemd_info() -> dict:
    available = bool(shutil.which("systemctl")) and Path("/run/systemd/system").is_dir()
    units: dict[str, dict] = {}
    for name in (WEB_SERVICE, SCHEDULER_SERVICE):
        installed = _unit_file(name).is_file()
        active = None
        if available and installed:
            try:
                result = subprocess.run(["systemctl", "is-active", f"{name}.service"],
                                        capture_output=True, text=True, timeout=10)
                active = (result.stdout or result.stderr or "").strip() or "unknown"
            except (OSError, subprocess.TimeoutExpired):
                active = "unknown"
        units[name] = {"installed": installed, "active": active}
    return {"available": available, "units": units}


def deploy_status(root: Path) -> dict:
    info = git_info(root)
    return {"git": info, "systemd": systemd_info(), "defaultBranch": DEFAULT_BRANCH,
            "op": latest_op(root)}


def _deps_changed(root: Path, old: str, new: str) -> bool:
    if not old or not new or old == new:
        return False
    result = _git(root, "diff", "--name-only", old, new)
    if result.returncode != 0:
        return True
    pattern = re.compile(r"^(pyproject\.toml|setup\.py|requirements[^/]*\.txt)$")
    return any(pattern.match(line.strip()) for line in result.stdout.splitlines() if line.strip())


def _update_pip(root: Path, log) -> None:
    python = Path(root) / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        log("未找到 .venv，跳过依赖更新")
        return
    log("更新 Python 依赖（pip install -e .）...")
    result = _run([str(python), "-m", "pip", "install", "-q", "--prefer-binary", "-e", "."],
                  root, timeout=600)
    if result.returncode != 0:
        raise DeployError("pip install 失败：" + _tail(result))
    log("Python 依赖已更新")


def _systemctl_command(action: str, unit: str) -> list[str]:
    systemctl = shutil.which("systemctl") or "systemctl"
    argv = [systemctl]
    if os.name != "nt" and getattr(os, "geteuid", lambda: 0)() != 0:
        argv = ["sudo", "-n", systemctl]
    return [*argv, "--no-block", action, f"{unit}.service"]


def restart_services(log) -> None:
    """Queue restarts through systemd; scheduler first, Web last (may kill this process)."""
    systemd = systemd_info()
    if not systemd["available"]:
        raise DeployError("未检测到 systemd，无法自动重启服务；请手动重启 easel web")
    units = [name for name in (SCHEDULER_SERVICE, WEB_SERVICE)
             if systemd["units"][name]["installed"]]
    if WEB_SERVICE not in units:
        raise DeployError("未找到 easel-web systemd 服务；请先运行 bash scripts/deploy.sh install-service")
    order = [name for name in (SCHEDULER_SERVICE, WEB_SERVICE) if name in units]
    for name in order:
        log(f"重启服务 {name} ...")
        try:
            result = subprocess.run(_systemctl_command("restart", name),
                                    capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", timeout=30)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise DeployError(f"重启 {name} 失败：{type(error).__name__}") from error
        if result.returncode != 0:
            detail = _tail(result)
            if "password" in detail.lower() or "sudo" in detail.lower() or "terminal" in detail.lower():
                raise DeployError("重启服务需要 sudo 权限：请用新版 deploy.sh install-service 生成 sudoers 规则，"
                                  "或手动执行 bash scripts/deploy.sh restart")
            raise DeployError(f"重启 {name} 失败：{detail}")


def _write_previous(root: Path, commit: str) -> None:
    if not commit:
        return
    try:
        directory = outputs_dir(root) / "_deploy"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "previous_commit").write_text(commit + "\n", encoding="utf-8")
    except OSError:
        pass


def _read_previous(root: Path) -> str:
    try:
        value = (outputs_dir(root) / "_deploy" / "previous_commit").read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return value if re.fullmatch(r"[0-9a-fA-F]{7,64}", value) else ""


def _restart_after_change(root: Path, op: dict, log, *, changed: bool) -> None:
    if not changed:
        op["state"] = "ok"
        op["detail"] = "已是最新版本，无需重启"
        return
    systemd = systemd_info()
    if not systemd["available"] or not systemd["units"][WEB_SERVICE]["installed"]:
        op["state"] = "ok"
        op["detail"] = "代码已更新；未检测到 systemd 服务，请手动重启 easel web 生效"
        return
    op["state"] = "restarting"
    op["detail"] = "已触发服务重启，等待恢复"
    _write_op(root, op)
    restart_services(log)
    op["state"] = "ok"
    op["detail"] = "服务已重启"
    _write_op(root, op)


def _do_update(root: Path, op: dict, log) -> None:
    branch = op.get("branch") or DEFAULT_BRANCH
    info = git_info(root)
    current = info.get("branch") or ""
    if current != branch:
        log(f"切换分支：{current} -> {branch}")
        result = _git(root, "checkout", branch)
        if result.returncode != 0:
            raise DeployError("切换分支失败：" + _tail(result))
        info = git_info(root)
    if info.get("dirty"):
        raise DeployError("工作区有未提交改动，已中止更新（请先清理或 git stash）")
    old = info.get("commit", "")
    op["fromCommit"] = old
    log(f"拉取 origin/{branch} ...")
    fetch = _git(root, "fetch", "origin", branch, timeout=120)
    if fetch.returncode != 0:
        raise DeployError("git fetch 失败：" + _tail(fetch))
    merge = _git(root, "merge", "--ff-only", f"origin/{branch}", timeout=60)
    if merge.returncode != 0:
        raise DeployError("无法快进更新（本地与 origin/%s 分叉）：%s" % (branch, _tail(merge)))
    new = _git(root, "rev-parse", "HEAD").stdout.strip()
    op["toCommit"] = new
    if old == new:
        log("代码已是最新")
    else:
        log(f"更新：{old[:9]} -> {new[:9]}")
        _write_previous(root, old)
        if _deps_changed(root, old, new):
            _update_pip(root, log)
        else:
            log("依赖清单未变化，跳过 pip 更新")
    _restart_after_change(root, op, log, changed=old != new)


def _do_rollback(root: Path, op: dict, commit: str, log) -> None:
    info = git_info(root)
    if info.get("dirty"):
        raise DeployError("工作区有未提交改动，已中止回滚（请先清理或 git stash）")
    target = (commit or "").strip() or _read_previous(root)
    if not target:
        raise DeployError("没有可回滚的上一次提交记录（请指定 commit）")
    if not re.fullmatch(r"[0-9a-fA-F]{7,64}", target):
        raise DeployError("回滚目标提交格式无效")
    verify = _git(root, "rev-parse", "--verify", f"{target}^{{commit}}")
    if verify.returncode != 0:
        raise DeployError("回滚目标提交不存在：" + target)
    target_sha = verify.stdout.strip()
    old = _git(root, "rev-parse", "HEAD").stdout.strip()
    log(f"回滚代码：{old[:9]} -> {target_sha[:9]}")
    result = _git(root, "reset", "--hard", target_sha)
    if result.returncode != 0:
        raise DeployError("git reset 失败：" + _tail(result))
    op["toCommit"] = target_sha
    if _deps_changed(root, old, target_sha):
        _update_pip(root, log)
    _restart_after_change(root, op, log, changed=old != target_sha)


def _do_restart(root: Path, op: dict, log) -> None:
    op["toCommit"] = git_info(root).get("commit", "")
    op["state"] = "restarting"
    op["detail"] = "已触发服务重启，等待恢复"
    _write_op(root, op)
    restart_services(log)
    op["state"] = "ok"
    op["detail"] = "服务已重启"
    _write_op(root, op)


def _run_operation(root: Path, op: dict, commit: str) -> None:
    def log(line: str) -> None:
        text = str(line).strip()
        if not text:
            return
        op["lines"] = (op.get("lines", []) + [text])[-MAX_OP_LINES:]
        _write_op(root, op)

    try:
        action = op.get("action")
        if action == "update":
            _do_update(root, op, log)
        elif action == "rollback":
            _do_rollback(root, op, commit, log)
        else:
            _do_restart(root, op, log)
        if op.get("state") == "running":
            op["state"] = "ok"
    except Exception as error:  # noqa: BLE001 — record any failure on the op row
        if op.get("state") != "restarting":
            op["state"] = "failed"
            op["error"] = str(error)
            log(f"失败：{error}")
    finally:
        op["ended"] = op.get("ended") or time.time()
        _write_op(root, op)
        try:
            DEPLOY_LOCK.release()
        except RuntimeError:
            pass


def start_operation(root: Path, action: str, *, commit: str | None = None,
                    branch: str | None = None) -> dict:
    """Begin an update/rollback/restart operation in a background thread and return its record."""
    if action not in ("update", "rollback", "restart"):
        raise DeployError("未知部署操作")
    if not DEPLOY_LOCK.acquire(blocking=False):
        raise DeployError("已有部署操作正在进行，请稍候")
    try:
        info = git_info(root)
        target_branch = (branch or info.get("branch") or DEFAULT_BRANCH).strip()
        if not re.fullmatch(r"[A-Za-z0-9._/-]{1,80}", target_branch):
            raise DeployError("分支名无效")
        op = {"id": uuid.uuid4().hex[:12], "action": action, "state": "running",
              "started": time.time(), "ended": None, "lines": [],
              "error": None, "detail": "", "fromCommit": info.get("commit", ""),
              "toCommit": "", "branch": target_branch}
        _write_op(root, op)
        thread = threading.Thread(target=_run_operation,
                                  args=(Path(root), op, (commit or "").strip()),
                                  name=f"easel-deploy-{action}", daemon=True)
        thread.start()
    except Exception:
        try:
            DEPLOY_LOCK.release()
        except RuntimeError:
            pass
        raise
    return op


def read_logs(lines: int = 200) -> dict:
    """Tail journald logs for easel-web and easel-scheduler."""
    try:
        count = max(10, min(1000, int(lines)))
    except (TypeError, ValueError):
        count = 200
    if not shutil.which("journalctl"):
        return {"available": False, "lines": [],
                "detail": "未找到 journalctl（非 systemd 环境）；请查看 easel web 终端输出"}
    units: list[str] = []
    for name in (WEB_SERVICE, SCHEDULER_SERVICE):
        units += ["-u", f"{name}.service"]
    argv = ["journalctl", *units, "-n", str(count), "--no-pager", "-o", "short-iso"]
    try:
        result = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=15)
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"available": False, "lines": [], "detail": type(error).__name__}
    if result.returncode != 0:
        detail = [line.strip() for line in (result.stderr or result.stdout or "").splitlines() if line.strip()]
        return {"available": False, "lines": [],
                "detail": detail[-1] if detail else f"journalctl exit {result.returncode}"}
    return {"available": True, "lines": result.stdout.splitlines()[-count:], "detail": ""}
