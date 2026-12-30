import asyncio
import os
import sys
from pathlib import Path

import pytest

from easel.harnesses import describe, store
from easel.harnesses.acp import ACPAdapter
from easel.harnesses.base import HarnessError, RunRequest
from easel.harnesses.commands import deepseek_command
from easel.harnesses.deepseek import DeepSeekAdapter

FIXTURE = Path(__file__).parent / "fixtures" / "harness_rpc.py"


def test_deepseek_command_resolves_executable_without_a_shell(tmp_path, monkeypatch):
    executable = tmp_path / "dsh"
    executable.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    executable.chmod(0o755)
    monkeypatch.setattr("easel.harnesses.commands.shutil.which", lambda name: str(executable))

    assert deepseek_command() == (str(executable), "--profile", "acp")
    assert all(isinstance(part, str) and part for part in deepseek_command())


def test_deepseek_command_resolves_windows_npm_shim_to_node_and_bin(tmp_path, monkeypatch):
    shim = tmp_path / "dsh.cmd"
    shim.write_text("@echo off\n", encoding="utf-8")
    script = tmp_path / "node_modules" / "@deepseek-ai" / "dsh" / "lib" / "bin.js"
    script.parent.mkdir(parents=True)
    script.write_text("", encoding="utf-8")
    node = tmp_path / "node.exe"
    node.write_text("", encoding="utf-8")
    monkeypatch.setattr("easel.harnesses.commands.shutil.which",
                        lambda name: str(shim if name == "dsh" else None))

    assert deepseek_command() == (str(node), str(script), "--profile", "acp")


def test_deepseek_windows_shim_without_package_entry_fails(monkeypatch, tmp_path):
    shim = tmp_path / "dsh.cmd"
    shim.write_text("@echo off\n", encoding="utf-8")
    monkeypatch.setattr("easel.harnesses.commands.shutil.which", lambda name: str(shim))
    monkeypatch.setattr("easel.harnesses.commands.shutil.which", lambda name: str(shim))

    with pytest.raises(HarnessError, match="重新安装 CLI"):
        deepseek_command()


def request_for(tmp_path, mode="normal", native_id="", model=""):
    env = {**os.environ, "OPENAI_API_KEY": "fake-secret-never-print"}
    command = (sys.executable, str(FIXTURE), "deepseek", f"--fake-mode={mode}",
               f"--fake-audit={tmp_path / 'audit.jsonl'}")
    return RunRequest("hello", tmp_path, env, native_id, model, "read-only", 10, command)


def audit(tmp_path):
    return [__import__("json").loads(line) for line in (tmp_path / "audit.jsonl").read_text().splitlines()]


def test_deepseek_is_registered_and_uses_the_acp_profile(monkeypatch):
    from easel.harnesses import adapter

    monkeypatch.setattr("easel.harnesses.commands.shutil.which", lambda name: "/fake/dsh")
    assert "deepseek" in store.IDS
    assert isinstance(adapter("deepseek"), DeepSeekAdapter)
    assert DeepSeekAdapter().launch_command()[1:] == ("--profile", "acp")
    assert DeepSeekAdapter().descriptor.label == "DeepSeek Harness"


def test_deepseek_does_not_inherit_easel_provider_credentials():
    env = DeepSeekAdapter._profile_env({
        "OPENAI_API_KEY": "must-not-pass", "ANTHROPIC_AUTH_TOKEN": "also-secret",
        "DSH_HOME": "/tmp/dsh-home", "HTTPS_PROXY": "http://proxy",
        "EASEL_ROOT": "/tmp/project",
    })
    assert env == {"DSH_HOME": "/tmp/dsh-home", "HTTPS_PROXY": "http://proxy",
                   "EASEL_ROOT": "/tmp/project"}


