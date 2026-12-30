"""easel doctor — 检查开发环境是否就绪。"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from easel.direct_api import DirectAPIError, api_config, read_settings

# 项目根目录（Easel/）
PROJECT_ROOT = Path(__file__).resolve().parents[2]

GREEN = "\033[0;32m"
RED = "\033[0;31m"
YELLOW = "\033[0;33m"
NC = "\033[0m"


def _check(label: str, ok: bool, detail: str = "") -> bool:
    status = f"{GREEN}OK{NC}" if ok else f"{RED}FAIL{NC}"
    print(f"  {label:<40s} {status}")
    if not ok and detail:
        print(f"    └─ {detail}")
    return ok


def _node_version_ok(runtime: str) -> bool:
    """Node 引擎下限与执行引擎绑定：dsh 0.4.0-rc.1 要求 ^24.22.3 || >=26.13.1。

    仅聊天 / 其它引擎只跑 Web 前端链路，沿用 setup 的 Web 下限（20.19+ / 22.12+）。
    """
    executable = shutil.which("node")
    if not executable:
        return False
    try:
        version = subprocess.run([executable, "-v"], capture_output=True, text=True,
                                 timeout=10).stdout.strip().lstrip("v")
        parts = version.split(".")
        major, minor, patch = (int(parts[0]), int(parts[1]), int(parts[2]))
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError):
        return False
    if runtime == "deepseek":
        return ((major == 24 and (minor > 22 or (minor == 22 and patch >= 3)))
                or (major == 26 and (minor > 13 or (minor == 13 and patch >= 1)))
                or major >= 27)
    return (major == 20 and minor >= 19) or (major == 22 and minor >= 12) or major >= 23


import subprocess  # noqa: E402  — 供 _node_version_ok 使用


def _python_version_ok() -> bool:
    import sys
    return sys.version_info >= (3, 10)


def _module_available(name: str) -> bool:
    try:
        __import__(name)
        return True
    except ImportError:
        return False


def _venv_available() -> bool:
    return _module_available("venv")


def _chromium_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as playwright:
            return Path(playwright.chromium.executable_path).is_file()
    except (ImportError, OSError, RuntimeError):
        return False


def _env_key_valid() -> bool:
    """Check .env 配置了可用的认证（仅聊天模式的静态检查）。

    以下任一通道满足即可：
    - EASEL_DIRECT_API_*（仅聊天模式）
    - 标准 API key：ANTHROPIC_API_KEY
    - Anthropic-compatible 服务：EASEL_LLM_API_KEY + EASEL_LLM_BASE_URL

    ping 才是权威连通性测试；这里只做静态配置存在性检查。
    """
    settings = read_settings(PROJECT_ROOT / ".env")
    if any(settings.get(name, "").strip() for name in (
            "EASEL_DIRECT_API_BASE_URL", "EASEL_DIRECT_API_MODEL", "EASEL_DIRECT_API_KEY")):
        try:
            api_config(settings)
            return True
        except DirectAPIError:
            return False
    env_file = PROJECT_ROOT / ".env"
    if not env_file.is_file():
        return False

    # 认证变量 → 是否已填入非占位值
    auth_vars: dict[str, str] = {}
    try:
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key, value = key.strip(), value.strip().strip('"').strip("'")
            if key in (
                "ANTHROPIC_API_KEY", "EASEL_LLM_API_KEY", "EASEL_LLM_BASE_URL",
                "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
                "OPENAI_API_KEY", "OPENAI_BASE_URL",
                "OPENAI_MAAS_API_KEY", "OPENAI_MAAS_ENDPOINT",
            ):
                auth_vars[key] = value
    except OSError:
        return False

    def _set(name: str) -> bool:
        v = auth_vars.get(name, "")
        return bool(v) and "REPLACE_ME" not in v

    # 标准 key 通道
    if _set("ANTHROPIC_API_KEY"):
        return True
    # Anthropic-compatible 服务：key + base_url 同时配好
    if _set("EASEL_LLM_API_KEY") and _set("EASEL_LLM_BASE_URL"):
        return True
    if _set("ANTHROPIC_AUTH_TOKEN") and _set("ANTHROPIC_BASE_URL"):
        return True
    if _set("OPENAI_API_KEY"):
        return True
    if _set("OPENAI_MAAS_API_KEY") and _set("OPENAI_MAAS_ENDPOINT"):
        return True
    return False


def cmd_doctor(_args) -> int:
    print("Easel — 环境检查\n")
    all_ok = True
    settings = read_settings(PROJECT_ROOT / ".env")
    from easel import harnesses
    from easel.paths import outputs_dir
    runtime = harnesses.settings(outputs_dir(PROJECT_ROOT), settings)["runtime"]
    direct = runtime == "api"
    print("  对话模式：" + ("API 直连" if direct else runtime))
    if not direct:
        descriptor = harnesses.describe(runtime)
        all_ok &= _check(f"{runtime} CLI", descriptor["installed"], descriptor["install_hint"])
        print("  原生认证和模型可用性请运行 easel ping 验证；不读取或迁移凭证")

    # 1. Runtime prerequisites
    all_ok &= _check("Python >= 3.10", _python_version_ok(),
                      "请安装 Python 3.10 或更高版本")
    all_ok &= _check("Python venv module", _venv_available(),
                      "Debian/Ubuntu 请安装 python3-venv")
    node_floor = "24.22.3" if runtime == "deepseek" else "20.19"
    has_node = shutil.which("node") is not None
    node_ok = _node_version_ok(runtime)
    node_detail = (f"请安装 Node.js >= {node_floor}: https://nodejs.org/" if not has_node
                   else f"Node.js 版本不满足当前执行引擎要求，请升级到 >= {node_floor}: https://nodejs.org/")
    all_ok &= _check(f"Node.js >= {node_floor}", node_ok, node_detail)
    all_ok &= _check("FFmpeg", shutil.which("ffmpeg") is not None,
                      "媒体处理需要 FFmpeg；请安装后重试")

    for module in ("fastapi", "uvicorn", "sse_starlette", "multipart"):
        all_ok &= _check(f"Python package: {module}", _module_available(module),
                          "运行 pip install -e . 安装 Easel 运行依赖")

    frontend_ready = (PROJECT_ROOT / "web" / "frontend" / "dist" / "index.html").is_file()
    all_ok &= _check("Web frontend build", frontend_ready,
                      "运行 cd web/frontend && npm ci && npm run build")
    all_ok &= _check("Playwright Chromium", _chromium_available(),
                      "运行 python3 -m playwright install chromium")

    if direct:
        try:
            base, model, _key = api_config(settings)
            all_ok &= _check(f"API 配置 ({model})", True)
        except DirectAPIError as error:
            all_ok &= _check("API 配置", False, str(error))

    # 2. Key project files
    key_files = [
        ("skills/builtin/", PROJECT_ROOT / "skills" / "builtin"),
        ("agents/workspace/AGENTS.md", PROJECT_ROOT / "agents" / "workspace" / "AGENTS.md"),
    ]
    for label, path in key_files:
        all_ok &= _check(label, path.exists())

    print()
    if all_ok:
        print(f"{GREEN}✓ 环境就绪{NC} — 运行 python -m easel ping 验证连通性")
    else:
        print(f"{YELLOW}⚠ 有未满足项{NC} — 请按上述提示修复后重试")

    return 0 if all_ok else 1
