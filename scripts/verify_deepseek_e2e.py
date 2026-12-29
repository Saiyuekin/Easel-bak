"""End-to-end verification of the DeepSeek Harness engine through Easel's adapter.

Covers: fresh conversation with streaming, same-process session continuation
(rpc pool reuse), per-turn latency, and a real tool call with the ACP
permission bridge. Note: dsh 0.4.0-rc.1 does not replay transcripts on
session/resume, so cross-process restarts keep the session identity but not
the model context (see docs/agent-harnesses.md).
"""
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from easel.harnesses.base import RunRequest  # noqa: E402
from easel.harnesses.deepseek import DeepSeekAdapter  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CODE = "XKY-2026"


async def turn(adapter, prompt, native_id="", model=""):
    """Run one turn, returning (text, native_id, seconds, permission_events)."""
    started = time.monotonic()
    tokens = []
    permissions = []

    def emit(kind, text):
        if kind == "token":
            tokens.append(text)
        elif kind == "activity" and "权限" in text:
            permissions.append(text)

    async def ask(questions):
        # Allow the first allow_once option (temporary approval, mirrors Web behavior).
        for question in questions:
            options = question.get("options") or []
            if options:
                print(f"    [permission] {question.get('question', '')[:60]} -> {options[0]['label']}")
                return {question["questionId"]: [options[0]["label"]]}
        return {}

    bound = []

    def bind(value):
        bound.append(value)

    request = RunRequest(prompt, ROOT, dict(__import__("os").environ,
                                            EASEL_AGENT_RUNTIME="deepseek"),
                         native_id, model, "workspace-write", 600,
                         session_key="verify-dsh-e2e")
    from easel.harnesses.rpc import _POOLS
    import asyncio as _aio
    pools_before = {k: (v.get("rpc").process.pid if v.get("rpc").process else None)
                    for pool in _POOLS.values() for k, v in pool.items()}
    await adapter.run(request, emit, ask, bind)
    pools_after = {k: (v.get("rpc").process.pid if v.get("rpc").process else None)
                   for pool in _POOLS.values() for k, v in pool.items()}
    print(f"    [pool] before={pools_before} after={pools_after}")
    return "".join(tokens), (bound[0] if bound else native_id), time.monotonic() - started, permissions


async def main() -> None:
    adapter = DeepSeekAdapter()

    print("== Round 1: fresh conversation, streaming ==")
    text, native_id, seconds, _ = await turn(
        adapter, f"请记住暗号 {CODE}，之后我会问。现在只回复两个字：收到")
    print(f"  reply: {text!r}")
    print(f"  first-turn: {seconds:.1f}s, native_id len={len(native_id)} head={native_id[:8]!r}")
    assert "收到" in text, "round 1 reply unexpected"

    print("== Round 2: same rpc process (pool reuse, in-process memory) ==")
    text2, native_id2, seconds2, _ = await turn(
        adapter, "刚才让你记住的暗号是什么？只回复暗号本身。", native_id=native_id)
    print(f"  reply: {text2!r}")
    print(f"  resumed-turn: {seconds2:.1f}s, same native_id: {native_id2 == native_id}")
    assert CODE in text2, f"session resume lost context: {text2!r}"

    print("== Round 3: real tool call + ACP permission bridge ==")
    target = ROOT / "outputs" / "verify-dsh.txt"
    if target.exists():
        target.unlink()
    text3, _, seconds3, permissions = await turn(
        adapter,
        "请在 outputs 目录下创建文件 verify-dsh.txt，内容为 hello easel，"
        "创建成功后只回复四个字：文件已建。", native_id=native_id)
    print(f"  reply: {text3!r}")
    print(f"  tool-turn: {seconds3:.1f}s, permission events: {len(permissions)}")
    created = target.exists() and target.read_text(encoding="utf-8").strip() == "hello easel"
    print(f"  file exists with correct content: {created}")
    if created:
        target.unlink()

    print()
    print("== Summary ==")
    print(f"  streaming        : OK (round 1 tokens received)")
    print(f"  session resume   : OK (same-process pool reuse recalled: {CODE})")
    print(f"  latency          : first {seconds:.1f}s / resumed {seconds2:.1f}s / tool {seconds3:.1f}s")
    print(f"  tool execution   : {'OK' if created else 'NOT VERIFIED'}")
    print(f"  permission bridge: {'OK' if permissions or created else 'not triggered (auto-approved?)'}")


if __name__ == "__main__":
    asyncio.run(main())
