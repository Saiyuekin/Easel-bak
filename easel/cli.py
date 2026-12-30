"""Easel CLI — 社媒内容工作流整合层。

用法：
    easel chat                              # 新会话（选画像后进入）
    easel doctor                            # 检查环境
    easel ping                              # 连通性测试
    easel skill <name> -i "..." -p <画像>   # 运行 SKILL
"""

from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from easel.commands.doctor import cmd_doctor
from easel.commands.ping import cmd_ping
from easel.commands.skill import cmd_skill
from easel.persona import list_personas as _list_personas
from easel.persona import chat_turn_message
from easel.persona import load_profile_text
from easel.direct_api import (DirectAPIError, SYSTEM_PROMPT, history_path,
                              read_settings, stream_chat)
from easel.timeouts import TIMEOUT_CHAT
from easel import harnesses
from easel.paths import outputs_dir
from easel.harnesses.base import HarnessError

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROFILES_DIR = PROJECT_ROOT / "profiles"
PROFILE = "easel"


def _proxy_env() -> dict[str, str]:
    """返回带外网代理的环境变量（保护内网直连）。"""
    from easel.runtime_env import proxy_environment

    env = proxy_environment(dict(os.environ),
                            "localhost,127.0.0.1,*.xiaohongshu.com,*.devops.xiaohongshu.com,10.*",
                            env_file=PROJECT_ROOT / ".env")
    env.setdefault("EASEL_ROOT", str(PROJECT_ROOT))
    env.setdefault("EASEL_OUTPUTS_DIR", str(outputs_dir(PROJECT_ROOT)))
    return env

CYAN = "\033[0;36m"
GREEN = "\033[0;32m"
YELLOW = "\033[0;33m"
RED = "\033[0;31m"
DIM = "\033[0;90m"
NC = "\033[0m"