def test_deepseek_profile_env_drops_authenticated_proxies():
    env = DeepSeekAdapter._profile_env({
        "PATH": "/usr/bin", "DSH_HOME": "/home/test/.dsh",
        "HTTP_PROXY": "http://proxy-user:synthetic-password@proxy.local:7897",
        "HTTPS_PROXY": "http://proxy.local:7897",
        "DEEPSEEK_TOKEN": "synthetic-token",
    })
    assert env == {"PATH": "/usr/bin", "DSH_HOME": "/home/test/.dsh",
                   "HTTPS_PROXY": "http://proxy.local:7897"}
    assert "synthetic" not in repr(env)


def test_deepseek_session_continues_with_session_resume_and_same_identity(tmp_path):
    async def reject(_questions):
        raise AssertionError("No permission expected")

    adapter = DeepSeekAdapter()
    bound = []

    async def run(native_id):
        await adapter.run(request_for(tmp_path, "stable-resume", native_id=native_id),
                          lambda *_: None, reject, bound.append)

    asyncio.run(run(""))
    asyncio.run(run(bound[-1]))
    methods = [item.get("method") for item in audit(tmp_path)]
    assert methods.count("session/new") == 1
    assert methods.count("session/resume") == 1
    assert methods.count("session/load") == 0
    assert methods.count("session/prompt") == 2
    assert bound == ["native-session", "native-session"]


def test_deepseek_resume_without_capability_fails_clearly(tmp_path):
    async def reject(_questions):
        raise AssertionError("No permission expected")

    with pytest.raises(HarnessError, match="不支持会话续接"):
        asyncio.run(DeepSeekAdapter().run(request_for(tmp_path, "no-resume", native_id="original"),
                                          lambda *_: None, reject, lambda _value: None))
    assert not any(item.get("method") == "session/resume" for item in audit(tmp_path))


def test_deepseek_null_resume_response_is_rejected(tmp_path):
    async def reject(_questions):
        raise AssertionError("No permission expected")

    with pytest.raises(HarnessError, match="不会自动新建或替换历史"):
        asyncio.run(DeepSeekAdapter().run(request_for(tmp_path, "null-resume", native_id="original"),
                                          lambda *_: None, reject, lambda _value: None))


def test_deepseek_full_turn_emits_updates_and_binds_session(tmp_path):
    events = []

    def emit(kind, text):
        events.append((kind, text))

    bound = []
    asyncio.run(DeepSeekAdapter().run(request_for(tmp_path), emit,
                                      None, bound.append) if False else
                DeepSeekAdapter().run(request_for(tmp_path), emit,
                                      _reject_questions, bound.append))
    assert ("thinking", "思考") in events
    assert ("token", "你好") in events
    assert bound == ["native-session"]


async def _reject_questions(_questions):
    raise AssertionError("No permission expected")


def test_deepseek_model_override_uses_config_option(tmp_path):
    asyncio.run(DeepSeekAdapter().run(request_for(tmp_path, model="deepseek-chat"),
                                      lambda *_: None, _reject_questions, lambda _value: None))
    changes = [item for item in audit(tmp_path)
               if item.get("method") == "session/set_config_option"]
    assert changes[0]["params"] == {"sessionId": "native-session", "configId": "model",
                                    "value": "deepseek-chat"}


def test_deepseek_model_override_without_config_options_fails(tmp_path):
    with pytest.raises(HarnessError, match="模型切换能力"):
        asyncio.run(DeepSeekAdapter().run(
            request_for(tmp_path, "empty-resume", native_id="native-session", model="deepseek-chat"),
            lambda *_: None, _reject_questions, lambda _value: None))


def test_deepseek_permission_offers_only_once_options(tmp_path):
    async def choose(questions):
        options = questions[0]["options"]
        assert [option["label"] for option in options] == ["1. Allow", "2. Reject"]
        return {"permission": ["1. Allow"]}

    asyncio.run(DeepSeekAdapter().run(request_for(tmp_path, "permission"),
                                      lambda *_: None, choose, lambda _value: None))


