"""Resolve the runtime outputs directory (default: ``<project>/outputs``).

Override with ``EASEL_OUTPUTS_DIR`` (absolute, or relative to the project root)
or ``EASEL_DATA_DIR`` (its ``outputs/`` sub-directory is used). Values may come
from the process environment or the project's ``.env`` file, so Web, CLI,
automation and skill scripts all resolve to the same place.
"""
from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _dotenv_value(name: str, root: Path) -> str:
    try:
        for line in (root / ".env").read_text(encoding="utf-8-sig").splitlines():
            key, separator, raw = line.strip().partition("=")
            if separator and key.strip() == name:
                return raw.strip().strip("\"'")
    except OSError:
        pass
    return ""


def _lookup(name: str, root: Path, env: Mapping[str, str]) -> str:
    value = str(env.get(name, "") or "").strip()
    return value or _dotenv_value(name, root)


def _absolute(value: str, root: Path) -> Path:
    candidate = Path(value).expanduser()
    return (candidate if candidate.is_absolute() else root / candidate).resolve()


def outputs_dir(root: Path | str | None = None, env: Mapping[str, str] | None = None) -> Path:
    """Return the outputs directory for ``root`` honoring env/.env overrides."""
    root_path = Path(root).resolve() if root is not None else PROJECT_ROOT
    environment = os.environ if env is None else env
    configured = _lookup("EASEL_OUTPUTS_DIR", root_path, environment)
    if configured:
        return _absolute(configured, root_path)
    data = _lookup("EASEL_DATA_DIR", root_path, environment)
    if data:
        return _absolute(data, root_path) / "outputs"
    return root_path / "outputs"
