"""Direct API must work without invoking any OpenClaw process or bridge."""
from __future__ import annotations

import asyncio
import json
import os
import shlex
import subprocess
import sys
import threading
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
import app as web
from easel import direct_api
from easel.harnesses import store

BASE = "http://localhost:50288/v1"
SETTINGS = {"EASEL_DIRECT_API_BASE_URL": BASE, "EASEL_DIRECT_API_MODEL": "gpt-6.1-sol", "EASEL_DIRECT_API_KEY": "gateway-secret"}
ASYNC_CLIENT = httpx.AsyncClient


def sse(*events):
    return "".join("data: " + (e if isinstance(e, str) else json.dumps(e)) + "\n\n" for e in events)


def chunk(content=None, finish=None, **delta):
    if content is not None:
        delta["content"] = content
    return {"choices": [{"delta": delta, "finish_reason": finish}]}


def upstream(monkeypatch, handler):
    def client(**kwargs):
        assert kwargs["trust_env"] is False
        assert kwargs["follow_redirects"] is False
        return ASYNC_CLIENT(transport=httpx.MockTransport(handler), **kwargs)
    monkeypatch.setattr(direct_api.httpx, "AsyncClient", client)


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    for key in (*SETTINGS, "EASEL_CHAT_TRANSPORT", "EASEL_AGENT_RUNTIME"):
        monkeypatch.delenv(key, raising=False)
    env = tmp_path / ".env"
    env.write_text("EASEL_CHAT_TRANSPORT=api\n" + "\n".join(f"{k}={v}" for k, v in SETTINGS.items()))
    monkeypatch.setattr(web, "ENV_FILE", env)
    monkeypatch.setattr(web, "SESSIONS_DIR", tmp_path / "sessions")
    monkeypatch.setattr(web, "OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(web, "_session_locks", {})
    monkeypatch.setattr(web, "_RUNNING_CHAT", {})
    monkeypatch.setattr(web, "_STOPPED_CHAT", set())
    monkeypatch.setattr(web, "_DIRECT_CHAT_TASKS", set())
    def forbidden(*args, **kwargs):
        raise AssertionError("API mode must not call a native agent path")
    local = "http://127.0.0.1:7860"
    with TestClient(web.app, base_url=local, headers={"Origin": local}) as client:
        yield client


@pytest.mark.parametrize("status,events", [
    (401, []), (307, []), (200, [chunk("一半")]),
    (200, [{"error": {"message": "gateway-secret"}}]),
    (200, [chunk("太长", finish="length"), "[DONE]"]),
    (200, [chunk(tool_calls=[{"id": "tool"}]), "[DONE]"]),
    (200, ["[DONE]"]),
])
def test_failed_stream_is_not_committed(sandbox, monkeypatch, status, events):
    upstream(monkeypatch, lambda req: httpx.Response(status, text=sse(*events),
                                                    headers={"Location": "http://elsewhere/v1"}))
    response = sandbox.post("/api/chat/stream", json={"message": "test", "sessionId": "failed", "turnId": "failure"})
    assert "event: error" in response.text
    assert "event: done" in response.text
    assert "gateway-secret" not in response.text
    assert not direct_api.history_path(web.SESSIONS_DIR, "failed").exists()
    last = sandbox.get("/api/chat/last/failed").json()
    assert last["status"] == "done" and last["clean_end"] is False


def test_stop_cancels_upstream_and_releases_session(sandbox, monkeypatch):
    started = threading.Event()
    class SlowStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield sse(chunk("一半")).encode()
            started.set()
            await asyncio.sleep(30)
    upstream(monkeypatch, lambda req: httpx.Response(200, stream=SlowStream()))
    responses = []
    worker = threading.Thread(target=lambda: responses.append(sandbox.post("/api/chat/stream", json={"message": "test", "sessionId": "stop"})))
    worker.start()
    assert started.wait(5)
    assert sandbox.post("/api/chat/stop", json={"sessionId": "stop"}).json()["stopped"] is True
    worker.join(5)
    assert not worker.is_alive()
    assert "event: done" in responses[0].text
    assert "event: error" not in responses[0].text
    assert sandbox.get("/api/chat/last/stop").json()["stop_reason"] == "user_stopped"
    assert not web._RUNNING_CHAT
    assert not direct_api.history_path(web.SESSIONS_DIR, "stop").exists()


def test_text_attachment_and_persona_are_inlined(sandbox, monkeypatch, tmp_path):
    session = "attachments"
    scope = web._attachment_scope(session)
    rel = f"_inbox/{scope}/upload/note.txt"
    path = web.OUTPUTS_DIR / rel
    path.parent.mkdir(parents=True)
    path.write_text("实际附件内容", encoding="utf-8")
    monkeypatch.setattr(web, "profile_exists", lambda name: name == "demo")
    monkeypatch.setattr(web, "load_profile_text", lambda name: "画像写作风格")
    bodies = []
    def reply(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, text=sse(chunk("OK", finish="stop"), "[DONE]"))
    upstream(monkeypatch, reply)
    response = sandbox.post("/api/chat", json={"message": "请分析", "sessionId": session, "persona": "demo",
        "attachments": [{"id": web._attachment_id(scope, rel), "name": "note.txt", "path": rel}]})
    assert response.status_code == 200, response.text
    assert "画像写作风格" in bodies[0]["messages"][0]["content"]
    assert "实际附件内容" in json.dumps(bodies[0], ensure_ascii=False)
    assert sandbox.post("/api/chat", json={"message": "test", "persona": "../private"}).status_code == 400


@pytest.mark.parametrize("ending", ["\n", ""])
def test_terminal_event_without_blank_line_is_processed(sandbox, monkeypatch, ending):
    payload = sse(chunk("complete")) + "data: " + json.dumps(chunk(finish="stop")) + ending
    upstream(monkeypatch, lambda request: httpx.Response(200, text=payload))
    response = sandbox.post("/api/chat", json={"message": "test", "sessionId": "eof"})
    assert response.status_code == 200
    assert response.json()["response"] == "complete"
    assert direct_api.history_path(web.SESSIONS_DIR, "eof").is_file()


def test_done_without_finish_reason_is_not_success(sandbox, monkeypatch):
    upstream(monkeypatch, lambda request: httpx.Response(200, text=sse(chunk("partial"), "[DONE]")))
    response = sandbox.post("/api/chat/stream", json={"message": "test", "sessionId": "partial"})
    assert "event: error" in response.text
    assert not direct_api.history_path(web.SESSIONS_DIR, "partial").exists()


@pytest.mark.parametrize("key", ["your-api-key", "YOUR_API_KEY", "xxx", "...", "<key>"])
def test_placeholder_credentials_are_rejected(key):
    with pytest.raises(direct_api.DirectAPIError):
        direct_api.api_config({**SETTINGS, "EASEL_DIRECT_API_KEY": key})


def test_queued_turn_does_not_overwrite_running_snapshot(sandbox, monkeypatch):
    async def scenario():
        started = asyncio.Event()
        finish = asyncio.Event()
        async def fake_stream(*args, **kwargs):
            started.set()
            await finish.wait()
            yield "token", "complete"
            yield "finish", "stop"
        monkeypatch.setattr(web, "stream_chat", fake_stream)
        first = web.ChatRequest(message="first", sessionId="queue", turnId="first")
        second = web.ChatRequest(message="second", sessionId="queue", turnId="second")
        active = asyncio.create_task(web._run_direct_chat(first, "queue", "first", "", lambda *args: None))
        await started.wait()
        queued = asyncio.create_task(web._run_direct_chat(second, "queue", "second", "", lambda *args: None))
        await asyncio.sleep(0)
        snapshot = json.loads(web._turn_file("web:queue").read_text(encoding="utf-8"))
        assert snapshot["status"] == "running" and snapshot["turn_id"] == "first"
        finish.set()
        await asyncio.gather(active, queued)
        assert not web._RUNNING_CHAT
        assert not web._session_lock("queue").locked()
    asyncio.run(scenario())


def test_model_listing_does_not_send_stored_key_to_draft_url(sandbox, monkeypatch):
    monkeypatch.setattr(web, "_ssrf_safe", lambda url: True)
    def forbidden(*args, **kwargs):
        raise AssertionError("must not send stored credentials to a new URL")
    monkeypatch.setattr(web.urllib.request, "build_opener", forbidden)
    response = sandbox.post("/api/settings/models/available", json={
        "slot": "direct-api", "baseUrl": "https://another.example/v1"})
    assert response.status_code == 400 and "Key" in response.text


def test_environment_pinned_direct_config_is_not_silently_saved(sandbox, monkeypatch):
    monkeypatch.setenv("EASEL_DIRECT_API_MODEL", "from-process")
    response = sandbox.post("/api/settings/models/save", json={"channel": "chat", "rows": [
        {"slot": "direct-api", "baseUrl": BASE, "model": "another"}]})
    assert response.status_code == 409


def test_cross_process_timeout_does_not_overwrite_active_snapshot(sandbox, monkeypatch):
    web._save_turn("web:busy", "running", "active", {"turn_id": "owner"})
    monkeypatch.setattr(web._CrossProcLock, "acquire", lambda *args: False)
    monkeypatch.setattr(web, "TIMEOUT_CHAT", 0)
    response = sandbox.post("/api/chat", json={"message": "test", "sessionId": "busy"})
    assert response.status_code == 502
    snapshot = sandbox.get("/api/chat/last/busy").json()
    assert snapshot["status"] == "running" and snapshot["turn_id"] == "owner"
    assert not web._DIRECT_CHAT_TASKS


def test_direct_save_rejects_placeholder_and_keeps_valid_config(sandbox):
    before = web.ENV_FILE.read_text(encoding="utf-8")
    response = sandbox.post("/api/settings/models/save", json={"channel": "chat", "rows": [
        {"slot": "direct-api", "baseUrl": BASE, "model": "another", "key": "your-api-key"}]})
    assert response.status_code == 400
    assert web.ENV_FILE.read_text(encoding="utf-8") == before


def test_snapshot_write_failure_still_releases_session(sandbox, monkeypatch):
    original = web._save_turn
    def save(session, status, *args, **kwargs):
        if status == "done":
            raise OSError("disk failure")
        return original(session, status, *args, **kwargs)
    monkeypatch.setattr(web, "_save_turn", save)
    upstream(monkeypatch, lambda request: httpx.Response(
        200, text=sse(chunk("complete", finish="stop"), "[DONE]")))
    with pytest.raises(OSError):
        sandbox.post("/api/chat", json={"message": "test", "sessionId": "disk"})
    assert not web._RUNNING_CHAT
    assert not web._DIRECT_CHAT_TASKS
    assert not web._session_lock("disk").locked()


def test_generated_stream_turn_id_matches_recovery_and_replay(sandbox, monkeypatch):
    upstream(monkeypatch, lambda request: httpx.Response(
        200, text=sse(chunk("complete", finish="stop"), "[DONE]")))
    response = sandbox.post("/api/chat/stream", json={"message": "test", "sessionId": "generated"})
    snapshot = sandbox.get("/api/chat/last/generated").json()
    assert "event: done" in response.text
    assert web._job_event_file(snapshot["turn_id"]).is_file()
    recovered = sandbox.get("/api/chat/last/generated", params={"turn_id": snapshot["turn_id"]}).json()
    assert recovered["status"] == "done" and recovered["text"] == "complete"


