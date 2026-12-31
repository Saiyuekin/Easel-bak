"""Scheduled automation: timing, SQLite store, prompts, runner, tick, Web API."""
from __future__ import annotations

from datetime import datetime, timedelta
import time
from types import SimpleNamespace

import pytest

from easel.automation import notify, prompts, runner, schedule, scheduler
from easel.automation.store import AutomationStore
from easel.harnesses.base import HarnessError


# ── timing ────────────────────────────────────────────────────────────

def test_validate_timing_shapes_and_errors():
    assert schedule.validate_timing({"kind": "daily", "time": "8:05"}) == {"kind": "daily", "time": "08:05"}
    assert schedule.validate_timing({"kind": "weekly", "days": ["mon", "wed"], "time": "09:00"}) == {
        "kind": "weekly", "days": [0, 2], "time": "09:00"}
    assert schedule.validate_timing({"kind": "interval", "minutes": 60}) == {"kind": "interval", "minutes": 60}
    assert schedule.validate_timing({"kind": "cron", "expression": "0  9 * * 1-5"}) == {
        "kind": "cron", "expression": "0 9 * * 1-5"}
    for bad in ({"kind": "daily", "time": "24:00"}, {"kind": "daily", "time": "9"},
                {"kind": "weekly", "days": []}, {"kind": "interval", "minutes": 0},
                {"kind": "cron", "expression": "bad"}, {"kind": "hourly"}, None):
        with pytest.raises(ValueError):
            schedule.validate_timing(bad)


def test_next_run_at_for_all_kinds():
    now = datetime(2026, 12, 30, 10, 0)  # Wednesday
    assert schedule.next_run_at({"kind": "daily", "time": "08:00"}, now) == datetime(2026, 12, 31, 8, 0)
    assert schedule.next_run_at({"kind": "daily", "time": "11:30"}, now) == datetime(2026, 12, 30, 11, 30)
    assert schedule.next_run_at({"kind": "weekly", "days": [0, 2], "time": "09:00"}, now) == datetime(2027, 1, 4, 9, 0)
    assert schedule.next_run_at({"kind": "interval", "minutes": 30}, now) == datetime(2026, 12, 30, 10, 30)
    assert schedule.next_run_at({"kind": "cron", "expression": "0 9 * * 1-5"}, now) == datetime(2026, 12, 31, 9, 0)


def test_describe_timing():
    assert schedule.describe_timing({"kind": "daily", "time": "08:00"}) == "每天 08:00"
    assert "周一" in schedule.describe_timing({"kind": "weekly", "days": ["mon"], "time": "09:00"})
    assert schedule.describe_timing({"kind": "interval", "minutes": 120}) == "每 2 小时"
    assert schedule.describe_timing({"kind": "cron", "expression": "0 9 * * 1-5"}) == "Cron: 0 9 * * 1-5"


# ── store ─────────────────────────────────────────────────────────────

def _store(tmp_path) -> AutomationStore:
    return AutomationStore(tmp_path / "automation.db")


def test_store_task_crud_recomputes_next_run(tmp_path):
    store = _store(tmp_path)
    task = store.create_task(name="每日选题", kind="daily-topics",
                             timing={"kind": "daily", "time": "08:00"},
                             config={"persona": "p"}, prompt="", enabled=True)
    assert task["enabled"] is True and task["next_run_at"]
    assert store.list_tasks()[0]["id"] == task["id"]

    updated = store.update_task(task["id"], {"name": "改名", "timing": {"kind": "interval", "minutes": 30}})
    assert updated["name"] == "改名" and updated["timing"] == {"kind": "interval", "minutes": 30}
    disabled = store.update_task(task["id"], {"enabled": False})
    assert disabled["next_run_at"] is None
    reenabled = store.update_task(task["id"], {"enabled": True})
    assert reenabled["next_run_at"] is not None
    assert store.delete_task(task["id"]) is True
    assert store.get_task(task["id"]) is None


