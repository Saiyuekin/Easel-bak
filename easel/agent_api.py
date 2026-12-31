"""Agent API：面向 dsh 插件（dsh-plugin-easel）及外部 agent 的 token 保护接口。

所有路由挂在 ``/api/agent`` 下，要求请求头 ``X-Easel-Token`` 与 ``EASEL_AGENT_TOKEN``
（进程环境或项目 ``.env``）一致；未配置 token 时一律 503（fail-closed）。

实现上直接复用 ``web.app`` 的既有处理函数与读写函数（懒加载 ``web.app`` 模块），
不重写业务逻辑，也不改既有前端路由的行为。
"""
from __future__ import annotations

import hmac
import importlib
import os
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from easel.paths import PROJECT_ROOT, _dotenv_value
from easel.platforms import PLATFORMS, platform_spec

TOKEN_ENV = "EASEL_AGENT_TOKEN"


def configured_token() -> str:
    """Read the agent token from the process env first, then the project .env."""
    value = os.environ.get(TOKEN_ENV, "").strip()
    if value:
        return value
    return _dotenv_value(TOKEN_ENV, PROJECT_ROOT).strip()


def require_agent_token(x_easel_token: str | None = Header(default=None, alias="X-Easel-Token")) -> None:
    expected = configured_token()
    if not expected:
        raise HTTPException(
            503,
            "Easel agent API 未启用：请先设置 EASEL_AGENT_TOKEN（可运行 easel-dsh install-token 生成）",
        )
    if not x_easel_token or not hmac.compare_digest(x_easel_token, expected):
        raise HTTPException(401, "Easel agent token 缺失或错误（请求头 X-Easel-Token）")


router = APIRouter(prefix="/api/agent", tags=["agent"], dependencies=[Depends(require_agent_token)])


def _wa():
    """Lazily import web.app so module-level globals (OUTPUTS_DIR monkeypatches) stay shared."""
    return importlib.import_module("web.app")


# ───────────────────────── request models ─────────────────────────


class LoginBody(BaseModel):
    restart: bool = False


class SmsBody(BaseModel):
    code: str


class CredentialsBody(BaseModel):
    appId: str = ""
    appSecret: str = ""
    name: str = ""
    author: str = ""


class ScheduleBody(BaseModel):
    title: str
    date: str
    platform: str = ""
    time: str = ""
    status: str = "idea"
    note: str = ""
    kind: str = "content"
    url: str = ""
    source: str = "chat"
    event_type: str = ""
    end_date: str = ""


class IdeaBody(BaseModel):
    title: str
    note: str = ""
    source: str = ""
    source_url: str | None = None
    status: str = "pending"


class PersonaFileBody(BaseModel):
    filename: str
    content: str


class ProfileBuildBody(BaseModel):
    name: str
    form: dict[str, Any] = Field(default_factory=dict)


class PublishPrepareBody(BaseModel):
    platform: str
    title: str = ""
    body: str = ""
    tags: str = ""
    media: list[str] = Field(default_factory=list)
    draft: bool = False


class PublishSubmitBody(BaseModel):
    title: str = ""
    body: str = ""
    tags: str = ""
    media: list[str] = Field(default_factory=list)
    persona: str = ""
    draft: bool = False


class ManualExportBody(BaseModel):
    title: str = ""
    body: str = ""
    tags: str = ""
    media: list[str] = Field(default_factory=list)
    reviewed: bool = False


class EnvInstallBody(BaseModel):
    id: str


# ───────────────────────── status ─────────────────────────


@router.get("/status")
async def agent_status():
    wa = _wa()
    try:
        status = await wa.api_status()
    except Exception:
        status = {"gateway": False, "transport": "unknown", "runtime": "unknown", "skills": [], "personas": []}
    skills = status.get("skills") or []
    personas = status.get("personas") or []
    try:
        outputs_count = len(wa.get_output_tree())
    except Exception:
        outputs_count = 0
    try:
        accounts = await wa.api_accounts()
    except Exception:
        accounts = []
    return {
        "ok": True,
        "engine": "easel",
        "gateway": bool(status.get("gateway")),
        "transport": status.get("transport", ""),
        "runtime": status.get("runtime", ""),
        "skillsCount": len(skills),
        "personas": [p.get("name") for p in personas if isinstance(p, dict)],
        "outputsCount": outputs_count,
        "channels": {
            "total": len(accounts),
            "loggedIn": sum(1 for a in accounts if isinstance(a, dict) and a.get("loggedIn")),
        },
    }


