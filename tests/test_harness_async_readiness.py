"""Slow native readiness probes must not block chat or bypass activation guards."""
import asyncio
import threading

import pytest
from web import app as web


def test_slow_hermes_readiness_does_not_block_the_event_loop(monkeypatch):
    tick=threading.Event()
    monkeypatch.setattr(web,'_direct_api_enabled',lambda:False)
    monkeypatch.setattr(web,'_harness_settings',lambda:{'runtime':'hermes'})
    monkeypatch.setattr(web,'get_skills',lambda:[])
    monkeypatch.setattr(web,'list_personas',lambda:[])
    def describe(runtime):
        assert tick.wait(1), 'readiness probe blocked the event loop'
        return {'installed':True}
    monkeypatch.setattr(web.harnesses,'describe',describe)
    async def exercise():
        async def advance():
            await asyncio.sleep(.01)
            tick.set()
        results=await asyncio.gather(web.api_status(),advance())
        assert results[0]['gateway'] and results[0]['runtime']=='hermes'
    asyncio.run(exercise())


