import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from easel.harnesses import describe, ADAPTERS, store  # noqa: E402

print("IDS:", store.IDS)
print("adapters:", sorted(ADAPTERS))
print("describe(api):", describe("api")["id"])
print("describe(deepseek):", describe("deepseek")["id"])
try:
    store.settings(Path("outputs"), {"EASEL_AGENT_RUNTIME": "openclaw"})
except store.HarnessError as error:
    print("openclaw ->", str(error)[:60])
try:
    store.binding(Path("outputs/_sessions"), "legacy-key")
except store.HarnessError as error:
    print("binding legacy ->", str(error)[:60])