def cmd_chat(_args) -> int:
    """启动 Easel 交互对话（每次新会话）。"""

    print()
    print(f"  {CYAN}Easel{NC} — 社媒内容工作流")
    print()

    # ---- 选择画像 ----
    personas = _list_personas()
    selected_persona = None

    if personas:
        print("  选择用户画像：")
        for i, name in enumerate(personas, 1):
            identity = PROFILES_DIR / name / "identity.md"
            desc = ""
            if identity.is_file():
                for line in identity.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if line and not line.startswith("#") and not line.startswith("<!--"):
                        desc = f"  — {line[:50]}"
                        break
            print(f"    {i}) {name}{desc}")
        print(f"    0) 不使用画像（通用模式）")
        print()

        try:
            choice = input("  请选择 [0]: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0

        if choice and choice != "0":
            try:
                idx = int(choice) - 1
                if 0 <= idx < len(personas):
                    selected_persona = personas[idx]
            except ValueError:
                if choice in personas:
                    selected_persona = choice

    # ---- 每次新会话 ----
    if selected_persona:
        print(f"\n  {GREEN}✓{NC} 画像: {selected_persona}")
    else:
        print(f"\n  {YELLOW}→{NC} 通用模式")

    session_key = f"easel-{time.strftime('%m%d-%H%M%S')}"

    settings = read_settings()
    runtime = harnesses.settings(outputs_dir(PROJECT_ROOT), settings)["runtime"]
    if runtime != "api":
        print(f"  Agent 底座：{runtime}（/exit 退出）")
        print(f"  {DIM}会话: {session_key}{NC}")
        print(f"  {CYAN}Ctrl+C{NC} 退出\n")
        native_id = ""

        def remember(value):
            nonlocal native_id
            native_id = value

        while True:
            try:
                message = input("你：").strip()
                if message in ("/exit", "/quit"):
                    return 0
                if message:
                    # timeout 与 web 路径对齐（TIMEOUT_CHAT=7200）：
                    # chat 可能中途触发制作层任务，console_turn 默认 1800s 会把它掐断。
                    _, native_id = asyncio.run(harnesses.console_turn(
                        chat_turn_message(message, selected_persona), PROJECT_ROOT,
                        {**settings, **_proxy_env()}, native_id, on_bind=remember,
                        timeout=TIMEOUT_CHAT))
                    print()
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            except (HarnessError, asyncio.TimeoutError) as error:
                print(f"\nAgent 执行失败：{error or '请求超时'}")
    if runtime == "api":
        print("  API 直连模式（文字问答；/exit 退出）\n")
        system = SYSTEM_PROMPT
        if selected_persona:
            system += "\n\n当前画像：\n" + load_profile_text(selected_persona)
        async def reply(message):
            async for kind, text in stream_chat(
                    read_settings(), message, system=system,
                    history_file=history_path(outputs_dir(PROJECT_ROOT) / "_sessions", session_key),
                    timeout=TIMEOUT_CHAT):
                if kind == "token":
                    print(text, end="", flush=True)
        while True:
            try:
                message = input("你：").strip()
                if message in ("/exit", "/quit"):
                    return 0
                if message:
                    asyncio.run(asyncio.wait_for(reply(message), TIMEOUT_CHAT))
                    print()
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            except (DirectAPIError, asyncio.TimeoutError) as error:
                print(f"\n❌ {error or 'API 请求超时'}")

    return 0


def _warn_stale_frontend() -> None:
    """frontend 源码比 dist 新（或 dist 缺失）时启动前警告。

    服务托管的是 web/frontend/dist，改了 src 不重建，浏览器会一直跑旧 bundle
    （登录态显示滞后这类 bug 就是这么来的）。只警告不阻塞：dist 缺失时
    app.py 自己回退 web/static，照样能起。
    """
    frontend = PROJECT_ROOT / "web" / "frontend"
    dist = frontend / "dist"
    try:
        # The server uses this entry; touching a copied public asset is not a rebuild.
        dist_mtime = (dist / "index.html").stat().st_mtime if (dist / "index.html").is_file() else None
    except OSError:
        dist_mtime = None
    if dist_mtime is None:
        print(f"{YELLOW}⚠ 前端尚未构建（web/frontend/dist 缺少 index.html）：页面会是回退版。"
              f"请执行：cd web/frontend && npm run build{NC}", file=sys.stderr)
        return
    try:
        watched = [frontend / name for name in ("index.html", "package.json", "package-lock.json", "vite.config.ts")]
        watched.extend(frontend.glob("tsconfig*.json"))
        # The React entry imports this shared stylesheet outside src/.
        watched.append(PROJECT_ROOT / "web" / "static" / "dropdown.css")
        for sub in ("src", "public"):
            d = frontend / sub
            if d.is_dir():
                watched.extend(f for f in d.rglob("*") if f.is_file())
        watched = [f for f in watched if f.is_file()]
        newest_src = max((f.stat().st_mtime for f in watched), default=0)
    except OSError:
        return
    if newest_src > dist_mtime:
        print(f"{YELLOW}⚠ web/frontend 源码比 dist 新 —— 改了前端还没重建，"
              f"浏览器会继续跑旧 bundle。请执行：cd web/frontend && npm run build{NC}",
              file=sys.stderr)


def _warn_unwritable_profiles_dir(profiles_dir: Path | None = None) -> None:
    """浏览器登录态目录不可写时启动前警告。

    从受限沙箱/代理工具里启动 easel web 时，工作区外写入会被拒（EPERM），
    所有登录 runner 在 profile.mkdir 处崩溃（退出码 1），扫码/窗口登录全挂。
    探针：真实建删一个临时文件，等价于登录 runner 要做的最小写操作。
    """
    d = profiles_dir or (Path.home() / ".easel-browser-profiles")
    try:
        import tempfile
        d.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=d) as probe:
            probe.write(b"ok")
    except OSError:
        print(f"{RED}⚠ 浏览器登录态目录不可写：{d}{NC}\n"
              f"{RED}  各平台扫码/窗口登录会全部失败（子进程 EPERM）。请在终端里直接运行"
              f" easel web，不要从受限沙箱或文件权限受限的工具里启动。{NC}",
              file=sys.stderr)


