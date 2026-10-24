"""Thruster adaptation for shared emitter effects."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any


MINIMUM_FORCE_SCALE = 0.001


@dataclass(frozen=True)
class EngineEffectOutput:
    throttle_fraction: float
    force_multiplier: float


def engine_effect_output(
    config: Mapping[str, Any],
    target_throttle_percent: float,
    travel_blend: float = 0.0,
) -> EngineEffectOutput:
    """Select the size/lifetime multiplier from commanded thrust and travel state."""
    throttle = _clamp_fraction(target_throttle_percent, "target_throttle_percent")
    travel = _clamp_fraction(travel_blend, "travel_blend")
    force_min = _nonnegative(config["force_min"], "force_min")
    force_max = _nonnegative(config["force_max"], "force_max")
    force_travel = _nonnegative(config["force_travel"], "force_travel")
    if force_max < force_min:
        raise ValueError("force_max must be at least force_min")

    normal_force = force_min + (force_max - force_min) * throttle
    selected_force = normal_force + (force_travel - normal_force) * travel
    return EngineEffectOutput(
        throttle_fraction=throttle,
        force_multiplier=max(selected_force, MINIMUM_FORCE_SCALE),
    )


def engine_emitter_definition(
    visual: Mapping[str, Any],
    emission_rate: float,
) -> dict[str, Any]:
    """Adapt shared per-shot emitters to the module's continuous exhaust rate."""
    rate = _positive(emission_rate, "emission_rate")
    emitters: list[dict[str, Any]] = []
    for source in visual["emitters"]:
        emitter = dict(source)
        source_emission = source["emission"]
        emitter["emission"] = {
            "mode": "rate",
            "count": source_emission["count"],
            "rate": rate,
            "immediate": True,
        }
        emitter["binding"] = "free"
        emitter.setdefault("speed_factor", 1.0)
        emitters.append(emitter)
    return {"header": {}, "emitters": emitters}


def scale_engine_emitters(
    definition: dict[str, Any],
    base_emitters: Sequence[Mapping[str, Any]],
    force_multiplier: float,
) -> None:
    """Set birth size and lifetime without changing already spawned elements."""
    multiplier = _nonnegative(force_multiplier, "force_multiplier")
    multiplier = max(multiplier, MINIMUM_FORCE_SCALE)
    emitters = definition["emitters"]
    if len(emitters) != len(base_emitters):
        raise ValueError("Engine emitter definitions no longer match their baselines")
    for emitter, baseline in zip(emitters, base_emitters):
        emitter["size"] = _scale_value(baseline["size"], multiplier)
        emitter["lifetime"] = _scale_value(baseline["lifetime"], multiplier)


def _scale_value(value: Any, multiplier: float) -> float | list[float]:
    if isinstance(value, (list, tuple)):
        return [float(item) * multiplier for item in value]
    return float(value) * multiplier


def _clamp_fraction(value: float, name: str) -> float:
    number = _finite_number(value, name)
    return max(0.0, min(1.0, number / 100.0 if name == "target_throttle_percent" else number))


def _positive(value: float, name: str) -> float:
    number = _finite_number(value, name)
    if number <= 0.0:
        raise ValueError(f"{name} must be positive")
    return number


def _nonnegative(value: float, name: str) -> float:
    number = _finite_number(value, name)
    if number < 0.0:
        raise ValueError(f"{name} must be nonnegative")
    return number


def _finite_number(value: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be finite")
    return float(value)