def test_claim_scheduled_is_idempotent(tmp_path):
    store = _store(tmp_path)
    past = datetime.now() - timedelta(minutes=5)
    task = store.create_task(name="热点", kind="hot-scan",
                             timing={"kind": "interval", "minutes": 1}, now=past)
    due = store.due_tasks(datetime.now().isoformat(timespec="seconds"))
    assert [item["id"] for item in due] == [task["id"]]

    next_iso = schedule.next_run_at(task["timing"], datetime.now()).isoformat(timespec="seconds")
    first = store.claim_scheduled(task["id"], task["next_run_at"], next_iso, time.time())
    assert first is not None and first["status"] == "queued" and first["trigger"] == "scheduled"
    second = store.claim_scheduled(task["id"], task["next_run_at"], next_iso, time.time())
    assert second is None
    assert store.get_task(task["id"])["next_run_at"] == next_iso


def test_manual_queue_claim_and_busy_guard(tmp_path):
    store = _store(tmp_path)
    task = store.create_task(name="选题", kind="daily-topics", timing={"kind": "daily", "time": "08:00"})
    run = store.enqueue_manual(task["id"])
    assert run["status"] == "queued" and run["trigger"] == "manual"
    claimed = store.claim_queued(time.time(), limit=3)
    assert [item["id"] for item in claimed] == [run["id"]]
    assert store.get_run(run["id"])["status"] == "running"

    # A second queued run waits while the first is still running.
    second = store.enqueue_manual(task["id"])
    assert store.claim_queued(time.time(), limit=3) == []
    store.finish_run(run["id"], "ok", result_path="outputs/x.md")
    assert store.get_task(task["id"])["last_status"] == "ok"
    claimed = store.claim_queued(time.time(), limit=3)
    assert [item["id"] for item in claimed] == [second["id"]]
    store.finish_run(second["id"], "failed", error="boom")
    assert store.get_run(second["id"])["error"] == "boom"


def test_heartbeat_stale_and_status(tmp_path):
    store = _store(tmp_path)
    store.heartbeat(1234, now_ts=100.0)
    status = store.scheduler_status()
    assert status["pid"] == 1234 and status["heartbeat_at"] == 100.0

    task = store.create_task(name="慢任务", kind="custom", timing={"kind": "daily", "time": "08:00"})
    run = store.enqueue_manual(task["id"])
    store.claim_queued(time.time(), limit=1)
    with store._connect() as conn:
        conn.execute("UPDATE runs SET started_at = ?, timeout_seconds = 60 WHERE id = ?", (100.0, run["id"]))
    stale = store.stale_running(500.0)
    assert [item["id"] for item in stale] == [run["id"]]
    store.finish_run(run["id"], "timeout", error="timeout")
    assert store.get_run(run["id"])["status"] == "timeout"


# ── prompts ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("kind", list(prompts.KINDS))
def test_build_prompt_mentions_report_and_kind(kind, tmp_path):
    task = {"kind": kind, "name": "测试任务", "prompt": "自定义说明内容",
            "config": {"persona": "", "platforms": ["xiaohongshu"], "topic_count": 2,
                       "min_score": 60, "draft_count": 1, "days": 3}}
    prompt = prompts.build_prompt(task, tmp_path, tmp_path / "run", datetime(2026, 12, 30, 8, 0))
    assert "report.md" in prompt and str(tmp_path / "run") in prompt
    if kind in ("daily-topics", "hot-scan", "writing-eval", "plan-schedule"):
        assert "小红书" in prompt
    if kind == "custom":
        assert "自定义说明内容" in prompt
    if kind == "daily-topics":
        assert "skill-topic-evaluator" in prompt and "skill-post-scorer" in prompt
        assert "topics.json" in prompt


def test_default_config_matches_kind_fields():
    assert prompts.default_config("hot-scan") == {"platforms": ["xiaohongshu", "douyin", "zhihu"]}
    assert "draft_count" in prompts.default_config("daily-topics")


# ── notify ────────────────────────────────────────────────────────────

def test_resolve_notify_from_env_file_and_direct(tmp_path):
    (tmp_path / ".env").write_text("EASEL_WECOM_HOOK=https://example.test/hook\n", encoding="utf-8")
    resolved = notify.resolve_notify({"notify": {"channel": "wecom", "webhook_env": "EASEL_WECOM_HOOK"}}, tmp_path)
    assert resolved == {"channel": "wecom", "webhook": "https://example.test/hook"}
    direct = notify.resolve_notify({"notify": {"channel": "feishu", "webhook": "https://x.test"}}, tmp_path)
    assert direct == {"channel": "feishu", "webhook": "https://x.test"}
    assert notify.resolve_notify({"notify": {"channel": "wecom", "webhook_env": "MISSING"}}, tmp_path) is None
    assert notify.resolve_notify({"notify": {"channel": ""}}, tmp_path) is None
    assert notify.clip_text("abcdef", 12) == "abcdef"
    assert "已截断" in notify.clip_text("x" * 50, 30)


