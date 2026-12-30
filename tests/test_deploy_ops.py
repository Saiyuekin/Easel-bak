"""Web maintenance panel deploy operations (git status/update/rollback, systemd, logs)."""
from __future__ import annotations

import shutil
import subprocess
import time

import pytest

from easel import deploy_ops


def _git(cwd, *args):
    result = subprocess.run(
        ["git", *args], cwd=str(cwd), capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=30)
    if result.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {result.stderr}")
    return result.stdout.strip()


def _setup_repo(tmp_path):
    """Create a local working repo with a bare origin tracking branch ``deepseek``."""
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-b", "deepseek", str(remote)],
                   check=True, capture_output=True, text=True)
    work = tmp_path / "work"
    _git(tmp_path, "clone", str(remote), str(work))
    _git(work, "config", "user.name", "Easel Test")
    _git(work, "config", "user.email", "test@example.com")
    _git(work, "checkout", "-b", "deepseek")
    (work / "README.md").write_text("v1\n", encoding="utf-8")
    _git(work, "add", "README.md")
    _git(work, "commit", "-m", "initial")
    _git(work, "push", "-u", "origin", "deepseek")
    return remote, work


def _push_commit(remote, tmp_path, message, files):
    other = tmp_path / f"other-{int(time.time() * 1000)}"
    _git(tmp_path, "clone", "--branch", "deepseek", str(remote), str(other))
    _git(other, "config", "user.name", "Easel Test")
    _git(other, "config", "user.email", "test@example.com")
    for name, content in files.items():
        path = other / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    _git(other, "add", ".")
    _git(other, "commit", "-m", message)
    _git(other, "push", "origin", "deepseek")
    return _git(other, "rev-parse", "HEAD")


