"""Settings-page install / uninstall of harness CLIs (npm wrapper + API)."""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest

from easel.harnesses import describe, manager


@pytest.mark.parametrize("runtime,expected", [
    ("deepseek", True), ("opencode", True), ("codex", True),
    ("api", False), ("hermes", False), ("acp", False), ("missing", False),
])
def test_installable_flags(runtime, expected):
    assert manager.installable(runtime) is expected


def test_describe_reports_installable(monkeypatch):
    from easel.harnesses import deepseek

    monkeypatch.setattr(deepseek, "available", lambda: False)
    info = describe("deepseek")
    assert info["installed"] is False and info["installable"] is True
    api = describe("api")
    assert api["installed"] is True and api["installable"] is False


def test_install_deepseek_wraps_pinned_npm_command(monkeypatch, tmp_path):
    calls = []
    state = {"installed": False}
    monkeypatch.setattr(manager.shutil, "which",
                        lambda name: {"node": "/n", "npm": "/npm"}.get(name))
    monkeypatch.setattr(manager, "_npm_prefix", lambda npm: str(tmp_path))
    monkeypatch.setattr(manager, "_runtime_installed", lambda runtime: state["installed"])
    monkeypatch.setenv("PATH", str(tmp_path / "old-bin"))

    def run(argv, **kwargs):
        calls.append(argv)
        if argv[1:] == ["-v"]:
            return SimpleNamespace(returncode=0, stdout="v24.23.0\n", stderr="")
        if argv[:2] == ["/npm", "install"]:
            state["installed"] = True
            return SimpleNamespace(returncode=0, stdout="added 1 package", stderr="")
        raise AssertionError(argv)

    monkeypatch.setattr(manager.subprocess, "run", run)
    logs = []
    assert manager.install_runtime("deepseek", root=tmp_path, log=logs.append) is True
    install_cmd = next(cmd for cmd in calls if cmd[1] == "install")
    assert install_cmd[:4] == ["/npm", "install", "-g", "@deepseek-ai/dsh@0.4.0-rc.1"]
    assert f"--prefix={tmp_path}" in install_cmd
    assert "--registry=https://registry.npmjs.org" in install_cmd
    bin_dir = str(tmp_path if manager.os.name == "nt" else tmp_path / "bin")
    assert bin_dir in manager.os.environ["PATH"].split(manager.os.pathsep)
    assert any("安装完成" in line for line in logs)


