"""Install / update / uninstall harness CLIs from Easel Web settings.

Wraps the global npm commands shown in each engine's install hint so users can
install, update or remove an engine CLI from the settings page instead of a
shell:

    npm install -g @deepseek-ai/dsh@latest --registry=https://registry.npmjs.org
    npm install -g @opencode/cli@latest
    npm install -g @openai/codex@latest

Installs and updates always target the npm ``latest`` dist-tag; setting
``EASEL_DSH_VERSION`` pins an exact dsh version instead. Version checks read
the installed manifest and the registry's ``latest`` dist-tag (cached).

Only engines whose CLI is a global npm package are installable here; Hermes
and the generic ACP slot keep their manual setup instructions.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

OFFICIAL_REGISTRY = "https://registry.npmjs.org"
INSTALL_TIMEOUT = 600
UNINSTALL_TIMEOUT = 120
VERSION_CHECK_TIMEOUT = 10
LATEST_TTL = 600
LATEST_FAILURE_TTL = 60


@dataclass(frozen=True)
class PackageSpec:
    runtime: str
    package: str
    version_env: str = ""
    registry: str = ""


SPECS: dict[str, PackageSpec] = {
    "deepseek": PackageSpec("deepseek", "@deepseek-ai/dsh",
                            version_env="EASEL_DSH_VERSION", registry=OFFICIAL_REGISTRY),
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


def _version_parts(value: str) -> tuple[tuple[int, int, int], list[str]] | None:
    text = value.strip().lstrip("vV").split("+", 1)[0]
    main, separator, pre = text.partition("-")
    numbers = main.split(".")
    if len(numbers) < 3:
        return None
    try:
        core = (int(numbers[0]), int(numbers[1]), int(numbers[2]))
    except ValueError:
        return None
    return core, pre.split(".") if separator and pre else []


def compare_versions(left: str, right: str) -> int:
    """Semver precedence: -1 / 0 / 1; unparsable values fall back to string order."""
    parsed_left, parsed_right = _version_parts(left), _version_parts(right)
    if parsed_left is None or parsed_right is None:
        return (left > right) - (left < right)
    core_a, pre_a = parsed_left
    core_b, pre_b = parsed_right
    if core_a != core_b:
        return 1 if core_a > core_b else -1
    if not pre_a and not pre_b:
        return 0
    if not pre_a:
        return 1
    if not pre_b:
        return -1
    for part_a, part_b in zip(pre_a, pre_b):
        if part_a == part_b:
            continue
        if part_a.isdigit() and part_b.isdigit():
            return 1 if int(part_a) > int(part_b) else -1
        if part_a.isdigit() != part_b.isdigit():
            return -1 if part_a.isdigit() else 1  # numeric identifiers have lower precedence
        return 1 if part_a > part_b else -1
    if len(pre_a) == len(pre_b):
        return 0
    return 1 if len(pre_a) > len(pre_b) else -1


_LATEST_CACHE: dict[str, tuple[float, str | None, str | None]] = {}


def _registry_url(spec: PackageSpec, root: Path | None) -> str:
    registry = OFFICIAL_REGISTRY
    if spec.registry:
        registry = (_setting("EASEL_DSH_REGISTRY", root) if spec.runtime == "deepseek" else "") or spec.registry
    return registry.rstrip("/")


def latest_version(runtime: str, *, refresh: bool = False, root: Path | None = None) -> str | None:
    """Latest published version from the registry's ``latest`` dist-tag (cached)."""
    spec = SPECS.get(runtime)
    if spec is None:
        return None
    now = time.time()
    cached = _LATEST_CACHE.get(runtime)
    if not refresh and cached is not None:
        ttl = LATEST_TTL if cached[1] else LATEST_FAILURE_TTL
        if now - cached[0] < ttl:
            if cached[2]:
                raise RuntimeError(cached[2])
            return cached[1]
    url = f"{_registry_url(spec, root)}/{spec.package}/latest"
    try:
        request = urllib.request.Request(url, headers={
            "Accept": "application/json", "User-Agent": "easel-harness-manager"})
        with urllib.request.urlopen(request, timeout=VERSION_CHECK_TIMEOUT) as response:
            data = json.loads(response.read().decode("utf-8", errors="replace"))
        version = data.get("version") if isinstance(data, dict) else None
        if not isinstance(version, str) or not version.strip():
            raise ValueError("missing version")
        version = version.strip()
    except Exception as error:  # noqa: BLE001 — network/protocol failures are user-facing status
        message = f"无法获取最新版本（{type(error).__name__}）"
        _LATEST_CACHE[runtime] = (now, None, message)
        raise RuntimeError(message) from error
    _LATEST_CACHE[runtime] = (now, version, None)
    return version