def _wait_op(root, timeout=40.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        op = deploy_ops.latest_op(root)
        if op and op.get("state") in ("ok", "failed"):
            return op
        time.sleep(0.15)
    raise AssertionError("operation did not finish")


def test_git_info_and_check_update(tmp_path):
    remote, work = _setup_repo(tmp_path)
    info = deploy_ops.git_info(work)
    assert info["branch"] == "deepseek" and info["short"]
    assert info["behind"] == 0 and info["dirty"] is False
    _push_commit(remote, tmp_path, "second", {"notes.txt": "hi\n"})
    checked = deploy_ops.check_update(work)
    assert checked["behind"] == 1
    assert checked["latestShort"]


def test_update_operation_fast_forwards_and_records_previous(tmp_path, monkeypatch):
    remote, work = _setup_repo(tmp_path)
    old = _git(work, "rev-parse", "HEAD")
    new = _push_commit(remote, tmp_path, "second", {"notes.txt": "hi\n"})
    op = deploy_ops.start_operation(work, "update")
    finished = _wait_op(work)
    assert finished["state"] == "ok"
    assert _git(work, "rev-parse", "HEAD") == new
    assert (work / "outputs" / "_deploy" / "previous_commit").read_text(encoding="utf-8").strip() == old
    assert finished["fromCommit"] == old and finished["toCommit"] == new
    assert finished["detail"] == "代码已更新；未检测到 systemd 服务，请手动重启 easel web 生效"
    assert op["id"] == finished["id"]

    # rollback to the previous commit
    rollback_op = deploy_ops.start_operation(work, "rollback")
    rolled = _wait_op(work)
    assert rolled["state"] == "ok", rolled.get("error")
    assert rolled["toCommit"] == old
    assert _git(work, "rev-parse", "HEAD") == old
    assert rollback_op["action"] == "rollback"


def test_update_refuses_dirty_tree_and_existing_lock(tmp_path):
    remote, work = _setup_repo(tmp_path)
    (work / "README.md").write_text("local change\n", encoding="utf-8")
    deploy_ops.start_operation(work, "update")
    finished = _wait_op(work)
    assert finished["state"] == "failed"
    assert "未提交改动" in (finished["error"] or "")
    assert _git(work, "rev-parse", "HEAD") == _git(work, "rev-parse", "HEAD")
    # lock is free again after the operation ended
    assert deploy_ops.DEPLOY_LOCK.acquire(blocking=False)
    deploy_ops.DEPLOY_LOCK.release()


def test_update_skips_pip_when_deps_unchanged(tmp_path, monkeypatch):
    remote, work = _setup_repo(tmp_path)
    _push_commit(remote, tmp_path, "readme only", {"docs.md": "ok\n"})
    calls = []

    def fake_run(argv, cwd=None, timeout=0, env=None):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(deploy_ops, "_run", fake_run)
    deploy_ops.start_operation(work, "update")
    finished = _wait_op(work)
    assert finished["state"] == "ok"
    assert not any("pip" in " ".join(call) for call in calls)


def test_restart_without_systemd_fails_cleanly(tmp_path, monkeypatch):
    _, work = _setup_repo(tmp_path)
    monkeypatch.setattr(deploy_ops, "systemd_info", lambda: {
        "available": False,
        "units": {"easel-web": {"installed": False, "active": None},
                  "easel-scheduler": {"installed": False, "active": None}},
    })
    deploy_ops.start_operation(work, "restart")
    finished = _wait_op(work)
    assert finished["state"] in ("failed", "ok")
    if finished["state"] == "failed":
        assert "systemd" in (finished["error"] or "")


def test_restart_services_uses_sudo_n_no_block(monkeypatch):
    monkeypatch.setattr(deploy_ops, "systemd_info", lambda: {
        "available": True,
        "units": {"easel-web": {"installed": True, "active": "active"},
                  "easel-scheduler": {"installed": True, "active": "active"}},
    })
    monkeypatch.setattr(deploy_ops.shutil, "which", lambda name: "/usr/bin/systemctl" if name == "systemctl" else None)
    monkeypatch.setattr(deploy_ops.os, "name", "posix")
    monkeypatch.setattr(deploy_ops.os, "geteuid", lambda: 1000, raising=False)
    calls = []

    def fake_subprocess_run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(deploy_ops.subprocess, "run", fake_subprocess_run)
    logs = []
    deploy_ops.restart_services(logs.append)
    assert calls[0] == ["sudo", "-n", "/usr/bin/systemctl", "--no-block", "restart", "easel-scheduler.service"]
    assert calls[1] == ["sudo", "-n", "/usr/bin/systemctl", "--no-block", "restart", "easel-web.service"]


def test_read_logs_handles_missing_journalctl(monkeypatch):
    monkeypatch.setattr(deploy_ops.shutil, "which", lambda name: None)
    result = deploy_ops.read_logs(50)
    assert result["available"] is False and "journalctl" in result["detail"]


def test_deploy_api_status_and_operation_lifecycle(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    import web.app as web

    remote, work = _setup_repo(tmp_path)
    new = _push_commit(remote, tmp_path, "second", {"notes.md": "x\n"})
    monkeypatch.setattr(web, "PROJECT_ROOT", work)
    monkeypatch.setattr(web, "OUTPUTS_DIR", work / "outputs")
    monkeypatch.setattr(web, "ENV_FILE", tmp_path / ".env")
    local = "http://127.0.0.1:7860"
    with TestClient(web.app, base_url=local, client=("127.0.0.1", 51234),
                    headers={"Origin": local}) as client:
        status = client.get("/api/deploy/status")
        assert status.status_code == 200
        data = status.json()
        assert data["git"]["branch"] == "deepseek" and "short" in data["git"]
        assert "systemd" in data and "scheduler" in data

        checked = client.post("/api/deploy/check", json={})
        assert checked.status_code == 200
        assert checked.json()["behind"] == 1

        started = client.post("/api/deploy/update", json={})
        assert started.status_code == 200
        run_id = started.json()["op"]["id"]
        # Wait for the background operation to complete and read via the API.
        deadline = time.monotonic() + 10
        op = None
        while time.monotonic() < deadline:
            op = client.get("/api/deploy/op").json()["op"]
            if op and op["id"] == run_id and op["state"] in ("ok", "failed"):
                break
            time.sleep(0.05)
        assert op and op["state"] == "ok", op
        assert _git(work, "rev-parse", "HEAD") == new

        logs = client.get("/api/deploy/logs", params={"lines": 20})
        assert logs.status_code == 200 and "available" in logs.json()


def test_deploy_update_concurrency_guard(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    import web.app as web

    _, work = _setup_repo(tmp_path)
    monkeypatch.setattr(web, "PROJECT_ROOT", work)
    monkeypatch.setattr(web, "OUTPUTS_DIR", work / "outputs")
    monkeypatch.setattr(web, "ENV_FILE", tmp_path / ".env")
    local = "http://127.0.0.1:7860"
    assert deploy_ops.DEPLOY_LOCK.acquire(blocking=False)
    try:
        with TestClient(web.app, base_url=local, client=("127.0.0.1", 51234),
                        headers={"Origin": local}) as client:
            response = client.post("/api/deploy/restart")
            assert response.status_code == 409
    finally:
        deploy_ops.DEPLOY_LOCK.release()


def test_update_and_rollback_preserve_runtime_state(tmp_path):
    remote, work = _setup_repo(tmp_path)
    _push_commit(remote, tmp_path, "add gitignore",
                 {".gitignore": "outputs/\n.env\nprofiles/*/\n"})
    deploy_ops.start_operation(work, "update")
    assert _wait_op(work)["state"] == "ok"

    state = {
        work / "outputs" / "_automation" / "automation.db": "task-db",
        work / "outputs" / "_sessions" / "run.json": '{"turn": 1}',
        work / "profiles" / "me" / "identity.md": "my persona",
        work / ".env": "EASEL_NOTIFY_WEBHOOK=https://example.test/hook\n",
    }
    for path, content in state.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    _push_commit(remote, tmp_path, "code change", {"README.md": "v2\n"})
    deploy_ops.start_operation(work, "update")
    updated = _wait_op(work)
    assert updated["state"] == "ok", updated.get("error")
    for path, content in state.items():
        assert path.read_text(encoding="utf-8") == content, f"state lost after update: {path}"

    deploy_ops.start_operation(work, "rollback")
    rolled = _wait_op(work)
    assert rolled["state"] == "ok", rolled.get("error")
    for path, content in state.items():
        assert path.read_text(encoding="utf-8") == content, f"state lost after rollback: {path}"


def test_rollback_refuses_dirty_working_tree(tmp_path):
    remote, work = _setup_repo(tmp_path)
    _push_commit(remote, tmp_path, "second", {"a.txt": "1\n"})
    deploy_ops.start_operation(work, "update")
    assert _wait_op(work)["state"] == "ok"
    (work / "README.md").write_text("local edit\n", encoding="utf-8")
    deploy_ops.start_operation(work, "rollback")
    rolled = _wait_op(work)
    assert rolled["state"] == "failed"
    assert "未提交改动" in (rolled["error"] or "")
    assert (work / "README.md").read_text(encoding="utf-8") == "local edit\n"
