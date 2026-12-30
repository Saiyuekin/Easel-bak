"""Unified model configuration for DeepSeek Harness (and chat-only) in Web settings."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import web.app as web
from easel.harnesses import store

BASE = "http://localhost:50288/v1"
ORIGINAL_ENV = (
    f"EASEL_DIRECT_API_BASE_URL={BASE}\n"
    "EASEL_DIRECT_API_MODEL=gateway-model\n"
    "EASEL_DIRECT_API_KEY=gateway-secret\n"
)


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    for key in ("EASEL_DIRECT_API_BASE_URL", "EASEL_DIRECT_API_MODEL", "EASEL_DIRECT_API_KEY",
                "EASEL_AGENT_RUNTIME", "EASEL_OUTPUTS_DIR", "EASEL_DATA_DIR"):
        monkeypatch.delenv(key, raising=False)
    env = tmp_path / ".env"
    env.write_text(ORIGINAL_ENV, encoding="utf-8")
    monkeypatch.setattr(web, "ENV_FILE", env)
    monkeypatch.setattr(web, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(web, "OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(web, "SESSIONS_DIR", tmp_path / "sessions")
    for name in ("_session_locks", "_RUNNING_CHAT", "_HARNESS_QUESTIONS"):
        monkeypatch.setattr(web, name, {})
    for name in ("_BG_TASKS", "_DIRECT_CHAT_TASKS", "_HARNESS_TASKS", "_STOPPED_CHAT"):
        monkeypatch.setattr(web, name, set())
    store.write_json(web.OUTPUTS_DIR / "_harness" / "config.json",
                     {"runtime": "deepseek", "models": {}, "sandbox": "workspace-write"})
    local = "http://127.0.0.1:7860"
    with TestClient(web.app, base_url=local, headers={"Origin": local}) as client:
        yield client


def _capture_requests(monkeypatch):
    seen: list[tuple[str, dict]] = []

    class _Resp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"data":[{"id":"m1"},{"id":"m2"}]}'

    class _Opener:
        def open(self, rq, timeout=None):
            seen.append((rq.full_url, {k.lower(): v for k, v in dict(rq.headers).items()}))
            return _Resp()

    monkeypatch.setattr(web.urllib.request, "build_opener", lambda *args, **kwargs: _Opener())
    return seen


def test_deepseek_exposes_unified_model_channel(sandbox):
    response = sandbox.get("/api/settings/models", params={"runtime": "deepseek"})
    assert response.status_code == 200
    body = response.json()
    assert body["transport"] == "deepseek"
    rows = body["channels"]["chat"]["rows"]
    assert len(rows) == 1
    row = rows[0]
    assert row["slot"] == "direct-api"
    assert row["name"] == "统一模型配置"
    assert row["sub"] == "同步到 DeepSeek Harness"
    assert row["model"] == "gateway-model"
    assert row["baseUrl"] == BASE
    assert row["result"] == "已配置"
    assert "gateway-secret" not in response.text

    # Without an explicit preview runtime the saved engine (deepseek) selects the same unified view.
    saved = sandbox.get("/api/settings/models").json()
    assert saved["channels"]["chat"]["rows"][0]["slot"] == "direct-api"
    assert sandbox.get("/api/settings/models", params={"runtime": "codex"}).status_code == 400


def test_save_chat_for_deepseek_persists_env_and_syncs_dsh_patch(sandbox):
    response = sandbox.post("/api/settings/models/save", json={
        "channel": "chat",
        "rows": [{"slot": "direct-api", "baseUrl": BASE, "model": "new-model", "key": "new-secret"}],
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert "同步到 DeepSeek Harness" in body["note"]
    assert body["channels"]["chat"]["rows"][0]["model"] == "new-model"

    text = web.ENV_FILE.read_text(encoding="utf-8")
    assert "EASEL_DIRECT_API_MODEL=new-model" in text
    assert "EASEL_DIRECT_API_KEY=new-secret" in text

    patch = web.OUTPUTS_DIR / "_harness" / "dsh-model.patch.yml"
    assert patch.is_file()
    content = patch.read_text(encoding="utf-8")
    assert "new-model" in content and BASE in content
    assert "apiKeyEnv: EASEL_DSH_MODEL_API_KEY" in content
    assert "new-secret" not in content

    # Leaving the key blank keeps the stored key; changing the base URL without re-entering it is blocked.
    response = sandbox.post("/api/settings/models/save", json={
        "channel": "chat",
        "rows": [{"slot": "direct-api", "baseUrl": BASE, "model": "second-model"}],
    })
    assert response.status_code == 200, response.text
    assert "EASEL_DIRECT_API_KEY=new-secret" in web.ENV_FILE.read_text(encoding="utf-8")
    assert "second-model" in patch.read_text(encoding="utf-8")
    blocked = sandbox.post("/api/settings/models/save", json={
        "channel": "chat",
        "rows": [{"slot": "direct-api", "baseUrl": "https://other.example/v1", "model": "second-model"}],
    })
    assert blocked.status_code == 400


def test_save_chat_for_deepseek_rejects_placeholder_key(sandbox):
    before = web.ENV_FILE.read_text(encoding="utf-8")
    response = sandbox.post("/api/settings/models/save", json={
        "channel": "chat",
        "rows": [{"slot": "direct-api", "baseUrl": BASE, "model": "another", "key": "your-api-key"}],
    })
    assert response.status_code == 400
    assert web.ENV_FILE.read_text(encoding="utf-8") == before
    assert not (web.OUTPUTS_DIR / "_harness" / "dsh-model.patch.yml").exists()


def test_deepseek_selftest_and_model_listing_use_unified_config(sandbox, monkeypatch):
    seen = _capture_requests(monkeypatch)
    response = sandbox.post("/api/settings/models/selftest", json={"channel": "chat"})
    assert response.status_code == 200, response.text
    results = response.json()["results"]
    assert len(results) == 1 and results[0]["ok"] is True
    assert seen[0][0] == BASE + "/models"
    assert seen[0][1].get("authorization") == "Bearer gateway-secret"

    # Draft model listing without a key falls back to the stored key, and the configured
    # localhost gateway is explicitly trusted in deepseek mode.
    seen.clear()
    response = sandbox.post("/api/settings/models/available", json={
        "slot": "direct-api", "baseUrl": BASE,
    })
    assert response.status_code == 200, response.text
    assert response.json()["models"] == ["m1", "m2"]
    assert seen[0][0] == BASE + "/models"
    assert seen[0][1].get("authorization") == "Bearer gateway-secret"


def test_deepseek_keyless_unified_config_self_tests(sandbox, monkeypatch):
    web.ENV_FILE.write_text(
        f"EASEL_DIRECT_API_BASE_URL={BASE}\nEASEL_DIRECT_API_MODEL=gateway-model\nEASEL_DIRECT_API_KEY=\n",
        encoding="utf-8",
    )
    seen = _capture_requests(monkeypatch)
    response = sandbox.post("/api/settings/models/selftest", json={"channel": "chat"})
    assert response.status_code == 200, response.text
    assert response.json()["results"][0]["ok"] is True
    assert "authorization" not in seen[0][1]
    response = sandbox.post("/api/settings/models/available", json={
        "slot": "direct-api", "baseUrl": BASE,
    })
    assert response.status_code == 200, response.text
    assert response.json()["models"] == ["m1", "m2"]
