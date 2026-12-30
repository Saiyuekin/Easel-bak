"""Web-startup auto-detection / auto-install of DeepSeek Harness (dsh)."""
import os
import threading
from types import SimpleNamespace

import pytest

from easel.harnesses import autoinstall


@pytest.fixture(autouse=True)
def reset_autoinstall_state(monkeypatch):
    monkeypatch.setattr(autoinstall, "_ATTEMPTED", False)
    monkeypatch.setattr(autoinstall, "_STATE", {"state": "idle", "detail": ""})
    monkeypatch.delenv("EASEL_AUTO_INSTALL_DSH", raising=False)
    monkeypatch.delenv("EASEL_AGENT_RUNTIME", raising=False)
    monkeypatch.delenv("EASEL_DSH_VERSION", raising=False)


@pytest.mark.parametrize("version,expected", [
    ("24.22.2", False), ("24.22.3", True), ("24.23.0", True),
    ("25.0.0", False), ("26.13.0", False), ("26.13.1", True),
    ("27.0.0", True), ("garbage", False),
])
def test_node_supports_dsh_matches_package_engines(version, expected):
    assert autoinstall.node_supports_dsh(version) is expected


def test_skips_when_dsh_already_available(monkeypatch):
    from easel.harnesses import deepseek

    monkeypatch.setattr(deepseek, "available", lambda: True)
    monkeypatch.setattr(autoinstall.subprocess, "run",
                        lambda *a, **k: pytest.fail("must not run any probe/install"))
    assert autoinstall.auto_install() == "skipped"
    assert autoinstall.status()["detail"] == "already-installed"


def test_skips_when_disabled_by_env(monkeypatch):
    from easel.harnesses import deepseek

    monkeypatch.setattr(deepseek, "available", lambda: False)
    monkeypatch.setenv("EASEL_AUTO_INSTALL_DSH", "0")
    monkeypatch.setattr(autoinstall.subprocess, "run", lambda *a, **k: pytest.fail("disabled"))
    assert autoinstall.auto_install() == "skipped"
    assert autoinstall.status()["detail"] == "disabled"


def test_skips_when_node_missing_or_too_old(monkeypatch):
    from easel.harnesses import deepseek

    monkeypatch.setattr(deepseek, "available", lambda: False)
    monkeypatch.setattr(autoinstall.shutil, "which", lambda name: None)
    assert autoinstall.auto_install() == "skipped"
    assert "Node" in autoinstall.status()["detail"]

    monkeypatch.setattr(autoinstall, "_ATTEMPTED", False)
    monkeypatch.setattr(autoinstall.shutil, "which",
                        lambda name: "/fake/node" if name == "node" else None)
    monkeypatch.setattr(autoinstall.subprocess, "run",
                        lambda *a, **k: SimpleNamespace(returncode=0, stdout="v22.11.0\n", stderr=""))
    assert autoinstall.auto_install() == "skipped"
    assert "24.22.3" in autoinstall.status()["detail"]


def test_skips_when_npm_missing(monkeypatch):
    from easel.harnesses import deepseek

    monkeypatch.setattr(deepseek, "available", lambda: False)
    monkeypatch.setattr(autoinstall.shutil, "which",
                        lambda name: "/fake/node" if name == "node" else None)
    monkeypatch.setattr(autoinstall.subprocess, "run",
                        lambda *a, **k: SimpleNamespace(returncode=0, stdout="v24.22.3\n", stderr=""))
    assert autoinstall.auto_install() == "skipped"
    assert autoinstall.status()["detail"] == "npm not found in PATH"