# ───────────────────────── channels / accounts ─────────────────────────


@router.get("/platforms")
async def agent_platforms():
    wa = _wa()
    runners = getattr(wa, "LOGIN_RUNNERS", {})
    rows = []
    for spec in PLATFORMS:
        cfg = runners.get(spec["id"], {})
        logged = bool(cfg) and bool(wa._account_logged_in(spec["id"], cfg))
        row = dict(spec)
        row["loggedIn"] = logged
        row["channelName"] = cfg.get("name", spec["label"])
        rows.append(row)
    return rows


@router.get("/platforms/{platform}")
async def agent_platform(platform: str):
    wa = _wa()
    spec = platform_spec(platform)
    cfg = getattr(wa, "LOGIN_RUNNERS", {}).get(platform)
    if spec is None and cfg is None:
        raise HTTPException(404, "未知平台")
    data = dict(spec or {"id": platform, "label": cfg.get("name", platform)})
    if cfg:
        data.update({
            "label": cfg.get("name", data.get("label", platform)),
            "loggedIn": bool(wa._account_logged_in(platform, cfg)),
            "note": cfg.get("note", ""),
            "backend": cfg.get("backend", ""),
        })
    else:
        data.setdefault("loggedIn", False)
    return data


@router.get("/channels")
async def agent_channels():
    return await _wa().api_accounts()


@router.post("/channels/{platform}/login")
async def agent_channel_login(platform: str, body: LoginBody | None = None):
    return await _wa().api_login_start(platform, restart=bool(body.restart) if body else False)


@router.get("/channels/{platform}/login/status")
async def agent_channel_login_status(platform: str):
    return await _wa().api_login_status(platform)


@router.post("/channels/{platform}/login/sms")
async def agent_channel_login_sms(platform: str, body: SmsBody):
    wa = _wa()
    return await wa.api_login_sms(platform, wa.SmsCodeRequest(code=body.code))


@router.get("/channels/{platform}/credentials")
async def agent_channel_credentials(platform: str):
    return await _wa().api_get_credentials(platform)


@router.post("/channels/{platform}/credentials")
async def agent_channel_save_credentials(platform: str, body: CredentialsBody):
    wa = _wa()
    return await wa.api_save_credentials(platform, wa.WechatCredentials(**body.model_dump()))


@router.get("/channels/{platform}/whoami")
async def agent_channel_whoami(platform: str, force: bool = False):
    return await _wa().api_account_whoami(platform, force)


@router.post("/channels/{platform}/logout")
async def agent_channel_logout(platform: str):
    return await _wa().api_logout(platform)


# ───────────────────────── discover / trends ─────────────────────────


@router.get("/trends")
async def agent_trends(platforms: str | None = None, limit: int = 12):
    return await _wa().api_trends(platforms, limit)


async def _trend_update(payload: dict):
    wa = _wa()
    try:
        return await wa.asyncio.to_thread(
            wa.trend_management.update, wa.PROJECT_ROOT, wa.read_settings(wa.ENV_FILE), payload)
    except wa.TrendConfigError as error:
        raise HTTPException(400, str(error)) from None
    except HTTPException:
        raise
    except Exception as error:  # noqa: BLE001 — surface a stable message, keep config intact
        raise HTTPException(409, f"数据源配置保存失败：{error}") from None


@router.get("/trends/sources")
async def agent_trend_sources():
    wa = _wa()
    try:
        data = await wa.asyncio.to_thread(
            wa.trend_management.describe, wa.PROJECT_ROOT, wa.read_settings(wa.ENV_FILE))
    except Exception:
        raise HTTPException(409, "无法读取数据源管理配置，请修复本地配置文件后重试") from None
    return {"version": 1, "sources": data.get("sources", []), "scripts": data.get("scripts", []),
            "warnings": data.get("warnings", [])}


