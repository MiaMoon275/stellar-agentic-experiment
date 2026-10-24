"""Loading and validation for user-editable presentation and control settings."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class UserConfig:
    auto_level_enabled: bool = True
    auto_level_toggle_key: str = "num_lock"
    travel_toggle_key: str = "t"
    emergency_stop_key: str = "c"
    panel_opacity: float = 0.8
    resolution_width: int = 1280
    resolution_height: int = 800
    window_mode: str = "windowed"
    ui_scale: float = 1.0
    text_scale: float = 1.0
    nebula_enabled: bool = True
    highway_path_lines_enabled: bool = False


def load_user_config(path: Path) -> UserConfig:
    """Load user settings, falling back to defaults for missing or invalid values."""
    defaults = UserConfig()
    try:
        raw: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return defaults
    if not isinstance(raw, dict):
        return defaults

    auto_level_enabled = raw.get("auto_level_enabled", defaults.auto_level_enabled)
    if not isinstance(auto_level_enabled, bool):
        auto_level_enabled = defaults.auto_level_enabled

    toggle_key = raw.get("auto_level_toggle_key", defaults.auto_level_toggle_key)
    if not isinstance(toggle_key, str) or not toggle_key.strip():
        toggle_key = defaults.auto_level_toggle_key
    else:
        toggle_key = toggle_key.strip().lower()

    travel_toggle_key = _normalized_key(
        raw.get("travel_toggle_key"),
        defaults.travel_toggle_key,
    )
    emergency_stop_key = _normalized_key(
        raw.get("emergency_stop_key"),
        defaults.emergency_stop_key,
    )
    nebula_enabled = raw.get("nebula_enabled", defaults.nebula_enabled)
    if not isinstance(nebula_enabled, bool):
        nebula_enabled = defaults.nebula_enabled
    highway_path_lines_enabled = raw.get(
        "highway_path_lines_enabled", defaults.highway_path_lines_enabled
    )
    if not isinstance(highway_path_lines_enabled, bool):
        highway_path_lines_enabled = defaults.highway_path_lines_enabled

    return UserConfig(
        auto_level_enabled=auto_level_enabled,
        auto_level_toggle_key=toggle_key,
        travel_toggle_key=travel_toggle_key,
        emergency_stop_key=emergency_stop_key,
        panel_opacity=_bounded_number(
            raw.get("panel_opacity"), defaults.panel_opacity, 0.0, 1.0
        ),
        resolution_width=_bounded_integer(
            raw.get("resolution_width"), defaults.resolution_width, 640, 7680
        ),
        resolution_height=_bounded_integer(
            raw.get("resolution_height"), defaults.resolution_height, 360, 4320
        ),
        window_mode=_window_mode(raw.get("window_mode"), defaults.window_mode),
        ui_scale=_bounded_number(raw.get("ui_scale"), defaults.ui_scale, 0.5, 2.0),
        text_scale=_bounded_number(raw.get("text_scale"), defaults.text_scale, 0.5, 2.0),
        nebula_enabled=nebula_enabled,
        highway_path_lines_enabled=highway_path_lines_enabled,
    )


def _normalized_key(value: Any, default: str) -> str:
    if not isinstance(value, str) or not value.strip():
        return default
    return value.strip().lower()


def _bounded_number(value: Any, default: float, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    try:
        number = float(value)
    except OverflowError:
        return default
    if not math.isfinite(number):
        return default
    return min(max(number, minimum), maximum)


def _bounded_integer(value: Any, default: int, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return min(max(value, minimum), maximum)


def _window_mode(value: Any, default: str) -> str:
    if not isinstance(value, str):
        return default
    mode = value.strip().lower()
    return mode if mode in {"fullscreen", "windowed", "borderless"} else default
