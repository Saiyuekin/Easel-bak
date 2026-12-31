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


def test_save_applies_immediately_when_process_env_mirrors_dotenv(sandbox):
    """systemd EnvironmentFile 会把 .env 旧值复制进进程环境；页面保存仍须成功且立即生效。"""
    import os

    keys = {
        "EASEL_DIRECT_API_BASE_URL": BASE,
        "EASEL_DIRECT_API_MODEL": "gateway-model",
        "EASEL_DIRECT_API_KEY": "gateway-secret",
    }
    saved = {name: os.environ.get(name) for name in keys}
    os.environ.update(keys)
    try:
        response = sandbox.post("/api/settings/models/save", json={
            "channel": "chat",
            "rows": [{"slot": "direct-api", "baseUrl": BASE,
                      "model": "new-model", "key": "new-secret"}],
        })
        assert response.status_code == 200, response.text
        assert response.json()["channels"]["chat"]["rows"][0]["model"] == "new-model"

        text = web.ENV_FILE.read_text(encoding="utf-8")
        assert "EASEL_DIRECT_API_MODEL=new-model" in text
        assert "EASEL_DIRECT_API_KEY=new-secret" in text

        # 旧进程环境副本已清理：后续每次读取立即拿到新配置，无需重启服务。
        from easel.direct_api import read_settings
        settings = read_settings(web.ENV_FILE)
        assert settings["EASEL_DIRECT_API_MODEL"] == "new-model"
        assert settings["EASEL_DIRECT_API_KEY"] == "new-secret"
        assert all(name not in os.environ for name in keys)

        patch = web.OUTPUTS_DIR / "_harness" / "dsh-model.patch.yml"
        assert "new-model" in patch.read_text(encoding="utf-8")

        # 再次保存仍可成功（不会被残留的旧进程环境挡住）。
        again = sandbox.post("/api/settings/models/save", json={
            "channel": "chat",
            "rows": [{"slot": "direct-api", "baseUrl": BASE, "model": "third-model"}],
        })
        assert again.status_code == 200, again.text
        assert "third-model" in patch.read_text(encoding="utf-8")
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def test_multiple_llm_profiles_switch_primary_and_apply_immediately(sandbox):
    from easel.direct_api import read_settings

    response = sandbox.post("/api/settings/models/save", json={
        "channel": "chat",
        "rows": [
            {"slot": "direct-api", "baseUrl": BASE, "model": "primary-model",
             "key": "primary-secret", "primary": True},
            {"slot": "llm", "id": "llm-backup", "name": "备用网关",
             "baseUrl": "https://backup.example/v1", "model": "backup-model",
             "key": "backup-secret", "primary": False},
        ],
    })
    assert response.status_code == 200, response.text
    rows = response.json()["channels"]["chat"]["rows"]
    assert [row["id"] for row in rows] == ["default", "llm-backup"]
    assert [row["slot"] for row in rows] == ["direct-api", "llm"]
    assert [row["role"] for row in rows] == ["主", "备"]
    assert "backup-secret" not in response.text and rows[1]["keyMasked"]
    assert read_settings(web.ENV_FILE)["EASEL_DIRECT_API_MODEL"] == "primary-model"

    patch = web.OUTPUTS_DIR / "_harness" / "dsh-model.patch.yml"
    assert "primary-model" in patch.read_text(encoding="utf-8")

    # Switch primary to the backup profile without re-entering its stored key.
    response = sandbox.post("/api/settings/models/save", json={
        "channel": "chat",
        "rows": [
            {"slot": "direct-api", "id": "default", "baseUrl": BASE,
             "model": "primary-model", "primary": False},
            {"slot": "llm", "id": "llm-backup", "name": "备用网关",
             "baseUrl": "https://backup.example/v1", "model": "backup-model", "primary": True},
        ],
    })
    assert response.status_code == 200, response.text
    assert [row["role"] for row in response.json()["channels"]["chat"]["rows"]] == ["备", "主"]
    env = read_settings(web.ENV_FILE)
    assert env["EASEL_DIRECT_API_BASE_URL"] == "https://backup.example/v1"
    assert env["EASEL_DIRECT_API_MODEL"] == "backup-model"
    assert env["EASEL_DIRECT_API_KEY"] == "backup-secret"
    patch_text = patch.read_text(encoding="utf-8")
    assert "backup-model" in patch_text and "https://backup.example/v1" in patch_text
    assert "backup-secret" not in patch_text and "backup-secret" not in response.text

    # Switch back: the default profile's own key is preserved.
    response = sandbox.post("/api/settings/models/save", json={
        "channel": "chat",
        "rows": [
            {"slot": "direct-api", "id": "default", "baseUrl": BASE,
             "model": "primary-model", "primary": True},
            {"slot": "llm", "id": "llm-backup", "name": "备用网关",
             "baseUrl": "https://backup.example/v1", "model": "backup-model", "primary": False},
        ],
    })
    assert response.status_code == 200, response.text
    env = read_settings(web.ENV_FILE)
    assert env["EASEL_DIRECT_API_MODEL"] == "primary-model"
    assert env["EASEL_DIRECT_API_KEY"] == "primary-secret"

    # Re-pointing a stored backup to a new Base URL without a new key is rejected atomically.
    before = web.ENV_FILE.read_text(encoding="utf-8")
    blocked = sandbox.post("/api/settings/models/save", json={
        "channel": "chat",
        "rows": [
            {"slot": "direct-api", "id": "default", "baseUrl": BASE,
             "model": "primary-model", "primary": True},
            {"slot": "llm", "id": "llm-backup", "name": "备用网关",
             "baseUrl": "https://other.example/v1", "model": "backup-model", "primary": False},
        ],
    })
    assert blocked.status_code == 400
    assert web.ENV_FILE.read_text(encoding="utf-8") == before


def test_multiple_llm_profiles_selftest_and_model_listing(sandbox, monkeypatch):
    response = sandbox.post("/api/settings/models/save", json={
        "channel": "chat",
        "rows": [
            {"slot": "direct-api", "baseUrl": BASE, "model": "primary-model",
             "key": "primary-secret", "primary": True},
            {"slot": "llm", "id": "llm-backup", "name": "备用网关",
             "baseUrl": "https://backup.example/v1", "model": "backup-model",
             "key": "backup-secret", "primary": False},
        ],
    })
    assert response.status_code == 200, response.text

    seen = _capture_requests(monkeypatch)
    response = sandbox.post("/api/settings/models/selftest", json={"channel": "chat"})
    assert response.status_code == 200, response.text
    assert len(response.json()["results"]) == 2
    headers_by_url = {url: headers for url, headers in seen}
    assert headers_by_url[BASE + "/models"].get("authorization") == "Bearer primary-secret"
    assert headers_by_url["https://backup.example/v1/models"].get("authorization") == "Bearer backup-secret"

    seen.clear()
    response = sandbox.post("/api/settings/models/available", json={
        "slot": "llm", "id": "llm-backup", "baseUrl": "https://backup.example/v1"})
    assert response.status_code == 200, response.text
    assert seen[0][0] == "https://backup.example/v1/models"
    assert seen[0][1].get("authorization") == "Bearer backup-secret"