def test_install_opencode_uses_unpinned_package(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(manager.shutil, "which",
                        lambda name: {"node": "/n", "npm": "/npm"}.get(name))
    monkeypatch.setattr(manager, "_npm_prefix", lambda npm: str(tmp_path))
    monkeypatch.setattr(manager, "_runtime_installed", lambda runtime: True)

    def run(argv, **kwargs):
        calls.append(argv)
        return SimpleNamespace(returncode=0, stdout="v20.19.0\n" if argv[1:] == ["-v"] else "ok", stderr="")

    monkeypatch.setattr(manager.subprocess, "run", run)
    assert manager.install_runtime("opencode", root=tmp_path, log=lambda *_: None) is True
    install_cmd = next(cmd for cmd in calls if len(cmd) > 1 and cmd[1] == "install")
    assert install_cmd[:4] == ["/npm", "install", "-g", "@opencode/cli"]
    assert not any(part.startswith("--registry") for part in install_cmd)


def test_install_deepseek_requires_supported_node(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(manager.shutil, "which",
                        lambda name: {"node": "/n", "npm": "/npm"}.get(name))
    monkeypatch.setattr(manager.subprocess, "run", lambda argv, **kw: (
        calls.append(argv) or SimpleNamespace(returncode=0, stdout="v22.13.0\n", stderr="")))
    logs = []
    assert manager.install_runtime("deepseek", root=tmp_path, log=logs.append) is False
    assert any("24.22.3" in line for line in logs)
    assert not any(len(cmd) > 1 and cmd[1] == "install" for cmd in calls)


def test_install_reports_npm_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(manager.shutil, "which",
                        lambda name: {"node": "/n", "npm": "/npm"}.get(name))
    monkeypatch.setattr(manager, "_npm_prefix", lambda npm: str(tmp_path))

    def run(argv, **kwargs):
        if argv[1:] == ["-v"]:
            return SimpleNamespace(returncode=0, stdout="v24.23.0\n", stderr="")
        return SimpleNamespace(returncode=1, stdout="", stderr="npm ERR! EACCES")

    monkeypatch.setattr(manager.subprocess, "run", run)
    logs = []
    assert manager.install_runtime("deepseek", root=tmp_path, log=logs.append) is False
    assert any("安装失败" in line for line in logs)


def test_uninstall_removes_from_prefix_containing_package(monkeypatch, tmp_path):
    prefix = tmp_path / "npm-global"
    manager._package_dir(prefix, "@deepseek-ai/dsh").mkdir(parents=True)
    calls = []
    state = {"installed": True}
    monkeypatch.setattr(manager.shutil, "which",
                        lambda name: {"node": "/n", "npm": "/npm"}.get(name))
    monkeypatch.setattr(manager, "_npm_prefix", lambda npm: str(tmp_path / "other"))
    monkeypatch.setattr(manager, "_prefix_from_executable", lambda runtime: prefix)
    monkeypatch.setattr(manager, "_runtime_installed", lambda runtime: state["installed"])

    def run(argv, **kwargs):
        calls.append(argv)
        state["installed"] = False
        return SimpleNamespace(returncode=0, stdout="removed 1 package", stderr="")

    monkeypatch.setattr(manager.subprocess, "run", run)
    logs = []
    assert manager.uninstall_runtime("deepseek", log=logs.append) is True
    assert calls[0][:4] == ["/npm", "uninstall", "-g", "@deepseek-ai/dsh"]
    assert f"--prefix={prefix}" in calls[0]
    assert any("已卸载" in line for line in logs)


def test_uninstall_reports_cli_still_detected(monkeypatch, tmp_path):
    monkeypatch.setattr(manager.shutil, "which",
                        lambda name: {"node": "/n", "npm": "/npm"}.get(name))
    monkeypatch.setattr(manager, "_npm_prefix", lambda npm: str(tmp_path))
    monkeypatch.setattr(manager, "_runtime_installed", lambda runtime: True)
    monkeypatch.setattr(manager.subprocess, "run", lambda argv, **kw: SimpleNamespace(
        returncode=0, stdout="", stderr=""))
    logs = []
    assert manager.uninstall_runtime("deepseek", log=logs.append) is False
    assert any("仍检测到" in line for line in logs)


def test_unsupported_runtime_is_rejected():
    logs = []
    assert manager.install_runtime("hermes", log=logs.append) is False
    assert manager.uninstall_runtime("api", log=logs.append) is False
    assert any("不支持" in line for line in logs)


def _client(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    import web.app as web

    monkeypatch.setattr(web, "ENV_FILE", tmp_path / ".env")
    local = "http://127.0.0.1:7860"
    return TestClient(web.app, base_url=local, client=("127.0.0.1", 51234),
                      headers={"Origin": local})


def _wait_job(client, job_id, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.get(f"/api/env/job/{job_id}")
        assert response.status_code == 200
        job = response.json()
        if job["state"] != "running":
            return job
        time.sleep(0.05)
    pytest.fail("job did not finish")


def test_install_endpoint_runs_background_job(monkeypatch, tmp_path):
    import web.app as web
    from easel.harnesses import manager as mgr

    done = threading.Event()

    def fake_install(runtime, root=None, log=None):
        assert runtime == "deepseek" and root == web.PROJECT_ROOT
        if log:
            log("正在安装测试包")
        done.set()
        return True

    monkeypatch.setattr(mgr, "install_runtime", fake_install)
    with _client(monkeypatch, tmp_path) as client:
        response = client.post("/api/settings/harness/deepseek/install")
        assert response.status_code == 200
        body = response.json()
        assert body["state"] == "running" and body["id"] == "deepseek"
        job = _wait_job(client, body["jobId"])
        assert done.is_set()
        assert job["state"] == "ok" and job["result"]["state"] == "ok"
        assert "正在安装测试包" in job["lines"]


def test_uninstall_endpoint_runs_background_job(monkeypatch, tmp_path):
    import web.app as web
    from easel.harnesses import manager as mgr

    def fake_uninstall(runtime, root=None, log=None):
        if log:
            log("正在卸载测试包")
        return True

    monkeypatch.setattr(mgr, "uninstall_runtime", fake_uninstall)
    with _client(monkeypatch, tmp_path) as client:
        response = client.post("/api/settings/harness/deepseek/uninstall")
        assert response.status_code == 200
        job = _wait_job(client, response.json()["jobId"])
        assert job["state"] == "ok"
        assert job["action"] == "uninstall"


def test_package_endpoints_reject_unsupported_and_current_engine(monkeypatch, tmp_path):
    import web.app as web

    with _client(monkeypatch, tmp_path) as client:
        assert client.post("/api/settings/harness/hermes/install").status_code == 400
        assert client.post("/api/settings/harness/api/uninstall").status_code == 400
        # Runtime defaults to api; saving deepseek requires describe installed, so
        # write the saved config directly to exercise the uninstall guard.
        config = web.OUTPUTS_DIR / "_harness" / "config.json"
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text('{"runtime": "deepseek"}', encoding="utf-8")
        response = client.post("/api/settings/harness/deepseek/uninstall")
        assert response.status_code == 409
        assert "当前正在使用" in response.json()["detail"]


def test_package_endpoint_rejects_concurrent_job(monkeypatch, tmp_path):
    import web.app as web

    assert web._HARNESS_PKG_LOCK.acquire(blocking=False)
    try:
        with _client(monkeypatch, tmp_path) as client:
            response = client.post("/api/settings/harness/deepseek/install")
            assert response.status_code == 409
    finally:
        web._HARNESS_PKG_LOCK.release()
