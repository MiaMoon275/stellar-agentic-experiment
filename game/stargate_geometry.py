"""Renderer-independent geometry for stargate placement and alignment."""

from __future__ import annotations

import math


Vector3 = tuple[float, float, float]


def rotation_toward(origin: Vector3, target: Vector3) -> tuple[float, float, float]:
    """Return heading, pitch and roll aligning local +Y toward a 3D target."""
    direction = tuple(target[index] - origin[index] for index in range(3))
    distance = math.sqrt(sum(component * component for component in direction))
    if not math.isfinite(distance) or distance <= 1e-12:
        raise ValueError("Stargate origin and target positions must differ finitely")
    forward = tuple(component / distance for component in direction)
    heading = math.atan2(-forward[0], forward[1])
    pitch = math.atan2(forward[2], math.hypot(forward[0], forward[1]))

    reference_up = (0.0, 0.0, 1.0)
    if abs(_dot(reference_up, forward)) > 0.95:
        reference_up = (1.0, 0.0, 0.0)
    up = _normalize(_subtract(reference_up, _scale(forward, _dot(reference_up, forward))))
    base_up = _rotate_local_up(heading, pitch)
    roll = math.atan2(_dot(forward, _cross(base_up, up)), _dot(base_up, up))
    return tuple(math.degrees(value) for value in (heading, pitch, roll))


def gate_forward(rotation_degrees: tuple[float, float, float]) -> Vector3:
    """Return map-space local +Y for heading, pitch and roll in degrees."""
    heading, pitch, _roll = map(math.radians, rotation_degrees)
    return (
        -math.sin(heading) * math.cos(pitch),
        math.cos(heading) * math.cos(pitch),
        math.sin(pitch),
    )


def gate_up(rotation_degrees: tuple[float, float, float]) -> Vector3:
    """Return map-space local +Z for heading, pitch and roll in degrees."""
    heading, pitch, roll = map(math.radians, rotation_degrees)
    base_up = _rotate_local_up(heading, pitch)
    base_right = (math.cos(heading), math.sin(heading), 0.0)
    return _normalize(tuple(
        base_up[index] * math.cos(roll) - base_right[index] * math.sin(roll)
        for index in range(3)
    ))


def _rotate_local_up(heading: float, pitch: float) -> Vector3:
    return (
        math.sin(heading) * math.sin(pitch),
        -math.cos(heading) * math.sin(pitch),
        math.cos(pitch),
    )


def _dot(left: Vector3, right: Vector3) -> float:
    return sum(a * b for a, b in zip(left, right))


def _cross(left: Vector3, right: Vector3) -> Vector3:
    return (
        left[1] * right[2] - left[2] * right[1],
        left[2] * right[0] - left[0] * right[2],
        left[0] * right[1] - left[1] * right[0],
    )


def _subtract(left: Vector3, right: Vector3) -> Vector3:
    return tuple(left[index] - right[index] for index in range(3))


def _scale(vector: Vector3, scalar: float) -> Vector3:
    return tuple(component * scalar for component in vector)


def _normalize(vector: Vector3) -> Vector3:
    length = math.sqrt(_dot(vector, vector))
    if length <= 1e-12:
        raise ValueError("Stargate orientation reference is degenerate")
    return tuple(component / length for component in vector)