def _scheduler_mode(value: str | None) -> str:
    """Resolve scheduler mode from ``--scheduler`` and EASEL_SCHEDULER env."""
    mode = (value or "auto").strip().lower()
    if mode not in ("auto", "sidecar", "off"):
        mode = "auto"
    if mode == "auto":
        env_value = os.environ.get("EASEL_SCHEDULER", "").strip().lower()
        if env_value in ("off", "0", "false", "no", "disable", "disabled"):
            return "off"
        return "sidecar"
    return mode


class _SchedulerSidecar:
    """Supervise ``easel.automation.scheduler`` as a child process of ``easel web``.

    Exit code 3 means a standalone scheduler already owns the project lock; in
    that case supervision stops instead of restarting the sidecar.
    """

    def __init__(self, env: dict[str, str]):
        self.env = dict(env)
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._log_path = outputs_dir(PROJECT_ROOT) / "_automation" / "scheduler-sidecar.log"

    def start(self) -> None:
        try:
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        self._thread = threading.Thread(target=self._run, name="easel-scheduler-sidecar", daemon=True)
        self._thread.start()

    def _spawn(self) -> subprocess.Popen:
        stream = self._log_path.open("ab")
        try:
            return subprocess.Popen(
                [sys.executable, "-m", "easel.automation.scheduler", "--root", str(PROJECT_ROOT)],
                cwd=str(PROJECT_ROOT), stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                env=self.env)
        finally:
            stream.close()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                proc = self._spawn()
            except OSError:
                if self._stop.wait(5):
                    return
                continue
            with self._lock:
                self._proc = proc
            code = proc.wait()
            with self._lock:
                self._proc = None
            if self._stop.is_set():
                return
            if code == 3:  # standalone scheduler already owns the lock
                return
            if self._stop.wait(3):
                return

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                except OSError:
                    pass
        if self._thread is not None:
            self._thread.join(timeout=5)


def cmd_web(args) -> int:
    """启动 Web 工作台（FastAPI + React），默认 http://localhost:7860。"""
    from easel.runtime_env import web_environment

    port = getattr(args, "port", 7860)
    _warn_stale_frontend()
    _warn_unwritable_profiles_dir()
    env = web_environment(_proxy_env())
    env["EASEL_PORT"] = str(port)
    script = PROJECT_ROOT / "web" / "app.py"
    if not script.is_file():
        print(f"{RED}未找到 web/app.py{NC} — 安装可能不完整，请重跑 `bash setup.sh`。",
              file=sys.stderr)
        return 1
    sidecar = None
    if _scheduler_mode(getattr(args, "scheduler", None)) == "sidecar":
        sidecar = _SchedulerSidecar(env)
        sidecar.start()
    # 透传子进程返回码：端口占用/依赖缺失导致 app.py 立刻退出时，调用方
    # （自启/CI/脚本）能据此判断启动是否成功，而非恒拿到 0。
    try:
        result = subprocess.run(
            [sys.executable, str(script)],
            cwd=str(PROJECT_ROOT),
            env=env,
        )
        return result.returncode
    finally:
        if sidecar is not None:
            sidecar.stop()


def cmd_scheduler(args) -> int:
    """运行自动化调度进程（sidecar 或 systemd 独立服务）。"""
    from easel.automation.scheduler import run_scheduler

    return run_scheduler(PROJECT_ROOT, tick_seconds=getattr(args, "tick_seconds", 15))