def test_deepseek_safe_check_does_not_surface_command_output(monkeypatch):
    from easel.harnesses import deepseek

    captured = []

    class Result:
        returncode = 2
        stdout = ""
        stderr = "private token fake-secret-never-print"

    monkeypatch.setattr(deepseek, "deepseek_command", lambda: ("/fake/dsh", "--profile", "acp"))
    monkeypatch.setattr(deepseek.subprocess, "run",
                        lambda command, **kwargs: (captured.append(command) or Result()))
    info = describe("deepseek")
    assert info["installed"] is False
    assert "fake-secret" not in str(info)
    assert captured[0] == ["/fake/dsh", "--version"]


def test_windows_shim_availability_probes_dsh_not_node(monkeypatch):
    from easel.harnesses import deepseek

    captured = []

    class Result:
        returncode = 0
        stdout = "0.4.0-rc.1\n"
        stderr = ""

    node = "C:/npm/node.exe"
    script = "C:/npm/node_modules/@deepseek-ai/dsh/lib/bin.js"
    monkeypatch.setattr(deepseek, "deepseek_command",
                        lambda: (node, script, "--profile", "acp"))
    monkeypatch.setattr(deepseek.subprocess, "run",
                        lambda command, **kwargs: (captured.append(command) or Result()))

    assert deepseek.available() is True
    assert captured[0] == [node, script, "--version"]


def test_availability_requires_version_output(monkeypatch):
    from easel.harnesses import deepseek

    class Result:
        returncode = 0
        stdout = ""
        stderr = ""

    monkeypatch.setattr(deepseek, "deepseek_command", lambda: ("/fake/dsh", "--profile", "acp"))
    monkeypatch.setattr(deepseek.subprocess, "run", lambda command, **kwargs: Result())

    assert deepseek.available() is False


def test_availability_is_false_when_dsh_is_missing(monkeypatch):
    from easel.harnesses import deepseek

    def missing():
        raise HarnessError("dsh CLI 未安装或不在 PATH")

    monkeypatch.setattr(deepseek, "deepseek_command", missing)
    assert deepseek.available() is False



def _capture_acp_run(monkeypatch):
    captured = []

    async def fake_run(self, request, emit, ask, bind):
        captured.append(request)

    monkeypatch.setattr(ACPAdapter, "run", fake_run)
    return captured


