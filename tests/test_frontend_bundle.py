"""Deployment guard: the prebuilt React bundle ships with the branch.

Deployments that only pull the branch (no Node build step) must still serve
the real Web UI. Without web/frontend/dist the backend silently falls back to
the obsolete web/static/index.html page: broken relative image paths and
missing pages (dashboard / accounts / ...).
"""
import asyncio
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "web" / "frontend" / "dist"
LEGACY = ROOT / "web" / "static" / "index.html"


def test_prebuilt_bundle_ships_with_branch():
    index = DIST / "index.html"
    assert index.is_file(), "web/frontend/dist/index.html 必须随分支提交"
    html = index.read_text(encoding="utf-8")
    refs = re.findall(r'(?:src|href)="\./(assets/[^"]+)"', html)
    assert refs, "dist/index.html 未引用打包后的 assets"
    for relative in refs:
        assert (DIST / relative).is_file(), f"缺少打包资源: {relative}"


def test_legacy_fallback_images_resolve_under_static_prefix():
    html = LEGACY.read_text(encoding="utf-8")
    assert '="easel-icon-transparent.png"' not in html
    assert './static/easel-icon-transparent.png' in html


def test_startup_warns_when_bundle_missing(monkeypatch, tmp_path, capsys):
    import web.app as web

    monkeypatch.setattr(web, "REACT_DIR", tmp_path)

    async def run():
        async with web._lifespan(web.app):
            pass

    asyncio.run(run())
    assert "前端未构建" in capsys.readouterr().err
