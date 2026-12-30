"""DeepSeek Harness (dsh) integration through its ACP stdio server."""
from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping
from dataclasses import replace
from urllib.parse import urlsplit

from easel.dsh_model import KEY_ENV_NAME, ensure_patch, unified_model

from .acp import ACPAdapter
from .base import Descriptor, HarnessError, RunRequest
from .commands import deepseek_command


class DeepSeekAdapter(ACPAdapter):
    descriptor = Descriptor(
        "deepseek", "DeepSeek Harness", "ACP v1",
        "npm install -g @deepseek-ai/dsh（Node 24.22.3+）；在 设置 → 模型配置 → 对话与脚本 "
        "填写统一模型即可（自动同步到 dsh），详见 docs/agent-harnesses.md",
    )

    def launch_command(self) -> tuple[str, ...]:
        return deepseek_command()

    @staticmethod
    def _profile_env(env: Mapping[str, str]) -> dict[str, str]:
        """Pass only runtime necessities; provider secrets remain in dsh's own store."""
        allowed = {
            "PATH", "HOME", "USER", "LOGNAME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
            "TEMP", "TMP", "TMPDIR", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT",
            "LANG", "LC_ALL", "LC_CTYPE", "TERM", "COLORTERM", "PWD",
            "DSH_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR",
            "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
            "EASEL_ROOT", "EASEL_AGENT_RUNTIME", "REMOTION_PROJECT",
            "EASEL_PUBLISH_MODE", "EASEL_CALENDAR_AUTORECORD",
            "EASEL_MAX_SKILLS_IN_PROMPT", "EASEL_MAX_SKILLS_PROMPT_CHARS",
            "EASEL_OUTPUTS_DIR", "EASEL_DATA_DIR",
            "EASEL_DSH_MODEL_API_KEY",
        }
        proxy_names = {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"}
        safe = {}
        for key, value in env.items():
            normalized = key.upper()
            if normalized not in allowed:
                continue
            if normalized in proxy_names:
                try:
                    parsed = urlsplit(value)
                    if parsed.username is not None or parsed.password is not None:
                        continue
                except ValueError:
                    continue
            safe[key] = value
        return safe

    async def run(self, request: RunRequest, emit, ask, bind):
        # request.command is retained as a fake-process injection point for tests.
        raw_env = dict(request.env)
        if not raw_env.get(KEY_ENV_NAME):
            # The unified model key may live only in .env (e.g. automation/CLI runs).
            config = unified_model(request.cwd, raw_env)
            key = (config or {}).get("key") or raw_env.get("EASEL_DIRECT_API_KEY", "")
            if key:
                raw_env[KEY_ENV_NAME] = key
        command = request.command or self.launch_command()
        model = request.model
        if not request.command:
            try:
                patch = ensure_patch(request.cwd, raw_env, model_override=model)
            except OSError:
                patch = None
            if patch is not None:
                command = (*command, "--patch", str(patch))
                model = ""  # the generated patch already sets the model
        await super().run(replace(request, command=command, env=self._profile_env(raw_env), model=model),
                          emit, ask, bind)

    async def load_session(self, rpc, params, session_id: str, capabilities: dict) -> dict:
        # dsh implements the standard session/resume method and advertises
        # sessionCapabilities.resume, not the legacy session/load path.
        if not (capabilities.get("sessionCapabilities") or {}).get("resume"):
            raise HarnessError("DeepSeek Harness 不支持会话续接；请新建对话")
        result = await rpc.call("session/resume", {**params, "sessionId": session_id})
        if not isinstance(result, dict):
            raise HarnessError("DeepSeek Harness 未能恢复会话；不会自动新建或替换历史，请检查原生会话")
        if result.get("sessionId", session_id) != session_id:
            raise HarnessError("DeepSeek Harness 返回了不同的原生会话 ID，不会替换已有历史")
        return result

    async def set_model(self, rpc, result, session_id: str, model: str) -> None:
        # dsh exposes config options only; there is no session/set_model method.
        config_options = result.get("configOptions") or []
        model_option = next((option for option in config_options
                             if option.get("category") == "model"), None)
        if not model_option:
            raise HarnessError("DeepSeek Harness 未提供模型切换能力，请清空覆盖值使用 dsh 原生配置")
        await rpc.call("session/set_config_option", {
            "sessionId": session_id, "configId": model_option["id"], "value": model})


def _version_command(command: list[str]) -> list[str]:
    """Build the ``--version`` probe for a native dsh binary or a node + bin.js shim."""
    probe = list(command)
    if probe[-2:] == ["--profile", "acp"]:
        probe = probe[:-2]
    return [*probe, "--version"]


def available() -> bool:
    """Return whether dsh is installed without exposing CLI output or credentials."""
    try:
        command = list(deepseek_command())
    except (HarnessError, OSError):
        return False
    try:
        result = subprocess.run(
            _version_command(command), capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    # Node too old makes bin.js exit 0 silently (import.meta.main is undefined),
    # so require actual version output instead of trusting the exit code alone.
    return result.returncode == 0 and bool(result.stdout.strip())
