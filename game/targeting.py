"""Renderer-independent intercept calculations for weapon lead points."""

from __future__ import annotations

import math
from dataclasses import dataclass
from collections.abc import Iterable


Vector3 = tuple[float, float, float]


@dataclass(frozen=True)
class TargetMotionSnapshot:
    """Immutable world-space target position and velocity supplied by game state."""

    target_id: str
    position: Vector3
    velocity: Vector3


@dataclass(frozen=True)
class ShooterLaunchState:
    """Shooter world velocity inherited by a projectile at launch."""

    world_velocity: Vector3


@dataclass(frozen=True)
class MountInterceptInput:
    """Mount snapshot and authoritative eligibility facts for one calculation."""

    mount_id: str
    muzzle_position: Vector3
    forward: Vector3
    projectile_speed: float
    maximum_range: float
    projectile_lifetime: float
    firing_cone_angle: float
    active: bool = True
    enabled: bool = True
    ready: bool = True
    blocked: bool = False


@dataclass(frozen=True)
class InterceptSolution:
    """World-space intercept point and time for one mount."""

    position: Vector3
    flight_time: float


@dataclass(frozen=True)
class SharedLead:
    """Arithmetic mean of valid world-space mount intercepts."""

    position: Vector3
    candidate_count: int


def calculate_mount_intercept(
    target: TargetMotionSnapshot,
    mount: MountInterceptInput,
    launch: ShooterLaunchState,
) -> InterceptSolution | None:
    """Return a valid intercept, or ``None`` when this mount cannot contribute.

    ``projectile_speed`` is the muzzle-relative launch speed. World projectile
    velocity is shooter velocity plus that speed along the aim direction.
    Range limits the resulting world-space projectile travel distance.
    """
    if not (mount.active is True and mount.enabled is True and mount.ready is True):
        return None
    if mount.blocked is not False:
        return None

    target_position = _vector(target.position)
    target_velocity = _vector(target.velocity)
    muzzle_position = _vector(mount.muzzle_position)
    mount_forward = _unit(_vector(mount.forward))
    shooter_velocity = _vector(launch.world_velocity)
    speed = _finite_number(mount.projectile_speed)
    maximum_range = _finite_number(mount.maximum_range)
    lifetime = _finite_number(mount.projectile_lifetime)
    cone_angle = _finite_number(mount.firing_cone_angle)
    if (
        target_position is None
        or target_velocity is None
        or muzzle_position is None
        or mount_forward is None
        or shooter_velocity is None
        or speed is None
        or maximum_range is None
        or lifetime is None
        or cone_angle is None
        or speed <= 0.0
        or maximum_range <= 0.0
        or lifetime <= 0.0
        or not 0.0 <= cone_angle <= 180.0
    ):
        return None

    relative_position = _subtract(target_position, muzzle_position)
    relative_velocity = _subtract(target_velocity, shooter_velocity)
    if _dot(relative_position, relative_position) <= 1e-18:
        return None

    time = _earliest_positive_intercept_time(relative_position, relative_velocity, speed)
    if time is None or time > lifetime + 1e-12:
        return None

    aim_displacement = _add(relative_position, _scale(relative_velocity, time))
    aim_direction = _unit(aim_displacement)
    if aim_direction is None:
        return None
    minimum_dot = math.cos(math.radians(cone_angle))
    if _dot(mount_forward, aim_direction) < minimum_dot - 1e-12:
        return None

    world_projectile_velocity = _add(shooter_velocity, _scale(aim_direction, speed))
    travel_distance = _length(world_projectile_velocity) * time
    if not math.isfinite(travel_distance) or travel_distance > maximum_range + 1e-9:
        return None

    intercept_position = _add(target_position, _scale(target_velocity, time))
    if not all(math.isfinite(component) for component in intercept_position):
        return None
    return InterceptSolution(intercept_position, time)


def calculate_shared_lead(
    target: TargetMotionSnapshot,
    mounts: Iterable[MountInterceptInput],
    launch: ShooterLaunchState,
) -> SharedLead | None:
    """Average valid mount intercept positions; never average weapon speeds."""
    solutions = tuple(
        solution
        for mount in mounts
        if (solution := calculate_mount_intercept(target, mount, launch)) is not None
    )
    if not solutions:
        return None
    count = len(solutions)
    position = tuple(
        math.fsum(solution.position[axis] for solution in solutions) / count
        for axis in range(3)
    )
    return SharedLead(position, count)  # type: ignore[arg-type]


def _earliest_positive_intercept_time(
    relative_position: Vector3,
    relative_velocity: Vector3,
    projectile_speed: float,
) -> float | None:
    """Solve |r + vt| = speed*t and select the earliest positive real root."""
    a = _dot(relative_velocity, relative_velocity) - projectile_speed * projectile_speed
    b = 2.0 * _dot(relative_position, relative_velocity)
    c = _dot(relative_position, relative_position)
    coefficient_scale = max(
        1.0,
        _dot(relative_velocity, relative_velocity),
        projectile_speed * projectile_speed,
    )
    if abs(a) <= 1e-12 * coefficient_scale:
        if abs(b) <= 1e-12 * max(1.0, c):
            return None
        time = -c / b
        return time if math.isfinite(time) and time > 1e-12 else None

    discriminant = b * b - 4.0 * a * c
    discriminant_tolerance = 1e-12 * max(b * b, abs(4.0 * a * c))
    if discriminant < -discriminant_tolerance:
        return None
    root_discriminant = math.sqrt(max(0.0, discriminant))
    q = -0.5 * (b + math.copysign(root_discriminant, b))
    if abs(q) <= 1e-18:
        roots = (-b / (2.0 * a),)
    else:
        roots = (q / a, c / q)
    positive_roots = tuple(root for root in roots if math.isfinite(root) and root > 1e-12)
    return min(positive_roots) if positive_roots else None


def _vector(value: object) -> Vector3 | None:
    if not isinstance(value, (tuple, list)) or len(value) != 3:
        return None
    components = tuple(_finite_number(component) for component in value)
    if any(component is None for component in components):
        return None
    return components  # type: ignore[return-value]


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _unit(vector: Vector3 | None) -> Vector3 | None:
    if vector is None:
        return None
    length = _length(vector)
    if not math.isfinite(length) or length <= 1e-12:
        return None
    return _scale(vector, 1.0 / length)


def _length(vector: Vector3) -> float:
    return math.sqrt(_dot(vector, vector))


def _dot(left: Vector3, right: Vector3) -> float:
    return math.fsum(a * b for a, b in zip(left, right))


def _add(left: Vector3, right: Vector3) -> Vector3:
    return tuple(a + b for a, b in zip(left, right))  # type: ignore[return-value]


def _subtract(left: Vector3, right: Vector3) -> Vector3:
    return tuple(a - b for a, b in zip(left, right))  # type: ignore[return-value]


def _scale(vector: Vector3, factor: float) -> Vector3:
    return tuple(component * factor for component in vector)  # type: ignore[return-value]