def test_installs_pinned_dsh_and_updates_path(monkeypatch, tmp_path):
    from easel.harnesses import deepseek

    prefix = tmp_path / "prefix"
    calls = []
    installed = {"done": False}

    def run(argv, **kwargs):
        calls.append(argv)
        if argv[0] == "/fake/node" and argv[1:] == ["-v"]:
            return SimpleNamespace(returncode=0, stdout="v24.22.3\n", stderr="")
        if argv[:3] == ["/fake/npm", "prefix", "-g"]:
            return SimpleNamespace(returncode=0, stdout=f"{prefix}\n", stderr="")
        if argv[1] == "install":
            installed["done"] = True
            return SimpleNamespace(returncode=0, stdout="added 1 package", stderr="")
        raise AssertionError(argv)

    monkeypatch.setattr(autoinstall.shutil, "which",
                        lambda name: {"node": "/fake/node", "npm": "/fake/npm"}.get(name))
    monkeypatch.setattr(autoinstall.subprocess, "run", run)
    monkeypatch.setattr(deepseek, "available", lambda: installed["done"])
    monkeypatch.setenv("PATH", str(tmp_path / "old"))

    logs = []
    assert autoinstall.auto_install(root=tmp_path, log=logs.append) == "installed"
    install_cmd = next(command for command in calls if len(command) > 1 and command[1] == "install")
    assert install_cmd[:4] == ["/fake/npm", "install", "-g", "@deepseek-ai/dsh@0.4.0-rc.1"]
    assert f"--prefix={prefix}" in install_cmd
    assert "--registry=https://registry.npmjs.org" in install_cmd
    bin_dir = str(prefix if os.name == "nt" else prefix / "bin")
    assert bin_dir in os.environ["PATH"].split(os.pathsep)
    assert any("已自动安装" in line for line in logs)
    assert autoinstall.status()["state"] == "installed"


def test_install_failure_logs_and_cools_down(monkeypatch, tmp_path):
    from easel.harnesses import deepseek

    def run(argv, **kwargs):
        if argv[1:] == ["-v"]:
            return SimpleNamespace(returncode=0, stdout="v24.22.3\n", stderr="")
        if argv[:3] == ["/fake/npm", "prefix", "-g"]:
            return SimpleNamespace(returncode=0, stdout=f"{tmp_path / 'prefix'}\n", stderr="")
        return SimpleNamespace(returncode=1, stdout="", stderr="npm ERR! EACCES")

    monkeypatch.setattr(autoinstall.shutil, "which",
                        lambda name: {"node": "/fake/node", "npm": "/fake/npm"}.get(name))
    monkeypatch.setattr(autoinstall.subprocess, "run", run)
    monkeypatch.setattr(deepseek, "available", lambda: False)

    logs = []
    assert autoinstall.auto_install(root=tmp_path, log=logs.append) == "failed"
    assert any("失败" in line for line in logs)
    marker = tmp_path / "outputs" / "_install" / "dsh-auto-install.json"
    assert marker.is_file()

    # Simulate the next Web start within the cooldown window: skip quietly.
    monkeypatch.setattr(autoinstall, "_ATTEMPTED", False)
    monkeypatch.setattr(autoinstall.subprocess, "run", lambda *a, **k: pytest.fail("cooldown"))
    assert autoinstall.auto_install(root=tmp_path, log=logs.append) == "skipped"
    assert autoinstall.status()["detail"] == "recent-failure"


def test_version_and_registry_can_be_overridden_by_env(monkeypatch, tmp_path):
    from easel.harnesses import deepseek

    calls = []
    monkeypatch.setattr(autoinstall.shutil, "which",
                        lambda name: {"node": "/fake/node", "npm": "/fake/npm"}.get(name))
    monkeypatch.setattr(deepseek, "available", lambda: True)
    monkeypatch.setenv("EASEL_DSH_VERSION", "9.9.9")
    monkeypatch.setenv("EASEL_DSH_REGISTRY", "https://registry.example.test")
    monkeypatch.setattr(autoinstall, "_npm_prefix", lambda npm: str(tmp_path))
    monkeypatch.setattr(autoinstall.subprocess, "run", lambda argv, **k: (
        calls.append(argv) or SimpleNamespace(returncode=0, stdout="", stderr="")))

    assert autoinstall.install(root=tmp_path) is True
    assert calls[0][:4] == ["/fake/npm", "install", "-g", "@deepseek-ai/dsh@9.9.9"]
    assert "--registry=https://registry.example.test" in calls[0]


def test_background_start_respects_disable(monkeypatch):
    monkeypatch.setenv("EASEL_AUTO_INSTALL_DSH", "0")
    assert autoinstall.start_background_auto_install() is None


def test_background_start_runs_once(monkeypatch):
    done = threading.Event()
    calls = []

    def fake_auto_install(root=None, log=None):
        calls.append(root)
        done.set()
        return "skipped"

    monkeypatch.setattr(autoinstall, "auto_install", fake_auto_install)
    thread = autoinstall.start_background_auto_install(root=None)
    assert thread is not None
    assert done.wait(5)
    assert calls == [None]
