"""Loading and validation for startup video settings."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class VideoConfig:
    vsync: bool = False


def load_video_config(path: Path) -> VideoConfig:
    """Load video settings, falling back to defaults for missing or invalid data."""
    defaults = VideoConfig()
    try:
        raw: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return defaults
    if not isinstance(raw, dict):
        return defaults

    vsync = raw.get("vsync", defaults.vsync)
    if not isinstance(vsync, bool):
        vsync = defaults.vsync
    return VideoConfig(vsync=vsync)
