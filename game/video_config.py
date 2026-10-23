"""Loading and validation for startup video settings."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class VideoConfig:
    vsync: bool = False
    field_visibility_distance: float = 5000.0
    field_lod_enabled: bool = True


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
    visibility_distance = raw.get(
        "field_visibility_distance", defaults.field_visibility_distance
    )
    if (
        isinstance(visibility_distance, bool)
        or not isinstance(visibility_distance, (int, float))
        or not 250.0 <= visibility_distance <= 100_000.0
    ):
        visibility_distance = defaults.field_visibility_distance
    lod_enabled = raw.get("field_lod_enabled", defaults.field_lod_enabled)
    if not isinstance(lod_enabled, bool):
        lod_enabled = defaults.field_lod_enabled
    return VideoConfig(
        vsync=vsync,
        field_visibility_distance=float(visibility_distance),
        field_lod_enabled=lod_enabled,
    )
