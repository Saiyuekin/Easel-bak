"""Configurable runtime outputs directory (EASEL_OUTPUTS_DIR / EASEL_DATA_DIR)."""
from __future__ import annotations

from datetime import datetime
import importlib.util
from pathlib import Path

from easel.paths import outputs_dir

ROOT = Path(__file__).resolve().parents[1]


def test_outputs_dir_default(tmp_path):
    assert outputs_dir(tmp_path) == (tmp_path / "outputs").resolve()


def test_outputs_dir_env_override(tmp_path, monkeypatch):
    root = tmp_path / "easel"
    root.mkdir()
    target = tmp_path / "easel-data" / "outputs"
    monkeypatch.setenv("EASEL_OUTPUTS_DIR", str(target))
    assert outputs_dir(root) == target.resolve()
    monkeypatch.setenv("EASEL_OUTPUTS_DIR", "shared-outputs")
    assert outputs_dir(root) == (root / "shared-outputs").resolve()


def test_outputs_dir_data_dir_override(tmp_path, monkeypatch):
    root = tmp_path / "easel"
    root.mkdir()
    data = tmp_path / "easel-data"
    monkeypatch.delenv("EASEL_OUTPUTS_DIR", raising=False)
    monkeypatch.setenv("EASEL_DATA_DIR", str(data))
    assert outputs_dir(root) == (data / "outputs").resolve()


def test_outputs_dir_dotenv_fallback(tmp_path, monkeypatch):
    root = tmp_path / "easel"
    root.mkdir()
    target = tmp_path / "elsewhere" / "outputs"
    (root / ".env").write_text(f"EASEL_OUTPUTS_DIR={target}\n", encoding="utf-8")
    monkeypatch.delenv("EASEL_OUTPUTS_DIR", raising=False)
    monkeypatch.delenv("EASEL_DATA_DIR", raising=False)
    assert outputs_dir(root) == target.resolve()


def test_skill_output_paths_honor_override(tmp_path, monkeypatch):
    module_path = ROOT / "skills" / "shared" / "scripts" / "output_paths.py"
    target = tmp_path / "easel-data" / "outputs"
    monkeypatch.setenv("EASEL_OUTPUTS_DIR", str(target))
    monkeypatch.setenv("EASEL_ROOT", str(ROOT))
    spec = importlib.util.spec_from_file_location("output_paths_custom_test", module_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    assert module.OUTPUTS_DIR == target.resolve()
    created = module.validate_output_path("outputs/demo-topic/brief.md", create_parent=True)
    assert created == (target / "demo-topic" / "brief.md").resolve()
    assert created.parent.is_dir()
    system_file = module.validate_output_path("outputs/_schedule.json", allow_system=True)
    assert system_file == (target / "_schedule.json").resolve()
    try:
        module.validate_output_path(tmp_path / "elsewhere" / "x.md")
        raise AssertionError("path outside outputs should be rejected")
    except module.OutputPathError:
        pass


def test_automation_prompt_uses_custom_outputs_dir(tmp_path, monkeypatch):
    from easel.automation import prompts

    target = tmp_path / "easel-data" / "outputs"
    monkeypatch.setenv("EASEL_OUTPUTS_DIR", str(target))
    prompt = prompts.build_prompt(
        {"kind": "progress-check", "name": "巡检", "config": {}},
        tmp_path, tmp_path / "run", datetime(2026, 12, 30, 8, 0))
    assert str(target) in prompt
    assert f"{tmp_path}/outputs" not in prompt


def test_deploy_ops_state_dir_honors_override(tmp_path, monkeypatch):
    from easel import deploy_ops

    target = tmp_path / "easel-data" / "outputs"
    monkeypatch.setenv("EASEL_OUTPUTS_DIR", str(target))
    assert deploy_ops._ops_dir(tmp_path) == (target / "_deploy" / "ops").resolve()


def test_skill_output_paths_reads_dotenv_without_env_var(tmp_path, monkeypatch):
    """配置写在项目 .env（不放进程环境变量）时技能脚本也能解析到自定义 outputs 目录。"""
    import importlib.util

    project = tmp_path / "Easel"
    (project / "easel").mkdir(parents=True)
    (project / "setup.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    target = tmp_path / "easel-data" / "outputs"
    (project / ".env").write_text("EASEL_OUTPUTS_DIR=../easel-data/outputs\n", encoding="utf-8")
    monkeypatch.setenv("EASEL_ROOT", str(project))
    monkeypatch.delenv("EASEL_OUTPUTS_DIR", raising=False)
    monkeypatch.delenv("EASEL_DATA_DIR", raising=False)

    module_path = ROOT / "skills" / "shared" / "scripts" / "output_paths.py"
    spec = importlib.util.spec_from_file_location("output_paths_dotenv_test", module_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    assert module.OUTPUTS_DIR == target.resolve()