def test_send_notification_builds_notify_cli(monkeypatch):
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(notify.subprocess, "run", fake_run)
    ok, _ = notify.send_notification({"channel": "wecom", "webhook": "https://hook"}, "标题", "正文")
    assert ok is True
    assert calls[0][1:3] == [str(notify.NOTIFY_SCRIPT), "send"]
    assert "--channel" in calls[0] and "wecom" in calls[0]

    def fail_run(argv, **kwargs):
        return SimpleNamespace(returncode=1, stdout="", stderr="bad webhook")

    monkeypatch.setattr(notify.subprocess, "run", fail_run)
    ok, detail = notify.send_notification({"channel": "wecom", "webhook": "https://hook"}, "t", "b")
    assert ok is False and "bad webhook" in detail


# ── runner ────────────────────────────────────────────────────────────

def test_runner_executes_fake_agent_and_records_result(monkeypatch, tmp_path):
    store = AutomationStore(tmp_path / "outputs" / "_automation" / "automation.db")
    task = store.create_task(name="每日选题", kind="daily-topics",
                             timing={"kind": "daily", "time": "08:00"},
                             config={"persona": "", "platforms": ["xiaohongshu"], "notify": {}})
    run = store.enqueue_manual(task["id"])
    store.claim_queued(time.time(), limit=1)

    class FakeAdapter:
        async def run(self, request, emit, ask, bind):
            run_dir = tmp_path / "outputs" / "_automation" / "runs" / run["id"]
            (run_dir / "report.md").write_text("# 日报\n选题 A", encoding="utf-8")
            answers = await ask([{"questionId": "permission", "question": "执行授权",
                                  "options": [{"label": "1. Allow"}, {"label": "2. Reject"}]}])
            assert answers["permission"] == ["1. Allow"]
            emit("token", "已完成")
            emit("activity", "工具：write")

    import easel.harnesses as harnesses
    monkeypatch.setattr(runner, "_resolve_engine", lambda root, env: ("deepseek", ""))
    monkeypatch.setattr(harnesses, "describe", lambda runtime: {"installed": True, "label": "DeepSeek Harness"})
    monkeypatch.setattr(harnesses, "adapter", lambda runtime: FakeAdapter())

    status = runner.run_run(run["id"], root=tmp_path, store=store)
    assert status == "ok"
    row = store.get_run(run["id"])
    assert row["status"] == "ok" and row["result_path"].endswith("report.md")
    assert "自动授权" in row["log_tail"]
    assert store.get_task(task["id"])["last_status"] == "ok"


def test_runner_failure_timeout_and_notify(monkeypatch, tmp_path):
    store = AutomationStore(tmp_path / "outputs" / "_automation" / "automation.db")
    task = store.create_task(name="失败任务", kind="custom", prompt="做点事",
                             timing={"kind": "daily", "time": "08:00"},
                             config={"notify": {"channel": "wecom", "webhook": "https://hook"}})
    run = store.enqueue_manual(task["id"])
    store.claim_queued(time.time(), limit=1)

    class FailingAdapter:
        async def run(self, request, emit, ask, bind):
            raise HarnessError("模型不可用")

    import easel.harnesses as harnesses
    monkeypatch.setattr(runner, "_resolve_engine", lambda root, env: ("deepseek", ""))
    monkeypatch.setattr(harnesses, "describe", lambda runtime: {"installed": True, "label": "DeepSeek Harness"})
    monkeypatch.setattr(harnesses, "adapter", lambda runtime: FailingAdapter())
    sent = []
    monkeypatch.setattr(notify, "resolve_notify", lambda config, root: {"channel": "wecom", "webhook": "https://hook"})
    monkeypatch.setattr(notify, "send_notification",
                        lambda resolved, title, text: (sent.append((title, text)) or (True, "ok")))

    assert runner.run_run(run["id"], root=tmp_path, store=store) == "failed"
    row = store.get_run(run["id"])
    assert row["status"] == "failed" and "模型不可用" in (row["error"] or "")
    assert sent and "失败" in sent[0][0]

    # Timeout path with a tiny timeout.
    run2 = store.enqueue_manual(task["id"])
    store.claim_queued(time.time(), limit=1)
    class SlowAdapter:
        async def run(self, request, emit, ask, bind):
            await __import__("asyncio").sleep(5)

    monkeypatch.setattr(harnesses, "adapter", lambda runtime: SlowAdapter())
    monkeypatch.setattr(runner, "_timeout_for", lambda config: 0.05)
    assert runner.run_run(run2["id"], root=tmp_path, store=store) == "timeout"
    assert store.get_run(run2["id"])["status"] == "timeout"