def installed_version(runtime: str) -> str | None:
    """Version from the installed npm package manifest, searching known prefixes."""
    spec = SPECS.get(runtime)
    if spec is None:
        return None
    candidates: list[Path] = []

    def add(value: str | Path | None) -> None:
        if value is None:
            return
        candidate = Path(value)
        if candidate not in candidates:
            candidates.append(candidate)

    add(_prefix_from_executable(runtime))
    npm = _find_npm()
    if npm:
        add(_npm_prefix(npm))
    add(Path.home() / ".npm-global")
    for prefix in candidates:
        manifest = _package_dir(prefix, spec.package) / "package.json"
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        version = data.get("version") if isinstance(data, dict) else None
        if isinstance(version, str) and version.strip():
            return version.strip()
    return None


def version_status(runtime: str, *, refresh: bool = False,
                   root: Path | None = None) -> dict:
    """Installed vs latest published version for one installable engine."""
    spec = SPECS.get(runtime)
    if spec is None:
        raise ValueError(f"unsupported runtime: {runtime}")
    installed = installed_version(runtime)
    try:
        latest = latest_version(runtime, refresh=refresh, root=root)
        error = None
    except RuntimeError as exception:
        latest, error = None, str(exception)
    update_available = bool(installed and latest and compare_versions(latest, installed) > 0)
    return {"runtime": runtime, "package": spec.package, "installedVersion": installed,
            "latestVersion": latest, "updateAvailable": update_available, "error": error}


def _install_target(spec: PackageSpec, root: Path | None) -> str:
    """Default to the ``latest`` dist-tag; EASEL_DSH_VERSION pins an exact dsh version."""
    version = (_setting(spec.version_env, root) if spec.version_env else "").strip()
    return f"{spec.package}@{version}" if version else f"{spec.package}@latest"


def _change_package(runtime: str, action: str, root: Path | None, log) -> bool:
    verb = "更新" if action == "update" else "安装"
    spec = SPECS.get(runtime)
    if spec is None:
        _log(f"✗ 该底座不支持页面{verb}：{runtime}", log)
        return False
    npm = _find_npm()
    if not npm:
        _log("✗ 未找到 npm，请先安装 Node.js（含 npm）", log)
        return False
    node_ok, detail = _node_ok_for(runtime)
    if not node_ok:
        _log(f"✗ {detail}", log)
        return False
    if action == "update" and not _runtime_installed(runtime):
        _log(f"✗ 未检测到已安装的 {spec.package}，请先安装", log)
        return False
    target = _install_target(spec, root)
    registry = (_setting("EASEL_DSH_REGISTRY", root) if spec.registry else "") or spec.registry
    prefix = _install_prefix(npm)
    argv = [npm, "install", "-g", target, f"--prefix={prefix}",
            "--no-audit", "--no-fund", "--loglevel=warn"]
    if registry:
        argv.append(f"--registry={registry}")
    _log(f"正在{verb} {target} ...", log)
    try:
        result = subprocess.run(argv, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=INSTALL_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as error:
        _log(f"✗ {verb}失败：{type(error).__name__}", log)
        return False
    if result.returncode != 0:
        lines = [line.strip() for line in (result.stderr or result.stdout or "").splitlines() if line.strip()]
        _log(f"✗ {verb}失败：" + (" | ".join(lines[-2:]) or f"npm exit {result.returncode}"), log)
        return False
    _prepend_path(str(_global_bin_dir(prefix)))
    summary = next((line.strip() for line in reversed((result.stdout or "").splitlines()) if line.strip()), "")
    if summary:
        _log(summary[:200], log)
    if not _runtime_installed(runtime):
        _log(f"⚠ {verb}完成但未能检测到 CLI，请检查 PATH 后点击「重新读取」", log)
        return False
    if action == "update":
        current = installed_version(runtime)
        suffix = f"（当前版本 {current}）" if current else ""
        _log(f"✓ {spec.package} 更新完成{suffix}，请刷新页面；新会话将使用新版本", log)
    else:
        _log(f"✓ {target} 安装完成，请点击「重新读取」后选择该底座", log)
    return True


def install_runtime(runtime: str, root: Path | None = None, log=None) -> bool:
    """Install the latest engine CLI via npm; returns True when it is detected afterwards."""
    return _change_package(runtime, "install", root, log)


def update_runtime(runtime: str, root: Path | None = None, log=None) -> bool:
    """Update an installed engine CLI to the latest published version."""
    return _change_package(runtime, "update", root, log)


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
