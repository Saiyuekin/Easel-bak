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


def test_install_deepseek_defaults_to_latest_with_official_registry(monkeypatch, tmp_path):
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
    assert install_cmd[:4] == ["/npm", "install", "-g", "@deepseek-ai/dsh@latest"]
    assert f"--prefix={tmp_path}" in install_cmd
    assert "--registry=https://registry.npmjs.org" in install_cmd
    bin_dir = str(tmp_path if manager.os.name == "nt" else tmp_path / "bin")
    assert bin_dir in manager.os.environ["PATH"].split(manager.os.pathsep)
    assert any("安装完成" in line for line in logs)


def test_install_opencode_uses_latest_tag_and_default_registry(monkeypatch, tmp_path):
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
    assert install_cmd[:4] == ["/npm", "install", "-g", "@opencode/cli@latest"]
    assert not any(part.startswith("--registry") for part in install_cmd)


def test_update_runtime_installs_latest_for_installed_engine(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(manager.shutil, "which",
                        lambda name: {"node": "/n", "npm": "/npm"}.get(name))
    monkeypatch.setattr(manager, "_npm_prefix", lambda npm: str(tmp_path))
    monkeypatch.setattr(manager, "_runtime_installed", lambda runtime: True)
    monkeypatch.setattr(manager, "installed_version", lambda runtime: "0.4.0-rc.2")

    def run(argv, **kwargs):
        calls.append(argv)
        return SimpleNamespace(returncode=0,
                               stdout="v24.23.0\n" if argv[1:] == ["-v"] else "changed 1 package",
                               stderr="")

    monkeypatch.setattr(manager.subprocess, "run", run)
    logs = []
    assert manager.update_runtime("deepseek", root=tmp_path, log=logs.append) is True
    install_cmd = next(cmd for cmd in calls if len(cmd) > 1 and cmd[1] == "install")
    assert install_cmd[:4] == ["/npm", "install", "-g", "@deepseek-ai/dsh@latest"]
    assert any("更新完成" in line for line in logs)


def test_update_requires_installed_engine(monkeypatch, tmp_path):
    monkeypatch.setattr(manager.shutil, "which",
                        lambda name: {"node": "/n", "npm": "/npm"}.get(name))
    monkeypatch.setattr(manager, "_runtime_installed", lambda runtime: False)
    monkeypatch.setattr(manager.subprocess, "run",
                        lambda argv, **kw: SimpleNamespace(returncode=0, stdout="v24.23.0\n", stderr=""))
    logs = []
    assert manager.update_runtime("deepseek", root=tmp_path, log=logs.append) is False
    assert any("未检测到已安装" in line for line in logs)


@pytest.mark.parametrize("left,right,expected", [
    ("0.4.0-rc.2", "0.4.0-rc.1", 1),
    ("0.4.0", "0.4.0-rc.2", 1),
    ("0.4.0-rc.10", "0.4.0-rc.2", 1),
    ("1.0.0", "1.0.0", 0),
    ("0.9.0", "0.10.0", -1),
    ("v1.2.3", "1.2.3", 0),
])
def test_compare_versions(left, right, expected):
    assert manager.compare_versions(left, right) == expected


def test_version_status_reports_update(monkeypatch):
    monkeypatch.setattr(manager, "installed_version", lambda runtime: "0.4.0-rc.1")
    monkeypatch.setattr(manager, "latest_version", lambda runtime, **kw: "0.4.0-rc.2")
    status = manager.version_status("deepseek")
    assert status["updateAvailable"] is True
    assert status["installedVersion"] == "0.4.0-rc.1"
    assert status["latestVersion"] == "0.4.0-rc.2"


def test_version_status_current_and_registry_failure(monkeypatch):
    monkeypatch.setattr(manager, "installed_version", lambda runtime: "0.4.0-rc.2")
    monkeypatch.setattr(manager, "latest_version", lambda runtime, **kw: "0.4.0-rc.2")
    assert manager.version_status("deepseek")["updateAvailable"] is False

    def fail(runtime, **kw):
        raise RuntimeError("无法获取最新版本（URLError）")

    monkeypatch.setattr(manager, "latest_version", fail)
    status = manager.version_status("deepseek")
    assert status["updateAvailable"] is False
    assert "无法获取最新版本" in status["error"]


def test_installed_version_reads_package_manifest(monkeypatch, tmp_path):
    prefix = tmp_path / "npm-global"
    package = manager._package_dir(prefix, "@deepseek-ai/dsh")
    package.mkdir(parents=True)
    (package / "package.json").write_text('{"version": "0.4.0-rc.2"}', encoding="utf-8")
    monkeypatch.setattr(manager, "_prefix_from_executable", lambda runtime: prefix)
    monkeypatch.setattr(manager, "_find_npm", lambda: None)
    assert manager.installed_version("deepseek") == "0.4.0-rc.2"


def test_latest_version_fetches_registry_and_caches(monkeypatch):
    calls = []

    class Response:
        def __init__(self, payload):
            self.payload = payload

        def read(self):
            return self.payload

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout=0):
        calls.append(request.full_url)
        return Response(b'{"version": "0.4.0-rc.2"}')

    monkeypatch.setattr(manager.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(manager, "_LATEST_CACHE", {})
    monkeypatch.setattr(manager, "_setting", lambda name, root: "")
    assert manager.latest_version("deepseek") == "0.4.0-rc.2"
    assert manager.latest_version("deepseek") == "0.4.0-rc.2"
    assert calls == ["https://registry.npmjs.org/@deepseek-ai/dsh/latest"]
    monkeypatch.setattr(manager, "_LATEST_CACHE", {})
    assert manager.latest_version("deepseek", refresh=True) == "0.4.0-rc.2"
    assert len(calls) == 2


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


def test_update_endpoint_runs_background_job(monkeypatch, tmp_path):
    from easel.harnesses import manager as mgr

    def fake_update(runtime, root=None, log=None):
        if log:
            log("正在更新测试包")
        return True

    monkeypatch.setattr(mgr, "update_runtime", fake_update)
    with _client(monkeypatch, tmp_path) as client:
        response = client.post("/api/settings/harness/deepseek/update")
        assert response.status_code == 200
        job = _wait_job(client, response.json()["jobId"])
        assert job["state"] == "ok" and job["action"] == "update"
        assert "正在更新测试包" in job["lines"]


def test_versions_endpoint_reports_updates(monkeypatch, tmp_path):
    from easel.harnesses import manager as mgr

    def fake_status(runtime, refresh=False, root=None):
        return {
            "runtime": runtime,
            "installedVersion": "0.4.0-rc.1" if runtime == "deepseek" else None,
            "latestVersion": "0.4.0-rc.2" if runtime == "deepseek" else "1.0.0",
            "updateAvailable": runtime == "deepseek",
            "error": None,
        }

    monkeypatch.setattr(mgr, "version_status", fake_status)
    with _client(monkeypatch, tmp_path) as client:
        response = client.get("/api/settings/harness/versions")
        assert response.status_code == 200
        versions = response.json()["versions"]
        assert versions["deepseek"]["updateAvailable"] is True
        assert versions["deepseek"]["latestVersion"] == "0.4.0-rc.2"
        assert versions["codex"]["updateAvailable"] is False
        assert "hermes" not in versions and "api" not in versions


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


def test_active_package_job_is_exposed_and_cleared(monkeypatch, tmp_path):
    import web.app as web
    from easel.harnesses import manager as mgr

    started = threading.Event()
    release = threading.Event()

    def fake_install(runtime, root=None, log=None):
        assert runtime == "deepseek" and root == web.PROJECT_ROOT
        if log:
            log("正在安装测试包")
        started.set()
        assert release.wait(5)
        return True

    monkeypatch.setattr(mgr, "install_runtime", fake_install)
    job_id = ""
    with _client(monkeypatch, tmp_path) as client:
        try:
            response = client.post("/api/settings/harness/deepseek/install")
            assert response.status_code == 200
            job_id = response.json()["jobId"]
            assert started.wait(2)
            active = client.get("/api/settings/harness").json()["packageJob"]
            assert active["jobId"] == job_id
            assert active["id"] == "deepseek" and active["action"] == "install"
            assert active["state"] == "running" and "正在安装测试包" in active["lines"]
            assert client.get("/api/settings/harness/package-job").json()["job"]["jobId"] == job_id
            concurrent = client.post("/api/settings/harness/deepseek/install")
            assert concurrent.status_code == 409
            assert "正在进行" in concurrent.json()["detail"]
        finally:
            release.set()
        if job_id:
            job = _wait_job(client, job_id)
            assert job["state"] == "ok"
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                if client.get("/api/settings/harness/package-job").json()["job"] is None:
                    break
                time.sleep(0.02)
            assert client.get("/api/settings/harness/package-job").json()["job"] is None
    assert web._HARNESS_PKG_LOCK.acquire(blocking=False)
    web._HARNESS_PKG_LOCK.release()
