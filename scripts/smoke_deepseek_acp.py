"""Smoke test: resolve dsh and run a real ACP handshake against dsh --profile acp."""
import asyncio
import json
import sys
import time

MODEL_OVERRIDE = __import__("os").environ.get("SMOKE_MODEL", "")
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from easel.harnesses.base import RunRequest  # noqa: E402
from easel.harnesses.deepseek import DeepSeekAdapter, available  # noqa: E402


async def main() -> None:
    print("available():", available())
    print("launch_command:", DeepSeekAdapter().launch_command())

    events: list[tuple[str, str]] = []
    bound: list[str] = []
    started = time.monotonic()

    def emit(kind: str, text: str) -> None:
        events.append((kind, text))

    async def ask(questions):
        print("ask reached:", json.dumps(questions, ensure_ascii=False)[:500])
        return {"permission": []}

    request = RunRequest("只回复两个字：你好", Path.cwd(),
                         {**__import__("os").environ, "EASEL_AGENT_RUNTIME": "deepseek"},
                         "", MODEL_OVERRIDE, "read-only", 120)
    adapter = DeepSeekAdapter()
    try:
        await adapter.run(request, emit, ask, bound.append)
        print(f"round-trip: {time.monotonic() - started:.1f}s")
        print("bound:", bound)
        print("events:", [(k, t[:40]) for k, t in events][:10])
    except Exception as error:  # noqa: BLE001
        print(f"handshake error ({type(error).__name__}): {error}")
        print("events so far:", [(k, t[:60]) for k, t in events][:10])


if __name__ == "__main__":
    asyncio.run(main())