@router.post("/trends/sources")
async def agent_trend_source_add(payload: dict):
    body = dict(payload or {})
    body.pop("action", None)
    if not isinstance(body.get("type"), str) or body["type"] not in ("rss", "http", "python"):
        raise HTTPException(400, "type 必须是 rss / http / python")
    return await _trend_update({"action": "add", **body})


@router.put("/trends/sources/{source_id}")
async def agent_trend_source_toggle(source_id: str, payload: dict):
    enabled = payload.get("enabled") if isinstance(payload, dict) else None
    if type(enabled) is not bool:
        raise HTTPException(400, "enabled 必须是布尔值")
    return await _trend_update({"action": "toggle", "id": source_id, "enabled": enabled})


@router.delete("/trends/sources/{source_id}")
async def agent_trend_source_delete(source_id: str):
    return await _trend_update({"action": "delete", "id": source_id})


# ───────────────────────── planning / ideas + schedule ─────────────────────────


@router.get("/ideas")
async def agent_ideas_list():
    return await _wa().api_ideas_list()


@router.post("/ideas")
async def agent_ideas_create(body: IdeaBody):
    wa = _wa()
    return await wa.api_ideas_create(wa.IdeaItem(**body.model_dump()))


@router.put("/ideas/{idea_id}")
async def agent_ideas_update(idea_id: str, body: IdeaBody):
    wa = _wa()
    return await wa.api_ideas_update(idea_id, wa.IdeaItem(**body.model_dump()))


@router.delete("/ideas/{idea_id}")
async def agent_ideas_delete(idea_id: str):
    return await _wa().api_ideas_delete(idea_id)


@router.get("/schedule")
async def agent_schedule_list():
    return await _wa().api_schedule_list()


@router.get("/schedule/context")
async def agent_schedule_context(days: int = 14):
    return await _wa().api_schedule_context(days)


@router.post("/schedule")
async def agent_schedule_create(body: ScheduleBody):
    wa = _wa()
    return await wa.api_schedule_create(wa.ScheduleItem(**body.model_dump()))


@router.put("/schedule/{item_id}")
async def agent_schedule_update(item_id: str, body: ScheduleBody):
    wa = _wa()
    return await wa.api_schedule_update(item_id, wa.ScheduleItem(**body.model_dump()))


@router.delete("/schedule/{item_id}")
async def agent_schedule_delete(item_id: str):
    return await _wa().api_schedule_delete(item_id)


# ───────────────────────── publish ─────────────────────────


def _media_paths(wa, media: list[str]) -> tuple[list[str], list[str], list[str]]:
    """Resolve relative output paths into (images, videos, errors) absolute paths."""
    imgs: list[str] = []
    vids: list[str] = []
    errors: list[str] = []
    for rel in media or []:
        try:
            full = wa._safe_output_path(rel)
        except HTTPException as error:
            errors.append(f"媒体路径无效：{rel}（{error.detail}）")
            continue
        ext = full.suffix.lower()
        if ext in wa.VIDEO_EXTS:
            vids.append(str(full))
        elif ext in wa.IMAGE_EXTS:
            imgs.append(str(full))
        else:
            errors.append(f"不支持的媒体类型：{rel}")
    return imgs, vids, errors


@router.get("/publishing-policy")
async def agent_publishing_policy():
    return _wa().api_publishing_policy()


