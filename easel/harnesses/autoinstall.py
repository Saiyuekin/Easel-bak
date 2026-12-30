"""Startup auto-detection and installation of DeepSeek Harness (dsh).

The DeepSeek Harness engine relies on the external ``@deepseek-ai/dsh`` CLI.
Deployments that pull this branch without running ``setup.sh`` have no dsh, so
the settings page reports "DeepSeek Harness（未安装 / 未配置）" and users are
stuck with chat-only mode. When Easel Web starts, probe once in the background:
if dsh is unavailable and the local Node/npm toolchain satisfies dsh's engine
floor, install the latest package (npm ``latest`` dist-tag) into the npm global
prefix (falling back to ``~/.npm-global`` when the default prefix is not
writable) and put its bin directory on this process's PATH.

Disable with ``EASEL_AUTO_INSTALL_DSH=0``. Pin an exact version with
``EASEL_DSH_VERSION`` (same variable as setup.sh) and change the registry with
``EASEL_DSH_REGISTRY``.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from easel.paths import outputs_dir

DSH_PACKAGE = "@deepseek-ai/dsh"
OFFICIAL_REGISTRY = "https://registry.npmjs.org"
DISABLED_VALUES = {"0", "false", "no", "off", "disable", "disabled"}
INSTALL_TIMEOUT = 600
FAILURE_COOLDOWN = 3600

DEFAULT_ROOT = Path(__file__).resolve().parents[2]
_STATE_FILE = "dsh-auto-install.json"

_LOCK = threading.Lock()
_ATTEMPTED = False
_STATE: dict[str, str] = {"state": "idle", "detail": ""}


def status() -> dict[str, str]:
    """Current/last auto-install state for diagnostics."""
    return dict(_STATE)


def _log(message: str, log=None) -> None:
    printer = log if log is not None else (lambda text: print(text, file=sys.stderr, flush=True))
    try:
        printer(message)
    except Exception:  # noqa: BLE001 — logging must never break startup
        pass


def _setting(name: str, root: Path | None) -> str:
    """Read a setting from the process env first, then the project .env file."""
    value = os.environ.get(name)
    if value is not None:
        return value.strip()
    if root is not None:
        try:
            for line in (Path(root) / ".env").read_text(encoding="utf-8-sig").splitlines():
                key, separator, raw = line.strip().partition("=")
                if separator and key.strip() == name:
                    return raw.strip().strip("\"'")
        except OSError:
            pass
    return ""


def node_supports_dsh(version: str) -> bool:
    """True when ``v24.22.3`` satisfies dsh engines ^24.22.3 || >=26.13.1."""
    try:
        parts = version.strip().lstrip("vV").split(".")
        major, minor, patch = (int(parts[0]), int(parts[1]), int(parts[2]))
    except (ValueError, IndexError):
        return False
    return ((major == 24 and (minor > 22 or (minor == 22 and patch >= 3)))
            or (major == 26 and (minor > 13 or (minor == 13 and patch >= 1)))
            or major >= 27)


def _find_npm() -> str | None:
    npm = shutil.which("npm")
    if not npm and os.name == "nt":
        npm = shutil.which("npm.cmd")
    return npm


def _node_version_ok() -> tuple[bool, str]:
    node = shutil.which("node")
    if not node:
        return False, "Node.js not found in PATH"
    try:
        result = subprocess.run([node, "-v"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False, "Node.js version probe failed"
    version = (result.stdout or "").strip()
    if result.returncode != 0 or not version:
        return False, "Node.js version probe failed"
    if not node_supports_dsh(version):
        return False, f"Node.js {version} 不满足 dsh 要求（需要 24.22.3+ 或 26.13.1+）"
    return True, version


def _npm_prefix(npm: str) -> str | None:
    try:
        result = subprocess.run([npm, "prefix", "-g"], capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    prefix = (result.stdout or "").strip()
    if result.returncode != 0 or not prefix:
        return None
    return prefix.splitlines()[-1].strip()


def _writable_directory(path: Path) -> bool:
    probe = path
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        return probe.is_dir() and os.access(probe, os.W_OK)
    except OSError:
        return False


def _global_bin_dir(prefix: str) -> Path:
    base = Path(prefix)
    return base if os.name == "nt" else base / "bin"


def _install_prefix(npm: str) -> str:
    """Prefer npm's global prefix when writable, else the user's ~/.npm-global."""
    prefix = _npm_prefix(npm)
    if prefix and _writable_directory(_global_bin_dir(prefix)):
        return prefix
    return str(Path.home() / ".npm-global")


def _prepend_path(directory: str) -> None:
    current = os.environ.get("PATH", "")
    entries = [entry for entry in current.split(os.pathsep) if entry]
    normalized = os.path.normcase(directory.rstrip("\\/"))
    if any(os.path.normcase(entry.rstrip("\\/")) == normalized for entry in entries):
        return
    os.environ["PATH"] = directory + (os.pathsep + current if current else "")


def _state_path(state_dir: Path | None) -> Path | None:
    return state_dir / _STATE_FILE if state_dir is not None else None


def _recent_failure(state_dir: Path | None) -> bool:
    path = _state_path(state_dir)
    if path is None:
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return time.time() - float(data.get("failedAt", 0)) < FAILURE_COOLDOWN
    except (OSError, ValueError, TypeError):
        return False


def _record_failure(state_dir: Path | None) -> None:
    path = _state_path(state_dir)
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"failedAt": time.time()}), encoding="utf-8")
    except OSError:
        pass


def should_auto_install(root: Path | None = None,
                        state_dir: Path | None = None) -> tuple[bool, str]:
    """Decide whether this startup should try installing dsh: (should, reason)."""
    if _setting("EASEL_AUTO_INSTALL_DSH", root).lower() in DISABLED_VALUES:
        return False, "disabled"
    from . import deepseek
    if deepseek.available():
        return False, "already-installed"
    if _recent_failure(state_dir):
        return False, "recent-failure"
    node_ok, detail = _node_version_ok()
    if not node_ok:
        return False, detail
    if not _find_npm():
        return False, "npm not found in PATH"
    return True, detail


def install(root: Path | None = None, log=None, state_dir: Path | None = None) -> bool:
    """Install the latest dsh package; returns True once dsh probes available."""
    npm = _find_npm()
    if not npm:
        return False
    version = _setting("EASEL_DSH_VERSION", root).strip()
    target = f"{DSH_PACKAGE}@{version}" if version else f"{DSH_PACKAGE}@latest"
    registry = _setting("EASEL_DSH_REGISTRY", root) or OFFICIAL_REGISTRY
    prefix = _install_prefix(npm)
    argv = [npm, "install", "-g", target, f"--prefix={prefix}",
            f"--registry={registry}", "--no-audit", "--no-fund", "--loglevel=warn"]
    _log(f"正在自动安装 DeepSeek Harness（{target}）...", log)
    try:
        result = subprocess.run(argv, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=INSTALL_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as error:
        _log(f"✗ DeepSeek Harness 自动安装失败：{type(error).__name__}", log)
        _record_failure(state_dir)
        return False
    if result.returncode != 0:
        lines = [line.strip() for line in (result.stderr or result.stdout or "").splitlines() if line.strip()]
        _log("✗ DeepSeek Harness 自动安装失败：" + (" | ".join(lines[-2:]) or f"npm exit {result.returncode}"), log)
        _record_failure(state_dir)
        return False
    from . import deepseek
    _prepend_path(str(_global_bin_dir(prefix)))
    if not deepseek.available():
        _log("⚠ DeepSeek Harness 已安装，但当前进程仍未解析到 dsh；请重启 Easel 或检查 PATH", log)
        _record_failure(state_dir)
        return False
    _log(f"✓ DeepSeek Harness 已自动安装（{target}）；可在「设置 → Agent 底座」选择 DeepSeek Harness", log)
    return True


def auto_install(root: Path | None = None, log=None) -> str:
    """Probe once per process and install dsh when missing and supported.

    Returns one of ``installed`` / ``failed`` / ``skipped``. Never raises.
    """
    global _ATTEMPTED
    with _LOCK:
        if _ATTEMPTED:
            return _STATE.get("state", "skipped")
        _ATTEMPTED = True
    state_dir = outputs_dir(root) / "_install" if root is not None else None
    try:
        should, reason = should_auto_install(root, state_dir)
        if not should:
            _STATE.update(state="skipped", detail=reason)
            if reason not in ("already-installed", "disabled", "recent-failure"):
                _log(f"DeepSeek Harness 自动安装跳过：{reason}", log)
            return "skipped"
        _STATE.update(state="installing", detail="")
        if install(root, log=log, state_dir=state_dir):
            _STATE.update(state="installed", detail="")
            if root is not None:
                try:
                    from easel.installation import initialize_runtime
                    initialize_runtime(Path(root), "deepseek")
                except Exception:  # noqa: BLE001 — best effort, existing settings win
                    pass
            return "installed"
        _STATE.update(state="failed", detail="install failed")
        return "failed"
    except Exception as error:  # noqa: BLE001 — never break Web startup
        _STATE.update(state="failed", detail=type(error).__name__)
        _log(f"⚠ DeepSeek Harness 自动安装异常：{type(error).__name__}", log)
        return "failed"


def start_background_auto_install(root: Path | None = DEFAULT_ROOT,
                                  log=None) -> threading.Thread | None:
    """Run :func:`auto_install` in a daemon thread so Web starts immediately."""
    if _setting("EASEL_AUTO_INSTALL_DSH", root).lower() in DISABLED_VALUES:
        return None
    if _ATTEMPTED:
        return None
    thread = threading.Thread(target=auto_install, kwargs={"root": root, "log": log},
                              name="easel-dsh-autoinstall", daemon=True)
    thread.start()
    return thread
