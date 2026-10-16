"""Throttle-target response for continuous engine visual effects."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class EngineEffectOutput:
    intensity: float
    throttle_fraction: float


def engine_effect_output(
    visual: Mapping[str, Any],
    target_throttle_percent: float,
) -> EngineEffectOutput:
    """Interpolate exhaust output from the commanded throttle, not ship velocity."""
    throttle_fraction = max(0.0, min(1.0, target_throttle_percent / 100.0))
    return EngineEffectOutput(
        intensity=(
            float(visual["idle_intensity"])
            + (float(visual["maximum_intensity"]) - float(visual["idle_intensity"]))
            * throttle_fraction
        ),
        throttle_fraction=throttle_fraction,
    )


def engine_plume_mesh(
    width: float,
    length: float,
    shape: str = "plume",
    radial_segments: int = 16,
    longitudinal_segments: int = 8,
) -> tuple[tuple[tuple[float, float, float], ...], tuple[tuple[int, int, int], ...]]:
    """Build a tapered 3D exhaust shell pointing along local negative Y."""
    if width <= 0.0 or length <= 0.0 or radial_segments < 3 or longitudinal_segments < 2:
        raise ValueError("Plume dimensions and mesh segment counts must be positive")
    if shape not in {"plume", "orb"}:
        raise ValueError(f"Unsupported engine plume shape: {shape!r}")
    vertices: list[tuple[float, float, float]] = []
    triangles: list[tuple[int, int, int]] = []
    for length_index in range(longitudinal_segments + 1):
        fraction = length_index / longitudinal_segments
        if shape == "orb":
            profile = max(0.05, math.sqrt(max(0.0, 1.0 - (2.0 * fraction - 1.0) ** 2)))
        else:
            profile = (0.14 + 0.86 * math.sin(math.pi * fraction) ** 0.65) * (1.0 - 0.5 * fraction)
        radius = width * 0.5 * profile
        for radial_index in range(radial_segments):
            angle = 2.0 * math.pi * radial_index / radial_segments
            vertices.append((
                radius * math.cos(angle),
                -length * fraction,
                radius * math.sin(angle),
            ))

    for length_index in range(longitudinal_segments):
        for radial_index in range(radial_segments):
            next_radial = (radial_index + 1) % radial_segments
            near = length_index * radial_segments + radial_index
            near_next = length_index * radial_segments + next_radial
            far = (length_index + 1) * radial_segments + radial_index
            far_next = (length_index + 1) * radial_segments + next_radial
            triangles.extend(((near, far, near_next), (near_next, far, far_next)))

    return tuple(vertices), tuple(triangles)