@router.post("/publish/prepare")
async def agent_publish_prepare(body: PublishPrepareBody):
    wa = _wa()
    spec = platform_spec(body.platform)
    cfg = getattr(wa, "LOGIN_RUNNERS", {}).get(body.platform)
    if spec is None or cfg is None:
        raise HTTPException(404, "未知平台")
    errors: list[str] = []
    warnings: list[str] = []
    name = cfg.get("name", body.platform)
    if cfg.get("backend") == "unsupported":
        errors.append(f"{name} 暂不支持一键发布")
    title = (body.title or "").strip()
    text = (body.body or "").strip()
    if not title and not text:
        errors.append("标题/正文不能为空")
    title_limit = spec.get("titleLimit")
    body_limit = spec.get("bodyLimit")
    if title_limit and len(title) > title_limit:
        errors.append(f"标题超过平台上限：{len(title)}/{title_limit} 字")
    if body_limit and len(text) > body_limit:
        errors.append(f"正文超过平台上限：{len(text)}/{body_limit} 字")
    if body.draft and body.platform != "toutiao":
        errors.append("此平台不支持存草稿（仅今日头条）")
    imgs, vids, media_errors = _media_paths(wa, body.media)
    errors.extend(media_errors)
    if spec.get("mediaRequired") and not imgs and not vids:
        errors.append(f"{name} 需附带图片或视频")
    if imgs and vids:
        errors.append("同一条内容不能同时发图片和视频，请二选一")
    if spec.get("videoOnly") and not vids:
        errors.append(f"{name} 只能发视频，请附带一个视频文件")
    if body.platform == "wechat-oa":
        try:
            if wa._mp_login_status().get("state") != "success":
                warnings.append("公众号后台未登录：请先在账号页扫码登录公众号后台")
        except Exception:
            pass
    logged_in = bool(wa._account_logged_in(body.platform, cfg))
    if not logged_in:
        warnings.append(f"尚未登录 {name} 账号，发布前需要先登录")
    return {
        "ok": not errors,
        "platform": spec,
        "errors": errors,
        "warnings": warnings,
        "loggedIn": logged_in,
        "titleLength": len(title),
        "bodyLength": len(text),
        "media": {"images": len(imgs), "videos": len(vids)},
    }


@router.post("/publish/{platform}")
async def agent_publish_submit(platform: str, body: PublishSubmitBody):
    wa = _wa()
    return await wa.api_publish(platform, wa.PublishRequest(**body.model_dump()))


@router.get("/publish/{platform}/status")
async def agent_publish_status(platform: str):
    return await _wa().api_publish_status(platform)


@router.post("/publish/{platform}/sms")
async def agent_publish_sms(platform: str, body: SmsBody):
    wa = _wa()
    return await wa.api_publish_sms(platform, wa.SmsCodeRequest(code=body.code))


@router.post("/manual-publish/{platform}/export")
async def agent_manual_export(platform: str, body: ManualExportBody):
    wa = _wa()
    return wa.api_manual_publish_export(platform, wa.ManualPublishRequest(**body.model_dump()))


# ───────────────────────── library / outputs ─────────────────────────


@router.get("/outputs")
async def agent_outputs():
    return _wa().get_output_tree()


@router.get("/output")
async def agent_output_read(path: str):
    return await _wa().api_output(path)


@router.delete("/output")
async def agent_output_delete(path: str):
    return await _wa().api_output_delete(path)


# ───────────────────────── profile / persona ─────────────────────────


@router.get("/personas")
async def agent_personas():
    return await _wa().api_personas()


@router.get("/personas/{name}")
async def agent_persona_detail(name: str):
    wa = _wa()
    files = await wa.api_persona_files(name)
    text = wa.load_profile_text(name)
    return {"name": name, "content": text or "", "files": files.get("files", [])}


@router.put("/personas/{name}/file")
async def agent_persona_file_save(name: str, body: PersonaFileBody):
    wa = _wa()
    return await wa.api_persona_file_save(name, wa.PersonaFileRequest(**body.model_dump()))


@router.delete("/personas/{name}")
async def agent_persona_delete(name: str):
    return await _wa().api_persona_delete(name)


@router.post("/profile/build")
async def agent_profile_build(body: ProfileBuildBody):
    wa = _wa()
    return await wa.api_profile_build(wa.ProfileBuildRequest(name=body.name, form=body.form))


@router.get("/profile/build/status/{name}")
async def agent_profile_build_status(name: str):
    return await _wa().api_profile_build_status(name)


# ───────────────────────── analytics ─────────────────────────


@router.get("/analytics/platforms")
async def agent_analytics_platforms():
    return await _wa().api_analytics_platforms()


@router.get("/analytics/{platform}")
async def agent_analytics(platform: str):
    return await _wa().api_analytics(platform)


# ───────────────────────── ops / env ─────────────────────────


@router.get("/env/tools")
async def agent_env_tools(refresh: bool = False):
    return await _wa().api_env_tools(refresh)


@router.post("/env/install")
async def agent_env_install(body: EnvInstallBody):
    wa = _wa()
    return await wa.api_env_install(wa.EnvInstallRequest(id=body.id))


@router.get("/env/job/{job_id}")
async def agent_env_job(job_id: str):
    return await _wa().api_env_job(job_id)