def test_deepseek_run_injects_unified_model_patch_and_env_key(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    outputs = tmp_path / "outputs"
    (project / ".env").write_text(
        "EASEL_DIRECT_API_BASE_URL=https://gateway.example/v1\n"
        "EASEL_DIRECT_API_MODEL=deepseek-chat\n"
        "EASEL_DIRECT_API_KEY=sk-unified-secret\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("easel.harnesses.deepseek.deepseek_command",
                        lambda: ("/fake/dsh", "--profile", "acp"))
    captured = _capture_acp_run(monkeypatch)
    env = {"EASEL_ROOT": str(project), "EASEL_OUTPUTS_DIR": str(outputs),
           "OPENAI_API_KEY": "must-not-pass"}
    request = RunRequest("hello", project, env, model="override-model")

    asyncio.run(DeepSeekAdapter().run(request, lambda *_: None,
                                      _reject_questions, lambda _value: None))

    sent = captured[0]
    patch = outputs / "_harness" / "dsh-model.patch.yml"
    assert sent.command == ("/fake/dsh", "--profile", "acp", "--patch", str(patch))
    assert sent.model == ""  # the overlay already selects the model
    assert sent.env["EASEL_DSH_MODEL_API_KEY"] == "sk-unified-secret"
    assert "OPENAI_API_KEY" not in sent.env
    text = patch.read_text(encoding="utf-8")
    assert "gateway.example/v1" in text and "override-model" in text
    assert "sk-unified-secret" not in text


def test_deepseek_run_without_unified_config_uses_native_config(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    outputs = tmp_path / "outputs"
    stale = outputs / "_harness" / "dsh-model.patch.yml"
    stale.parent.mkdir(parents=True)
    stale.write_text("stale", encoding="utf-8")
    monkeypatch.setattr("easel.harnesses.deepseek.deepseek_command",
                        lambda: ("/fake/dsh", "--profile", "acp"))
    captured = _capture_acp_run(monkeypatch)
    request = RunRequest("hello", project, {"EASEL_ROOT": str(project),
                                            "EASEL_OUTPUTS_DIR": str(outputs)},
                         model="native-model")

    asyncio.run(DeepSeekAdapter().run(request, lambda *_: None,
                                      _reject_questions, lambda _value: None))

    sent = captured[0]
    assert sent.command == ("/fake/dsh", "--profile", "acp")
    assert sent.model == "native-model"
    assert "EASEL_DSH_MODEL_API_KEY" not in sent.env
    assert not stale.exists()


def test_deepseek_resume_capability_accepts_empty_object_flag(tmp_path):
    """Real dsh advertises sessionCapabilities.resume as {} (presence = supported)."""
    calls = []

    class FakeRPC:
        async def call(self, method, params):
            calls.append((method, params))
            return {"configOptions": [{"category": "model", "id": "model"}]}

    result = asyncio.run(DeepSeekAdapter().load_session(
        FakeRPC(), {}, "session-1", {"sessionCapabilities": {"close": {}, "resume": {}}}))
    assert calls[0][0] == "session/resume"
    assert result == {"configOptions": [{"category": "model", "id": "model"}]}
    for capabilities in (
            {"sessionCapabilities": {"resume": False}}, {"sessionCapabilities": {}}, {}):
        with pytest.raises(HarnessError, match="不支持会话续接"):
            asyncio.run(DeepSeekAdapter().load_session(FakeRPC(), {}, "session-1", capabilities))


def test_deepseek_resume_with_empty_object_capability_continues(tmp_path):
    adapter = DeepSeekAdapter()
    bound = []

    async def run(native_id):
        await adapter.run(request_for(tmp_path, "object-resume", native_id=native_id),
                          lambda *_: None, _reject_questions, bound.append)

    asyncio.run(run(""))
    asyncio.run(run(bound[-1]))
    methods = [item.get("method") for item in audit(tmp_path)]
    assert methods.count("session/new") == 1
    assert methods.count("session/resume") == 1
    assert methods.count("session/prompt") == 2


def test_deepseek_wraps_upstream_turn_errors(tmp_path):
    with pytest.raises(HarnessError) as caught:
        asyncio.run(DeepSeekAdapter().run(
            request_for(tmp_path, "turn-error"), lambda *_: None,
            _reject_questions, lambda _value: None))
    message = str(caught.value)
    assert message.startswith("模型服务额度或预算不足（HTTP 400）")
    assert "provider_rejected_request" in message
    assert "本轮失败不会破坏会话" in message
    assert "Internal error" not in message and "{" not in message


def test_friendly_error_maps_common_provider_failures():
    from easel.harnesses.deepseek import friendly_error

    def turn(status, payload):
        return "Agent 协议错误：Internal error: turn failed: " + status + ": " + __import__("json").dumps(payload)

    assert friendly_error("普通错误") == "普通错误"
    auth = friendly_error(turn("401", {"error": {"message": "invalid api key", "code": "invalid_api_key"}}))
    assert auth.startswith("模型服务认证失败（HTTP 401）")
    model = friendly_error(turn("404", {"message": "model not found", "code": "model_not_found"}))
    assert model.startswith("模型不可用或模型名不正确")
    limit = friendly_error(turn("429", {"message": "rate limit exceeded"}))
    assert limit.startswith("模型服务请求受到限流")
    generic = friendly_error(turn("502", {"message": "bad gateway"}))
    assert generic.startswith("模型服务暂时不可用（HTTP 502）")
    fallback = friendly_error("Internal error: turn failed: 400: upstream rejected raw body")
    assert fallback.startswith("模型服务拒绝了本轮请求")
    assert len(fallback) < 400
