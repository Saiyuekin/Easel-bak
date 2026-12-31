"""`/api/agent/*`（Agent API，供 dsh 插件等外部 agent 调用）行为测试。

覆盖：token 门禁（503/401/200）、状态、平台/频道、热点源、选题与日历 CRUD、
发布预检与提交（monkeypatch 替身，不触真实发布）、内容库、画像、分析、环境接口。
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from easel import agent_api
from easel.platforms import PLATFORMS, platform_spec
from web import app as web

TOKEN = "test-agent-token"
H = {"X-Easel-Token": TOKEN}
BASE = "http://127.0.0.1:7860"
LOOPBACK = ("127.0.0.1", 51234)


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("EASEL_AGENT_TOKEN", TOKEN)
    outputs = tmp_path / "outputs"
    outputs.mkdir()
    monkeypatch.setattr(web, "OUTPUTS_DIR", outputs)
    monkeypatch.setattr(web, "SCHEDULE_FILE", outputs / "_schedule.json")
    monkeypatch.setattr(web, "IDEAS_FILE", outputs / "_ideas.json")
    return TestClient(web.app, base_url=BASE, client=LOOPBACK)


# ───────────────────────── token gate ─────────────────────────


def test_token_required_when_unconfigured(client, monkeypatch):
    monkeypatch.setattr(agent_api, "configured_token", lambda: "")
    response = client.get("/api/agent/status", headers=H)
    assert response.status_code == 503
    assert "EASEL_AGENT_TOKEN" in response.json()["detail"]


def test_token_required_when_missing_or_wrong(client):
    assert client.get("/api/agent/status").status_code == 401
    assert client.get("/api/agent/status", headers={"X-Easel-Token": "wrong"}).status_code == 401


def test_status_summarizes_engine(client, monkeypatch):
    async def fake_status():
        return {"gateway": True, "transport": "deepseek", "runtime": "deepseek",
                "skills": [{"name": "a"}, {"name": "b"}, {"name": "c"}],
                "personas": [{"name": "美食号"}, {"name": "职场号"}]}

    async def fake_accounts():
        return [{"platform": "xiaohongshu", "loggedIn": True}, {"platform": "douyin", "loggedIn": False}]

    monkeypatch.setattr(web, "api_status", fake_status)
    monkeypatch.setattr(web, "api_accounts", fake_accounts)
    monkeypatch.setattr(web, "get_output_tree", lambda: [{"name": "proj"}])
    response = client.get("/api/agent/status", headers=H)
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["gateway"] is True and body["runtime"] == "deepseek"
    assert body["skillsCount"] == 3
    assert body["personas"] == ["美食号", "职场号"]
    assert body["outputsCount"] == 1
    assert body["channels"] == {"total": 2, "loggedIn": 1}


# ───────────────────────── channels ─────────────────────────


def test_platforms_include_specs_and_login_state(client, monkeypatch):
    monkeypatch.setattr(web, "_account_logged_in", lambda pf, cfg: pf == "xiaohongshu")
    response = client.get("/api/agent/platforms", headers=H)
    assert response.status_code == 200
    rows = response.json()
    assert len(rows) == len(PLATFORMS) == 10
    xhs = next(x for x in rows if x["id"] == "xiaohongshu")
    assert xhs["loggedIn"] is True and xhs["mediaRequired"] is True and xhs["titleLimit"] == 20
    douyin = next(x for x in rows if x["id"] == "douyin")
    assert douyin["loggedIn"] is False and douyin["videoOnly"] is True
    assert next(x for x in rows if x["id"] == "toutiao")["draft"] is True


def test_platform_detail_and_unknown(client, monkeypatch):
    monkeypatch.setattr(web, "_account_logged_in", lambda pf, cfg: False)
    detail = client.get("/api/agent/platforms/zhihu", headers=H)
    assert detail.status_code == 200 and detail.json()["label"] == "知乎"
    assert client.get("/api/agent/platforms/nope", headers=H).status_code == 404


def test_channels_and_login_bridge(client, monkeypatch):
    async def fake_accounts():
        return [{"platform": "xiaohongshu", "name": "小红书", "loggedIn": True}]

    async def fake_login_start(platform, restart=False):
        return {"mode": "qr", "state": "starting", "restart": restart}

    async def fake_login_status(platform):
        return {"mode": "qr", "state": "qr_ready"}

    async def fake_login_sms(platform, req):
        return {"ok": True, "code": req.code}

    async def fake_whoami(platform, force):
        return {"loggedIn": True, "name": "测试号"}

    async def fake_logout(platform):
        return {"ok": True, "deleted": ["profile"]}

    monkeypatch.setattr(web, "api_accounts", fake_accounts)
    monkeypatch.setattr(web, "api_login_start", fake_login_start)
    monkeypatch.setattr(web, "api_login_status", fake_login_status)
    monkeypatch.setattr(web, "api_login_sms", fake_login_sms)
    monkeypatch.setattr(web, "api_account_whoami", fake_whoami)
    monkeypatch.setattr(web, "api_logout", fake_logout)

    assert client.get("/api/agent/channels", headers=H).json()[0]["platform"] == "xiaohongshu"
    started = client.post("/api/agent/channels/xiaohongshu/login", headers=H, json={"restart": True}).json()
    assert started == {"mode": "qr", "state": "starting", "restart": True}
    assert client.get("/api/agent/channels/xiaohongshu/login/status", headers=H).json()["state"] == "qr_ready"
    assert client.post("/api/agent/channels/douyin/login/sms", headers=H, json={"code": "123456"}).json()["code"] == "123456"
    assert client.get("/api/agent/channels/xiaohongshu/whoami", headers=H).json()["loggedIn"] is True
    assert client.post("/api/agent/channels/xiaohongshu/logout", headers=H).json()["ok"] is True


# ───────────────────────── discover / trends ─────────────────────────


def test_trends_and_source_management(client, monkeypatch):
    async def fake_trends(platforms=None, limit=12):
        return {"version": 1, "trends": [{"source": "weibo", "items": []}], "platforms": platforms, "limit": limit}

    monkeypatch.setattr(web, "api_trends", fake_trends)

    class FakeManagement:
        @staticmethod
        def describe(root, settings):
            return {"sources": [{"id": "weibo", "label": "微博", "enabled": True}],
                    "scripts": [], "warnings": []}

        @staticmethod
        def update(root, settings, payload):
            return {"ok": True, "action": payload.get("action"), "payload": payload}

    monkeypatch.setattr(web, "trend_management", FakeManagement)

    assert client.get("/api/agent/trends?limit=5", headers=H).json()["limit"] == 5
    sources = client.get("/api/agent/trends/sources", headers=H).json()
    assert sources["sources"][0]["id"] == "weibo"
    added = client.post("/api/agent/trends/sources", headers=H,
                        json={"type": "rss", "label": "我的 RSS", "url": "https://example.com/feed.xml"}).json()
    assert added["action"] == "add" and added["payload"]["label"] == "我的 RSS"
    toggled = client.put("/api/agent/trends/sources/custom-1", headers=H, json={"enabled": False}).json()
    assert toggled["action"] == "toggle" and toggled["payload"] == {"action": "toggle", "id": "custom-1", "enabled": False}
    deleted = client.delete("/api/agent/trends/sources/custom-1", headers=H).json()
    assert deleted["action"] == "delete"
    assert client.post("/api/agent/trends/sources", headers=H, json={"type": "bad", "label": "x"}).status_code == 400


# ───────────────────────── planning ─────────────────────────


def test_schedule_crud_via_agent_api(client):
    created = client.post("/api/agent/schedule", headers=H, json={
        "title": "周末探店", "date": "2027-01-01", "platform": "小红书", "status": "scheduled",
        "time": "20:00", "note": "来自成品卡",
    })
    assert created.status_code == 200, created.text
    item = created.json()
    assert item["title"] == "周末探店" and item["id"] and item["source"] == "chat"
    sid = item["id"]

    listed = client.get("/api/agent/schedule", headers=H).json()
    assert [x["id"] for x in listed] == [sid]

    updated = client.put(f"/api/agent/schedule/{sid}", headers=H, json={
        "title": "改名后的排期", "date": "2027-01-02", "status": "draft",
    }).json()
    assert updated["title"] == "改名后的排期" and updated["status"] == "draft"

    assert client.delete(f"/api/agent/schedule/{sid}", headers=H).json()["ok"] is True
    assert client.get("/api/agent/schedule", headers=H).json() == []
    assert client.put("/api/agent/schedule/missing", headers=H,
                      json={"title": "x", "date": "2027-01-01"}).status_code == 404


def test_ideas_crud_via_agent_api(client):
    created = client.post("/api/agent/ideas", headers=H, json={
        "title": "选题一", "note": "角度", "source": "热点", "source_url": "https://example.com/a",
    })
    assert created.status_code == 200, created.text
    idea = created.json()
    assert idea["title"] == "选题一" and idea["status"] == "pending"
    iid = idea["id"]

    assert client.get("/api/agent/ideas", headers=H).json()[0]["id"] == iid
    updated = client.put(f"/api/agent/ideas/{iid}", headers=H, json={
        "title": "选题一（改）", "status": "doing",
    }).json()
    assert updated["status"] == "doing"
    assert client.post("/api/agent/ideas", headers=H, json={
        "title": "坏链接", "source_url": "javascript:alert(1)",
    }).status_code == 400
    assert client.delete(f"/api/agent/ideas/{iid}", headers=H).json()["ok"] is True


# ───────────────────────── publish ─────────────────────────


def test_publish_prepare_validates_platform_rules(client, monkeypatch):
    monkeypatch.setattr(web, "_account_logged_in", lambda pf, cfg: False)
    outputs = web.OUTPUTS_DIR
    (outputs / "cover.png").write_bytes(b"x")
    (outputs / "clip.mp4").write_bytes(b"x")

    bad = client.post("/api/agent/publish/prepare", headers=H, json={
        "platform": "xiaohongshu", "title": "太" * 21, "body": "", "media": [],
    }).json()
    assert bad["ok"] is False
    assert any("标题超过平台上限" in e for e in bad["errors"])
    assert any("需附带图片或视频" in e for e in bad["errors"])
    assert any("尚未登录" in w for w in bad["warnings"])

    good = client.post("/api/agent/publish/prepare", headers=H, json={
        "platform": "xiaohongshu", "title": "好标题", "body": "正文", "media": ["cover.png"],
    }).json()
    assert good["ok"] is True, good
    assert good["media"] == {"images": 1, "videos": 0}

    video_only = client.post("/api/agent/publish/prepare", headers=H, json={
        "platform": "douyin", "title": "标题", "body": "文案", "media": ["cover.png"],
    }).json()
    assert video_only["ok"] is False
    assert any("只能发视频" in e for e in video_only["errors"])

    mixed = client.post("/api/agent/publish/prepare", headers=H, json={
        "platform": "douyin", "title": "标题", "body": "文案", "media": ["cover.png", "clip.mp4"],
    }).json()
    assert mixed["ok"] is False
    assert any("不能同时发图片和视频" in e for e in mixed["errors"])

    draft = client.post("/api/agent/publish/prepare", headers=H, json={
        "platform": "zhihu", "title": "标题", "body": "正文", "draft": True,
    }).json()
    assert draft["ok"] is False
    assert any("不支持存草稿" in e for e in draft["errors"])


def test_publish_submit_reuses_pipeline_and_propagates_errors(client, monkeypatch):
    called = {}

    async def fake_publish(platform, req):
        called.update(platform=platform, title=req.title, tags=req.tags)
        return {"ok": True, "message": "发布成功"}

    monkeypatch.setattr(web, "api_publish", fake_publish)
    ok = client.post("/api/agent/publish/xiaohongshu", headers=H, json={
        "title": "标题", "body": "正文", "media": ["cover.png"], "tags": "#a",
    })
    assert ok.status_code == 200 and ok.json()["ok"] is True
    assert called == {"platform": "xiaohongshu", "title": "标题", "tags": "#a"}

    async def blocked(platform, req):
        raise HTTPException(403, "当前为人工发布模式，请审核后复制或导出")

    monkeypatch.setattr(web, "api_publish", blocked)
    denied = client.post("/api/agent/publish/xiaohongshu", headers=H, json={"title": "t", "body": "b"})
    assert denied.status_code == 403 and "人工发布模式" in denied.json()["detail"]


def test_publish_status_policy_and_manual_export(client, monkeypatch):
    async def fake_status(platform):
        return {"mode": "publish", "state": "sms_required", "message": "需要短信验证"}

    async def fake_sms(platform, req):
        return {"ok": True, "accepted": req.code}

    monkeypatch.setattr(web, "api_publish_status", fake_status)
    monkeypatch.setattr(web, "api_publish_sms", fake_sms)
    monkeypatch.setattr(web, "api_publishing_policy", lambda: {"mode": "manual", "automaticSubmission": False})
    monkeypatch.setattr(web, "api_manual_publish_export",
                        lambda platform, req: {"path": "手稿/a.zip", "filename": "a.zip", "published": False})

    assert client.get("/api/agent/publishing-policy", headers=H).json()["mode"] == "manual"
    assert client.get("/api/agent/publish/douyin/status", headers=H).json()["state"] == "sms_required"
    assert client.post("/api/agent/publish/douyin/sms", headers=H, json={"code": "1234"}).json()["accepted"] == "1234"
    exported = client.post("/api/agent/manual-publish/zhihu/export", headers=H, json={
        "title": "标题", "body": "正文", "reviewed": True,
    }).json()
    assert exported["published"] is False and exported["filename"] == "a.zip"


# ───────────────────────── library / profile / analytics / ops ─────────────────────────


def test_outputs_endpoints(client, monkeypatch):
    async def fake_output(path):
        return {"path": path, "content": "正文", "kind": "text", "isBinary": False}

    async def fake_delete(path):
        return {"ok": True, "deleted": path}

    monkeypatch.setattr(web, "get_output_tree", lambda: [{"name": "proj", "type": "dir"}])
    monkeypatch.setattr(web, "api_output", fake_output)
    monkeypatch.setattr(web, "api_output_delete", fake_delete)

    assert client.get("/api/agent/outputs", headers=H).json()[0]["name"] == "proj"
    assert client.get("/api/agent/output?path=proj/a.md", headers=H).json()["content"] == "正文"
    assert client.delete("/api/agent/output?path=proj/a.md", headers=H).json()["ok"] is True


def test_persona_endpoints(client, monkeypatch):
    async def fake_personas():
        return [{"name": "美食号", "description": "探店"}]

    async def fake_files(name):
        return {"name": name, "files": [{"filename": "identity.md", "content": "# 身份"}]}

    async def fake_save(name, req):
        return {"ok": True, "filename": req.filename, "content": req.content}

    async def fake_delete(name):
        return {"ok": True, "deleted": name}

    async def fake_build(req):
        return {"created": True, "name": req.name, "async": True}

    async def fake_build_status(name):
        return {"state": "done", "log": "ok"}

    monkeypatch.setattr(web, "api_personas", fake_personas)
    monkeypatch.setattr(web, "api_persona_files", fake_files)
    monkeypatch.setattr(web, "api_persona_file_save", fake_save)
    monkeypatch.setattr(web, "api_persona_delete", fake_delete)
    monkeypatch.setattr(web, "api_profile_build", fake_build)
    monkeypatch.setattr(web, "api_profile_build_status", fake_build_status)
    monkeypatch.setattr(web, "load_profile_text", lambda name: f"# {name} 画像")

    assert client.get("/api/agent/personas", headers=H).json()[0]["name"] == "美食号"
    detail = client.get("/api/agent/personas/美食号", headers=H).json()
    assert detail["content"] == "# 美食号 画像" and detail["files"][0]["filename"] == "identity.md"
    saved = client.put("/api/agent/personas/美食号/file", headers=H,
                       json={"filename": "style.md", "content": "新风格"}).json()
    assert saved["content"] == "新风格"
    assert client.delete("/api/agent/personas/美食号", headers=H).json()["deleted"] == "美食号"
    built = client.post("/api/agent/profile/build", headers=H,
                        json={"name": "新号", "form": {"platforms": ["小红书"]}}).json()
    assert built["name"] == "新号"
    assert client.get("/api/agent/profile/build/status/新号", headers=H).json()["state"] == "done"


def test_analytics_and_env_endpoints(client, monkeypatch):
    async def fake_platforms():
        return [{"platform": "xiaohongshu", "loggedIn": True}]

    async def fake_analytics(platform):
        return {"platform": platform, "followers": 10}

    async def fake_tools(refresh=False):
        return {"tools": [{"id": "ffmpeg"}], "refresh": refresh}

    async def fake_install(req):
        return {"jobId": "j1", "id": req.id, "state": "running"}

    async def fake_job(job_id):
        return {"jobId": job_id, "state": "ok"}

    monkeypatch.setattr(web, "api_analytics_platforms", fake_platforms)
    monkeypatch.setattr(web, "api_analytics", fake_analytics)
    monkeypatch.setattr(web, "api_env_tools", fake_tools)
    monkeypatch.setattr(web, "api_env_install", fake_install)
    monkeypatch.setattr(web, "api_env_job", fake_job)

    assert client.get("/api/agent/analytics/platforms", headers=H).json()[0]["platform"] == "xiaohongshu"
    assert client.get("/api/agent/analytics/xiaohongshu", headers=H).json()["followers"] == 10
    assert client.get("/api/agent/env/tools?refresh=true", headers=H).json()["refresh"] is True
    assert client.post("/api/agent/env/install", headers=H, json={"id": "ffmpeg"}).json()["jobId"] == "j1"
    assert client.get("/api/agent/env/job/j1", headers=H).json()["state"] == "ok"


# ───────────────────────── platform spec stays in sync with frontend ─────────────────────────


def test_platform_specs_match_frontend_constants():
    src = (Path(__file__).resolve().parents[1] / "web/frontend/src/components/PublishPage.tsx").read_text(encoding="utf-8")
    block = src[src.index("const PLATFORMS:"):src.index("const LABEL2KEY")]
    rows = []
    for match in re.finditer(
            r"\{\s*key:\s*'([a-z0-9-]+)',\s*label:\s*'([^']+)',"
            r"(?:\s*titleLimit:\s*(\d+),)?\s*bodyLimit:\s*(\d+),"
            r"(?:\s*draft:\s*true,)?\s*hint:\s*'([^']*)'\s*\}",
            block):
        key, label, title_limit, body_limit, hint = match.groups()
        rows.append({"id": key, "label": label, "titleLimit": int(title_limit) if title_limit else None,
                     "bodyLimit": int(body_limit), "hint": hint,
                     "draft": "draft: true" in match.group(0)})
    assert len(rows) == len(PLATFORMS) == 10
    backend = {p["id"]: p for p in PLATFORMS}
    for row in rows:
        spec = backend[row["id"]]
        assert spec["label"] == row["label"]
        assert spec["titleLimit"] == row["titleLimit"]
        assert spec["bodyLimit"] == row["bodyLimit"]
        assert spec["hint"] == row["hint"]
        assert spec["draft"] == row["draft"]

    publishable = set(re.search(r"const PUBLISHABLE = new Set\(\[([^\]]+)\]", src).group(1).replace("'", "").replace(" ", "").split(","))
    media_required = set(re.search(r"const MEDIA_REQUIRED = new Set\(\[([^\]]+)\]", src).group(1).replace("'", "").replace(" ", "").split(","))
    video_only = set(re.search(r"const VIDEO_ONLY = new Set\(\[([^\]]+)\]", src).group(1).replace("'", "").replace(" ", "").split(","))
    assert publishable == {p["id"] for p in PLATFORMS if p["publishable"]}
    assert media_required == {p["id"] for p in PLATFORMS if p["mediaRequired"]}
    assert video_only == {p["id"] for p in PLATFORMS if p["videoOnly"]}
    assert platform_spec("xiaohongshu")["titleLimit"] == 20
    assert platform_spec("nope") is None