# ── scheduler tick ────────────────────────────────────────────────────

def test_tick_launches_due_task_and_queued_manual_run(tmp_path):
    store = AutomationStore(tmp_path / "outputs" / "_automation" / "automation.db")
    past = datetime.now() - timedelta(minutes=5)
    task = store.create_task(name="热点扫描", kind="hot-scan",
                             timing={"kind": "interval", "minutes": 1}, now=past)
    spawned = []

    def fake_spawn(run_id, root):
        spawned.append(run_id)
        return SimpleNamespace(pid=4321 + len(spawned))

    summary = scheduler.tick(tmp_path, store=store, spawn=fake_spawn, now=datetime.now())
    assert len(summary["launched"]) == 1 and len(spawned) == 1
    run = store.list_runs(task_id=task["id"])[0]
    assert run["trigger"] == "scheduled" and run["status"] == "running"
    assert run["pid"] is not None
    assert store.get_task(task["id"])["next_run_at"] > datetime.now().isoformat(timespec="seconds")

    # Manual run is claimed on the next tick; the same task is busy so it waits.
    manual = store.enqueue_manual(task["id"])
    summary = scheduler.tick(tmp_path, store=store, spawn=fake_spawn, now=datetime.now())
    assert summary["launched"] == []
    store.finish_run(run["id"], "ok")
    summary = scheduler.tick(tmp_path, store=store, spawn=fake_spawn, now=datetime.now())
    assert manual["id"] in summary["launched"]


def test_tick_marks_stale_running_as_timeout(tmp_path):
    store = AutomationStore(tmp_path / "outputs" / "_automation" / "automation.db")
    task = store.create_task(name="慢", kind="custom", timing={"kind": "daily", "time": "08:00"})
    run = store.enqueue_manual(task["id"])
    store.claim_queued(time.time(), limit=1)
    with store._connect() as conn:
        conn.execute("UPDATE runs SET started_at = ?, timeout_seconds = 10 WHERE id = ?", (1.0, run["id"]))
    summary = scheduler.tick(tmp_path, store=store, spawn=lambda *_: SimpleNamespace(pid=1), now_ts=5000.0)
    assert summary["stale"] == [run["id"]]
    assert store.get_run(run["id"])["status"] == "timeout"


# ── Web API ───────────────────────────────────────────────────────────

