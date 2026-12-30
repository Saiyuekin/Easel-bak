"""Deployment script sanity: syntax, help, and required one-click/update wiring."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "deploy.sh"
BASH = shutil.which("bash")


def test_deploy_script_exists_and_is_executable_marker():
    text = SCRIPT.read_text(encoding="utf-8")
    assert text.startswith("#!/usr/bin/env bash")
    assert "set -euo pipefail" in text


@pytest.mark.skipif(not BASH, reason="bash not available")
def test_deploy_script_has_valid_bash_syntax_and_help():
    subprocess.run([BASH, "-n", str(SCRIPT)], check=True, timeout=15)
    result = subprocess.run([BASH, str(SCRIPT), "--help"], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0
    for token in ("install", "update", "install-service", "rollback", "status", "logs"):
        assert token in result.stdout


def test_deploy_script_wires_update_restart_and_systemd():
    text = SCRIPT.read_text(encoding="utf-8")
    for token in (
        "git fetch origin", "git merge --ff-only",
        "pip install -q --prefer-binary -e .",
        "--scheduler off", "ExecStart=${easel_bin} scheduler",
        "systemctl restart", "systemctl enable", "systemctl daemon-reload",
        "/api/status", "/api/automation/status",
        "previous_commit", "Restart=always", "KillMode=process",
    ):
        assert token in text, f"missing deploy.sh token: {token}"


def test_deployment_doc_covers_one_click_update_and_restart():
    doc = (ROOT / "docs" / "deployment.md").read_text(encoding="utf-8")
    for token in ("deploy.sh install", "deploy.sh update", "deploy.sh rollback",
                  "easel-web.service", "easel-scheduler.service", "/api/status"):
        assert token in doc
