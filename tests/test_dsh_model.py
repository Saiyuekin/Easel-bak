"""Unified Easel model config → dsh overlay patch generation."""
from __future__ import annotations

import pytest

from easel import dsh_model

BASE = "https://gateway.example/v1"
MODEL = "deepseek-chat"
KEY = "sk-unified-secret"


def write_env(root, **values):
    (root / ".env").write_text(
        "".join(f"{key}={value}\n" for key, value in values.items()), encoding="utf-8")


def test_unified_model_reads_env_and_rejects_placeholders(tmp_path):
    write_env(tmp_path, EASEL_DIRECT_API_BASE_URL=BASE, EASEL_DIRECT_API_MODEL=MODEL,
              EASEL_DIRECT_API_KEY=KEY)
    assert dsh_model.unified_model(tmp_path) == {"base_url": BASE, "model": MODEL, "key": KEY}
    assert dsh_model.render_patch({"base_url": BASE, "model": MODEL, "key": ""})
    write_env(tmp_path, EASEL_DIRECT_API_BASE_URL=BASE, EASEL_DIRECT_API_MODEL=MODEL,
              EASEL_DIRECT_API_KEY="your-api-key")
    assert dsh_model.unified_model(tmp_path) is None


def test_unified_model_requires_base_and_model(tmp_path):
    write_env(tmp_path, EASEL_DIRECT_API_BASE_URL=BASE)
    assert dsh_model.unified_model(tmp_path) is None
    write_env(tmp_path, EASEL_DIRECT_API_BASE_URL="ftp://gateway.example", EASEL_DIRECT_API_MODEL=MODEL)
    assert dsh_model.unified_model(tmp_path) is None


def test_unified_model_allows_keyless_local_gateway(tmp_path):
    base = "http://127.0.0.1:50288/v1"
    write_env(tmp_path, EASEL_DIRECT_API_BASE_URL=base, EASEL_DIRECT_API_MODEL=MODEL,
              EASEL_DIRECT_API_KEY="")
    assert dsh_model.unified_model(tmp_path) == {"base_url": base, "model": MODEL, "key": ""}


def test_render_patch_inserts_provider_and_selects_model():
    text = dsh_model.render_patch({"base_url": BASE, "model": MODEL, "key": KEY})
    assert "@deepseek-ai/dsh-llm-pi-ai/provider" in text
    assert f"provider: {dsh_model.PROVIDER_ID}" in text
    assert f"apiKeyEnv: {dsh_model.KEY_ENV_NAME}" in text
    assert "api: openai-completions" in text
    assert f'baseURL: "{BASE}"' in text
    assert f'- id: "{MODEL}"' in text
    assert "    provider: easel-gateway" in text
    assert f'    model: "{MODEL}"' in text
    assert KEY not in text  # the secret is passed only through the environment


def test_render_patch_omits_api_key_env_when_keyless():
    text = dsh_model.render_patch({"base_url": BASE, "model": MODEL, "key": ""})
    assert "apiKeyEnv" not in text
    assert "    provider: easel-gateway" in text


def test_render_patch_model_override_replaces_acp_selection_and_lists_model():
    text = dsh_model.render_patch({"base_url": BASE, "model": MODEL, "key": KEY},
                                  model_override="custom-model")
    assert f'    model: "custom-model"' in text
    assert '          - id: "custom-model"' in text
    assert f'          - id: "{MODEL}"' in text
    # Empty or control-character overrides fall back to the configured model.
    assert f'    model: "{MODEL}"' in dsh_model.render_patch(
        {"base_url": BASE, "model": MODEL, "key": KEY}, model_override="bad\nvalue")
    assert f'    model: "{MODEL}"' in dsh_model.render_patch(
        {"base_url": BASE, "model": MODEL, "key": KEY}, model_override="   ")


def test_ensure_patch_writes_updates_and_removes_stale_file(tmp_path):
    root = tmp_path / "easel"
    root.mkdir()
    outputs = tmp_path / "data" / "outputs"
    write_env(root, EASEL_DIRECT_API_BASE_URL=BASE, EASEL_DIRECT_API_MODEL=MODEL,
              EASEL_DIRECT_API_KEY=KEY)
    path = dsh_model.ensure_patch(root, outputs=outputs)
    assert path == outputs / "_harness" / "dsh-model.patch.yml"
    assert path.is_file()
    original = path.read_text(encoding="utf-8")
    assert dsh_model.ensure_patch(root, outputs=outputs) == path
    assert path.read_text(encoding="utf-8") == original
    # Config change regenerates the patch.
    write_env(root, EASEL_DIRECT_API_BASE_URL="https://other.example/v1",
              EASEL_DIRECT_API_MODEL="other-model", EASEL_DIRECT_API_KEY=KEY)
    dsh_model.ensure_patch(root, outputs=outputs)
    updated = path.read_text(encoding="utf-8")
    assert "https://other.example/v1" in updated and "other-model" in updated
    # Removing unified config clears the stale overlay so dsh falls back to native config.
    write_env(root, EASEL_DIRECT_API_BASE_URL="", EASEL_DIRECT_API_MODEL="")
    assert dsh_model.ensure_patch(root, outputs=outputs) is None
    assert not path.exists()


def test_ensure_patch_honors_env_surface_and_outputs_dir(tmp_path, monkeypatch):
    root = tmp_path / "easel"
    root.mkdir()
    outputs = tmp_path / "custom"
    env = {
        "EASEL_DIRECT_API_BASE_URL": BASE,
        "EASEL_DIRECT_API_MODEL": MODEL,
        "EASEL_DIRECT_API_KEY": KEY,
        "EASEL_OUTPUTS_DIR": str(outputs),
    }
    path = dsh_model.ensure_patch(root, env)
    assert path == outputs / "_harness" / "dsh-model.patch.yml"
    assert path.is_file()
    write_env(root, EASEL_DIRECT_API_BASE_URL=BASE, EASEL_DIRECT_API_MODEL=MODEL)
    monkeypatch.setenv("EASEL_OUTPUTS_DIR", str(outputs))
    assert dsh_model.sync_patch(root) == path


def test_ensure_patch_returns_none_when_output_is_unwritable(tmp_path):
    root = tmp_path / "easel"
    root.mkdir()
    write_env(root, EASEL_DIRECT_API_BASE_URL=BASE, EASEL_DIRECT_API_MODEL=MODEL)
    blocker = root / "outputs"
    blocker.write_text("not a directory", encoding="utf-8")
    assert dsh_model.ensure_patch(root) is None