def _client(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    import web.app as web

    monkeypatch.setattr(web, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(web, "OUTPUTS_DIR", tmp_path / "outputs")
    local = "http://127.0.0.1:7860"
    return TestClient(web.app, base_url=local, client=("127.0.0.1", 51234),
                      headers={"Origin": local})


def test_automation_api_task_lifecycle(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        status = client.get("/api/automation/status")
        assert status.status_code == 200
        body = status.json()
        kinds = {item["id"] for item in body["kinds"]}
        assert {"daily-topics", "hot-scan", "progress-check", "writing-eval", "plan-schedule", "custom"} <= kinds
        assert body["scheduler"]["online"] is False

        created = client.post("/api/automation/tasks", json={
            "name": "每日选题", "kind": "daily-topics",
            "timing": {"kind": "daily", "time": "08:00"},
            "config": {"persona": "", "platforms": ["xiaohongshu"], "topic_count": 3},
        })
        assert created.status_code == 200
        task = created.json()
        assert task["timing_text"] == "每天 08:00" and task["kind_label"] == "每日选题流水线"
        task_id = task["id"]

        assert client.get("/api/automation/tasks").json()["tasks"][0]["id"] == task_id

        updated = client.put(f"/api/automation/tasks/{task_id}", json={
            "name": "改", "timing": {"kind": "weekly", "days": ["mon"], "time": "09:30"}, "enabled": False})
        assert updated.status_code == 200
        assert updated.json()["enabled"] is False and "周一" in updated.json()["timing_text"]

        bad = client.post("/api/automation/tasks", json={
            "name": "坏", "kind": "nope", "timing": {"kind": "daily", "time": "08:00"}})
        assert bad.status_code == 400
        bad_time = client.post("/api/automation/tasks", json={
            "name": "坏", "kind": "hot-scan", "timing": {"kind": "cron", "expression": "bad"}})
        assert bad_time.status_code == 400

        queued = client.post(f"/api/automation/tasks/{task_id}/run")
        assert queued.status_code == 200
        run_id = queued.json()["runId"]
        runs = client.get("/api/automation/runs", params={"task_id": task_id}).json()["runs"]
        assert runs[0]["id"] == run_id and runs[0]["status"] == "queued"
        detail = client.get(f"/api/automation/runs/{run_id}")
        assert detail.status_code == 200 and detail.json()["report"] == ""

        assert client.delete(f"/api/automation/tasks/{task_id}").status_code == 200
        assert client.delete(f"/api/automation/tasks/{task_id}").status_code == 404
        assert client.post("/api/automation/tasks/missing/run").status_code == 404


def test_scheduler_mode_resolution(monkeypatch):
    from easel import cli
    monkeypatch.delenv("EASEL_SCHEDULER", raising=False)
    assert cli._scheduler_mode(None) == "sidecar"
    assert cli._scheduler_mode("off") == "off"
    monkeypatch.setenv("EASEL_SCHEDULER", "off")
    assert cli._scheduler_mode("auto") == "off"
    assert cli._scheduler_mode("sidecar") == "sidecar"


def test_cli_automation_list_and_trigger(monkeypatch, tmp_path, capsys):
    from easel import cli
    from easel.automation.store import AutomationStore

    monkeypatch.setattr(cli, "PROJECT_ROOT", tmp_path)
    store = AutomationStore(tmp_path / "outputs" / "_automation" / "automation.db")
    task = store.create_task(name="每日选题", kind="daily-topics", timing={"kind": "daily", "time": "08:00"})

    assert cli.cmd_automation(SimpleNamespace(action="list")) == 0
    out = capsys.readouterr().out
    assert task["id"] in out and "每日选题" in out

    assert cli.cmd_automation(SimpleNamespace(action="trigger", task_id=task["id"])) == 0
    assert "已排队" in capsys.readouterr().out
    assert cli.cmd_automation(SimpleNamespace(action="list")) == 0


def test_scheduler_sidecar_stops_when_lock_is_held(monkeypatch, tmp_path):
    from easel import cli

    monkeypatch.setattr(cli, "PROJECT_ROOT", tmp_path)
    calls = []

    class FakeProc:
        pid = 999

        def wait(self, timeout=None):
            return 3

        def poll(self):
            return 3

        def terminate(self):
            pass

        def kill(self):
            pass

    monkeypatch.setattr(cli.subprocess, "Popen", lambda argv, **kw: (calls.append(argv) or FakeProc()))
    sidecar = cli._SchedulerSidecar({})
    sidecar.start()
    deadline = time.time() + 3
    while not calls and time.time() < deadline:
        time.sleep(0.02)
    sidecar.stop()
    assert calls and calls[0][:3] == [cli.sys.executable, "-m", "easel.automation.scheduler"]


def test_build_env_prefers_dotenv_llm_config_over_stale_process_env(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text(
        "EASEL_DIRECT_API_BASE_URL=https://gateway.example/v1\n"
        "EASEL_DIRECT_API_MODEL=new-model\n"
        "EASEL_DIRECT_API_KEY=new-secret\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("EASEL_DIRECT_API_BASE_URL", "https://old.example/v1")
    monkeypatch.setenv("EASEL_DIRECT_API_MODEL", "old-model")
    monkeypatch.setenv("EASEL_DIRECT_API_KEY", "old-secret")
    env = runner._build_env(tmp_path)
    assert env["EASEL_DIRECT_API_BASE_URL"] == "https://gateway.example/v1"
    assert env["EASEL_DIRECT_API_MODEL"] == "new-model"
    assert env["EASEL_DIRECT_API_KEY"] == "new-secret"
