"""Local paths and configuration."""

from __future__ import annotations

import os
from pathlib import Path

from platformdirs import user_data_path


def data_dir() -> Path:
    """Return the private, per-user data directory for pairing state."""
    override = os.environ.get("TV_UTILS_DATA_DIR")
    path = Path(override).expanduser() if override else user_data_path("tv_utils", ensure_exists=False)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def key_store_path() -> Path:
    """Return the sqlite key store used by bscpylgtv."""
    return data_dir() / "pairing.sqlite"

