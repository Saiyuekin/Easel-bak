"""Notification delivery for automation runs using the notify.py skill script."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
NOTIFY_SCRIPT = PROJECT_ROOT / "skills" / "builtin" / "skill-publish-notify" / "scripts" / "notify.py"
WEBHOOK_CHANNELS = ("wecom", "feishu", "dingtalk", "slack", "generic")
ALL_CHANNELS = WEBHOOK_CHANNELS + ("telegram",)
DEFAULT_TEXT_LIMIT = 1800


def _read_setting(name: str, root: Path) -> str:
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


def resolve_notify(config: dict, root: Path) -> dict | None:
    """Turn a task's notify config into concrete delivery parameters, or None when disabled."""
    notify = config.get("notify") if isinstance(config, dict) else None
    if not isinstance(notify, dict):
        return None
    channel = str(notify.get("channel") or "").strip().lower()
    if channel not in ALL_CHANNELS:
        return None
    if channel == "telegram":
        token = str(notify.get("token") or "").strip() or _read_setting(
            str(notify.get("token_env") or "TELEGRAM_BOT_TOKEN"), root)
        chat_id = str(notify.get("chat_id") or "").strip() or _read_setting(
            str(notify.get("chat_id_env") or "TELEGRAM_CHAT_ID"), root)
        if not token or not chat_id:
            return None
        return {"channel": channel, "token": token, "chat_id": chat_id}
    webhook = str(notify.get("webhook") or "").strip()
    if not webhook:
        env_name = str(notify.get("webhook_env") or "EASEL_NOTIFY_WEBHOOK").strip()
        if env_name:
            webhook = _read_setting(env_name, root)
    if not webhook:
        return None
    resolved: dict[str, str] = {"channel": channel, "webhook": webhook}
    secret_env = str(notify.get("secret_env") or "").strip()
    if secret_env:
        secret = _read_setting(secret_env, root)
        if secret:
            resolved["secret"] = secret
    elif notify.get("secret"):
        resolved["secret"] = str(notify["secret"])
    return resolved


def clip_text(text: str, limit: int = DEFAULT_TEXT_LIMIT) -> str:
    text = (text or "").strip()
    if limit > 0 and len(text) > limit:
        return text[: max(0, limit - 24)].rstrip() + "\n\n…（内容较长，已截断）"
    return text


def send_notification(resolved: dict, title: str, text: str, *, timeout: int = 45) -> tuple[bool, str]:
    """Invoke notify.py to deliver a message; returns (ok, detail)."""
    channel = resolved.get("channel")
    if channel not in ALL_CHANNELS:
        return False, "未知通知渠道"
    argv = [sys.executable, str(NOTIFY_SCRIPT), "send", "--channel", channel,
            "--title", (title or "Easel 自动化")[:200], "--text", text or ""]
    if channel == "telegram":
        argv += ["--token", resolved["token"], "--chat-id", resolved["chat_id"]]
    else:
        argv += ["--webhook", resolved["webhook"]]
        if resolved.get("secret"):
            argv += ["--secret", resolved["secret"]]
    try:
        result = subprocess.run(argv, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, type(error).__name__
    if result.returncode == 0:
        return True, "ok"
    detail = (result.stderr or result.stdout or "").strip()
    return False, detail[-300:]
