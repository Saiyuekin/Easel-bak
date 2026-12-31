"""Execute one queued automation run inside its own subprocess.

Invoked by the scheduler as ``python -m easel.automation.runner --run-id <id>``;
also used directly by ``easel automation run --run-id <id>``. The Agent runs
through the configured harness (DeepSeek Harness by default), with automatic
approval for workspace-scoped tool calls since nobody is watching a chat.
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime
import os
import sys
from pathlib import Path

from easel.harnesses.base import HarnessError, RunRequest
from easel.paths import outputs_dir

from . import notify, prompts
from .store import AutomationStore, _timeout_for

PROJECT_ROOT = Path(__file__).resolve().parents[2]
AUTOMATION_STATUSES = ("queued", "running", "ok", "failed", "timeout", "cancelled")


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, raw = line.split("=", 1)
            values[key.strip()] = raw.strip().strip("\"'")
    except OSError:
        pass
    return values


_PAGE_LLM_KEYS = ("EASEL_DIRECT_API_BASE_URL", "EASEL_DIRECT_API_MODEL", "EASEL_DIRECT_API_KEY")


def _build_env(root: Path) -> dict[str, str]:
    from easel.runtime_env import proxy_environment

    dotenv = _read_env_file(root / ".env")
    env = dict(dotenv)
    env.update(os.environ)
    # 页面保存的 LLM 配置写入 .env；systemd EnvironmentFile 启动时已把旧值复制进
    # 调度器/本进程环境，若继续让 os.environ 优先，保存后自动化仍会用旧模型。
    for key in _PAGE_LLM_KEYS:
        if key in dotenv:
            env[key] = dotenv[key]
    env = proxy_environment(env, "localhost,127.0.0.1,10.*", env_file=root / ".env")
    env["EASEL_ROOT"] = str(root)
    env["EASEL_PUBLISH_MODE"] = "manual"  # background runs never auto-publish
    env["EASEL_OUTPUTS_DIR"] = str(outputs_dir(root, env))
    return env


def _resolve_engine(root: Path, env: dict[str, str]) -> tuple[str, str]:
    from easel.harnesses import settings as harness_settings

    try:
        config = harness_settings.settings(outputs_dir(root, env), env)
        runtime = config["runtime"]
        model = config["models"].get(runtime, "")
    except HarnessError:
        runtime, model = "deepseek", ""
    if runtime == "api":
        runtime = "deepseek"  # background automation needs a tool-capable agent
    return runtime, model


def _auto_ask(emit_log):
    async def ask(questions):
        answers: dict[str, list[str]] = {}
        for question in questions:
            options = question.get("options") or []
            labels = [str(option.get("label", "")) for option in options]
            choice = next((label for label in labels
                           if any(token in label.lower()
                                  for token in ("allow", "允许", "approve", "批准"))),
                          labels[0] if labels else "")
            if choice:
                answers[question["questionId"]] = [choice]
                emit_log(f"自动授权：{str(question.get('question', ''))[:120]} -> {choice}")
        return answers
    return ask


def _report_text(report_path: Path, agent_output: str) -> str:
    try:
        if report_path.is_file():
            return report_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        pass
    return agent_output


def run_run(run_id: str, root: Path | str = PROJECT_ROOT,
            store: AutomationStore | None = None, log=None) -> str:
    """Execute one run row end-to-end and persist its outcome; returns final status."""
    root = Path(root)
    store = store or AutomationStore(outputs_dir(root) / "_automation" / "automation.db")
    run = store.get_run(run_id)
    if run is None:
        raise ValueError(f"未知运行记录：{run_id}")
    task = store.get_task(run["task_id"])
    run_dir = outputs_dir(root) / "_automation" / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    log_path = run_dir / "run.log"
    log_lines: list[str] = []

    def emit_log(text: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        line = f"[{stamp}] {text}"
        log_lines.append(line)
        try:
            with log_path.open("a", encoding="utf-8") as stream:
                stream.write(line + "\n")
        except OSError:
            pass
        if log:
            try:
                log(line)
            except Exception:  # noqa: BLE001
                pass

    store.mark_started(run_id, os.getpid())
    emitted_output: list[str] = []

    def emit(kind: str, text: str) -> None:
        if kind == "token":
            emitted_output.append(text)
        elif text:
            emit_log(f"{kind}: {text}")

    status = "failed"
    error: str | None = None
    try:
        if task is None:
            raise HarnessError("任务不存在或已被删除")
        config = task.get("config") if isinstance(task.get("config"), dict) else {}
        timeout = _timeout_for(config)
        now = datetime.now()
        prompt = prompts.build_prompt(task, root, run_dir, now)
        env = _build_env(root)
        runtime, model = _resolve_engine(root, env)
        from easel.harnesses import adapter, describe

        info = describe(runtime)
        if not info.get("installed"):
            raise HarnessError(f"{info.get('label', runtime)} 未安装或不可用；无法执行后台自动化")
        emit_log(f"开始执行任务：{task.get('name', '')}（{task.get('kind', '')}，引擎 {runtime}）")
        request = RunRequest(prompt, root, {**env, "EASEL_AGENT_RUNTIME": runtime},
                             "", model, "workspace-write", timeout,
                             session_key=f"automation:{task.get('id', run_id)}")
        ask = _auto_ask(emit_log)

        async def execute():
            await asyncio.wait_for(
                adapter(runtime).run(request, emit, ask, lambda _value: None),
                timeout=timeout)

        asyncio.run(execute())
        status = "ok"
    except asyncio.TimeoutError:
        status, error = "timeout", f"执行超时（{_timeout_for(task.get('config') if task else {})} 秒）"
        emit_log(error)
    except HarnessError as exc:
        status, error = "failed", str(exc)
        emit_log(f"失败：{error}")
    except Exception as exc:  # noqa: BLE001 — record any failure on the run row
        status, error = "failed", f"{type(exc).__name__}: {exc}"
        emit_log(f"失败：{error}")

    agent_output = "".join(emitted_output).strip()
    if agent_output:
        try:
            (run_dir / "agent-output.md").write_text(agent_output, encoding="utf-8")
        except OSError:
            pass
    report_path = run_dir / "report.md"
    if status == "ok" and not report_path.is_file() and agent_output:
        try:
            report_path.write_text(agent_output + "\n", encoding="utf-8")
        except OSError:
            pass
    result_path = None
    try:
        result_path = report_path.resolve().relative_to(root.resolve()).as_posix()
    except (OSError, ValueError):
        result_path = None

    if task is not None:
        config = task.get("config") if isinstance(task.get("config"), dict) else {}
        resolved = notify.resolve_notify(config, root)
        if resolved:
            notify_cfg = config.get("notify") if isinstance(config.get("notify"), dict) else {}
            on_failure = notify_cfg.get("on_failure", True)
            if status == "ok" or on_failure:
                if status == "ok":
                    body_text = _report_text(report_path, agent_output) or "任务已完成，但没有生成报告内容。"
                    title = f"Easel 自动化 · {task.get('name', '')}"
                else:
                    body_text = f"任务执行{status}：{error or '未知错误'}\n产物目录：{run_dir}"
                    title = f"Easel 自动化 · {task.get('name', '')}（{status}）"
                try:
                    max_chars = int(notify_cfg.get("max_chars") or notify.DEFAULT_TEXT_LIMIT)
                except (TypeError, ValueError):
                    max_chars = notify.DEFAULT_TEXT_LIMIT
                body = notify.clip_text(body_text, max(200, min(4000, max_chars)))
                body += f"\n\n—— Easel 自动化 · {datetime.now().strftime('%Y-%m-%d %H:%M')} · 运行 {run_id}"
                ok, detail = notify.send_notification(resolved, title, body)
                emit_log("通知发送成功" if ok else f"通知发送失败：{detail}")

    try:
        store.finish_run(run_id, status, result_path=result_path,
                         log_tail="\n".join(log_lines), error=error)
    except Exception as exc:  # noqa: BLE001
        print(f"记录运行结果失败：{type(exc).__name__}: {exc}", file=sys.stderr)
    return status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="easel.automation.runner")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--root", default=str(PROJECT_ROOT))
    args = parser.parse_args(argv)
    try:
        status = run_run(args.run_id, root=Path(args.root))
    except (ValueError, OSError) as error:
        print(f"自动化运行失败：{error}", file=sys.stderr)
        return 1
    return 0 if status == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
