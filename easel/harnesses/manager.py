"""Install / uninstall harness CLIs from Easel Web settings.

Wraps the global npm commands shown in each engine's install hint so users can
install or remove an engine CLI from the settings page instead of a shell:

    npm install -g @deepseek-ai/dsh@0.4.0-rc.1 --registry=https://registry.npmjs.org
    npm install -g @opencode/cli
    npm install -g @openai/codex

Only engines whose CLI is a global npm package are installable here; Hermes
and the generic ACP slot keep their manual setup instructions.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

OFFICIAL_REGISTRY = "https://registry.npmjs.org"
INSTALL_TIMEOUT = 600
UNINSTALL_TIMEOUT = 120


@dataclass(frozen=True)
class PackageSpec:
    runtime: str
    package: str
    default_version: str = ""
    version_env: str = ""
    registry: str = ""


SPECS: dict[str, PackageSpec] = {
    "deepseek": PackageSpec("deepseek", "@deepseek-ai/dsh",
                            default_version="0.4.0-rc.1", version_env="EASEL_DSH_VERSION",
                            registry=OFFICIAL_REGISTRY),
    "opencode": PackageSpec("opencode", "@opencode/cli"),
    "codex": PackageSpec("codex", "@openai/codex"),
}

EXECUTABLE_NAMES = {"deepseek": "dsh", "opencode": "opencode", "codex": "codex"}


def installable(runtime: str) -> bool:
    """Whether the engine CLI can be installed/uninstalled from the settings page."""
    return runtime in SPECS


def package_spec(runtime: str) -> PackageSpec | None:
    return SPECS.get(runtime)


def _log(message: str, log=None) -> None:
    printer = log if log is not None else (lambda text: print(text, file=sys.stderr, flush=True))
    try:
        printer(message)
    except Exception:  # noqa: BLE001 — logging must never break a job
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


def _global_bin_dir(prefix: str) -> Path:
    base = Path(prefix)
    return base if os.name == "nt" else base / "bin"


def _writable_directory(path: Path) -> bool:
    probe = path
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        return probe.is_dir() and os.access(probe, os.W_OK)
    except OSError:
        return False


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


def _package_dir(prefix: Path, package: str) -> Path:
    root = prefix / ("node_modules" if os.name == "nt" else "lib/node_modules")
    return root.joinpath(*package.split("/"))


def _prefix_from_executable(runtime: str) -> Path | None:
    name = EXECUTABLE_NAMES.get(runtime)
    if not name:
        return None
    executable = shutil.which(name)
    if not executable:
        return None
    path = Path(executable)
    candidates = [path]
    try:
        candidates.insert(0, path.resolve())
    except OSError:
        pass
    for candidate in candidates:
        parts = candidate.parts
        if "node_modules" in parts:
            head = list(parts[:parts.index("node_modules")])
            if head and head[-1] == "lib":
                head.pop()
            if head:
                return Path(*head)
        # Windows npm shim: <prefix>\dsh.cmd next to <prefix>\node_modules.
        if _package_dir(candidate.parent, SPECS[runtime].package).is_dir():
            return candidate.parent
    return None


def _node_ok_for(runtime: str) -> tuple[bool, str]:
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
    if runtime == "deepseek" and not node_supports_dsh(version):
        return False, f"Node.js {version} 不满足 dsh 要求（需要 24.22.3+ 或 26.13.1+）"
    return True, version


def _runtime_installed(runtime: str) -> bool:
    from . import describe
    try:
        return bool(describe(runtime).get("installed"))
    except Exception:  # noqa: BLE001 — never let a probe crash a job
        return False


def install_runtime(runtime: str, root: Path | None = None, log=None) -> bool:
    """Install one engine CLI via npm; returns True when it is detected afterwards."""
    spec = SPECS.get(runtime)
    if spec is None:
        _log(f"✗ 该底座不支持页面安装：{runtime}", log)
        return False
    npm = _find_npm()
    if not npm:
        _log("✗ 未找到 npm，请先安装 Node.js（含 npm）", log)
        return False
    node_ok, detail = _node_ok_for(runtime)
    if not node_ok:
        _log(f"✗ {detail}", log)
        return False
    version = (_setting(spec.version_env, root) if spec.version_env else "") or spec.default_version
    target = f"{spec.package}@{version}" if version else spec.package
    registry = (_setting("EASEL_DSH_REGISTRY", root) if spec.registry else "") or spec.registry
    prefix = _install_prefix(npm)
    argv = [npm, "install", "-g", target, f"--prefix={prefix}",
            "--no-audit", "--no-fund", "--loglevel=warn"]
    if registry:
        argv.append(f"--registry={registry}")
    _log(f"正在安装 {target} ...", log)
    try:
        result = subprocess.run(argv, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=INSTALL_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as error:
        _log(f"✗ 安装失败：{type(error).__name__}", log)
        return False
    if result.returncode != 0:
        lines = [line.strip() for line in (result.stderr or result.stdout or "").splitlines() if line.strip()]
        _log("✗ 安装失败：" + (" | ".join(lines[-2:]) or f"npm exit {result.returncode}"), log)
        return False
    _prepend_path(str(_global_bin_dir(prefix)))
    if not _runtime_installed(runtime):
        _log("⚠ 安装完成但未能检测到 CLI，请检查 PATH 后点击「重新读取」", log)
        return False
    _log(f"✓ {target} 安装完成，请点击「重新读取」后选择该底座", log)
    return True


def uninstall_runtime(runtime: str, root: Path | None = None, log=None) -> bool:
    """Uninstall one engine CLI via npm; returns True when it is no longer detected."""
    spec = SPECS.get(runtime)
    if spec is None:
        _log(f"✗ 该底座不支持页面卸载：{runtime}", log)
        return False
    npm = _find_npm()
    if not npm:
        _log("✗ 未找到 npm，无法卸载", log)
        return False
    candidates: list[Path] = []

    def add(value: str | Path | None) -> None:
        if value is None:
            return
        candidate = Path(value)
        if candidate not in candidates:
            candidates.append(candidate)

    add(_npm_prefix(npm))
    add(Path.home() / ".npm-global")
    add(_prefix_from_executable(runtime))
    targets = [prefix for prefix in candidates if _package_dir(prefix, spec.package).is_dir()]
    if not targets:
        targets = [Path(_npm_prefix(npm) or (Path.home() / ".npm-global"))]
    for prefix in targets:
        argv = [npm, "uninstall", "-g", spec.package, f"--prefix={prefix}",
                "--no-audit", "--no-fund", "--loglevel=warn"]
        _log(f"正在卸载 {spec.package}（{prefix}）...", log)
        try:
            result = subprocess.run(argv, capture_output=True, text=True,
                                    encoding="utf-8", errors="replace", timeout=UNINSTALL_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired) as error:
            _log(f"✗ 卸载失败：{type(error).__name__}", log)
            continue
        if result.returncode != 0:
            lines = [line.strip() for line in (result.stderr or result.stdout or "").splitlines() if line.strip()]
            _log("✗ 卸载失败：" + (" | ".join(lines[-2:]) or f"npm exit {result.returncode}"), log)
    if _runtime_installed(runtime):
        _log("⚠ 卸载命令已执行，但仍检测到 CLI（可能安装在其它前缀或仍在 PATH 中），请手动检查", log)
        return False
    _log(f"✓ {spec.package} 已卸载", log)
    return True
