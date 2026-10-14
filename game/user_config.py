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
    joystick_opacity: float = 1.0
    joystick_visual_scale: float = 1.0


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

    return UserConfig(
        auto_level_enabled=auto_level_enabled,
        auto_level_toggle_key=toggle_key,
        travel_toggle_key=travel_toggle_key,
        emergency_stop_key=emergency_stop_key,
        joystick_opacity=_bounded_number(
            raw.get("joystick_opacity"), defaults.joystick_opacity, 0.0, 1.0
        ),
        joystick_visual_scale=_bounded_number(
            raw.get("joystick_visual_scale"), defaults.joystick_visual_scale, 0.5, 2.0
        ),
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