def cmd_automation(args) -> int:
    """自动化任务 CLI：list / trigger / tick / run。"""
    from easel.automation.store import AutomationStore

    action = getattr(args, "action", "")
    store = AutomationStore(outputs_dir(PROJECT_ROOT) / "_automation" / "automation.db")
    if action == "list":
        tasks = store.list_tasks()
        if not tasks:
            print("暂无自动化任务")
            return 0
        for task in tasks:
            state = "启用" if task["enabled"] else "停用"
            print(f"{task['id']} [{state}] {task['name']} ({task['kind']}) "
                  f"next={task['next_run_at'] or '-'} last={task['last_status'] or '-'}")
        return 0
    if action == "trigger":
        try:
            run = store.enqueue_manual(args.task_id)
        except (KeyError, ValueError) as error:
            print(f"触发失败：{error}", file=sys.stderr)
            return 1
        print(f"已排队：{run['id']}（任务 {args.task_id}）")
        return 0
    if action == "tick":
        from easel.automation.scheduler import tick

        summary = tick(PROJECT_ROOT, store=store, log=print)
        print(f"已启动 {len(summary['launched'])} 个运行")
        return 0
    if action == "run":
        from easel.automation.runner import run_run

        try:
            status = run_run(args.run_id, root=PROJECT_ROOT, store=store)
        except (ValueError, OSError) as error:
            print(f"执行失败：{error}", file=sys.stderr)
            return 1
        print(f"运行结束：{status}")
        return 0 if status == "ok" else 1
    print("未知 automation 子命令", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="easel",
        description="Easel — 社媒内容工作流整合层 CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # chat
    p_chat = sub.add_parser("chat", help="交互对话（新会话）")
    p_chat.set_defaults(func=cmd_chat)

    # doctor
    p_doctor = sub.add_parser("doctor", help="检查环境")
    p_doctor.set_defaults(func=cmd_doctor)

    # ping
    p_ping = sub.add_parser("ping", help="连通性测试")
    p_ping.set_defaults(func=cmd_ping)

    # skill
    p_skill = sub.add_parser("skill", help="运行 SKILL（自动路由）")
    p_skill.add_argument("name", help="SKILL 名称")
    p_skill.add_argument("--input", "-i", required=True, help="输入内容")
    p_skill.add_argument("--profile", "-p", default=None, help="用户画像名称")
    p_skill.set_defaults(func=cmd_skill)

    # web
    p_web = sub.add_parser("web", help="启动 Web UI")
    p_web.add_argument("--port", type=int, default=7860, help="端口（默认 7860）")
    p_web.add_argument("--scheduler", choices=("auto", "sidecar", "off"), default="auto",
                       help="自动化调度模式：auto/sidecar 随 web 启动 sidecar，off 不启动（默认 auto）")
    p_web.set_defaults(func=cmd_web)

    # scheduler（自动化调度进程：sidecar 或独立服务）
    p_sched = sub.add_parser("scheduler", help="启动自动化调度进程（处理定时任务）")
    p_sched.add_argument("--tick-seconds", type=int, default=15, help="检查间隔秒数（默认 15）")
    p_sched.set_defaults(func=cmd_scheduler)

    # automation（任务管理与执行）
    p_auto = sub.add_parser("automation", help="自动化任务：列表 / 触发 / 执行")
    auto_sub = p_auto.add_subparsers(dest="action", required=True)
    auto_sub.add_parser("list", help="列出自动化任务").set_defaults(func=cmd_automation)
    p_tick = auto_sub.add_parser("tick", help="执行一次到期检查（供系统定时器调用）")
    p_tick.set_defaults(func=cmd_automation)
    p_run = auto_sub.add_parser("run", help="执行指定运行记录（供调度器调用）")
    p_run.add_argument("--run-id", required=True)
    p_run.set_defaults(func=cmd_automation)
    p_trig = auto_sub.add_parser("trigger", help="手动排队运行一次任务")
    p_trig.add_argument("task_id")
    p_trig.set_defaults(func=cmd_automation)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except HarnessError as error:
        print(f"Agent 设置错误：{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
