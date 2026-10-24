"""Screen-space picking and view policy for the Map Editor transform gizmo."""

from __future__ import annotations

import math
from dataclasses import dataclass


GIZMO_HIT_TOLERANCE_PIXELS = 8.0
GIZMO_CENTER_HIT_RADIUS_PIXELS = 10.0
GIZMO_LINE_HALF_WIDTH_PIXELS = 2.5


@dataclass(frozen=True)
class ProjectedSegment:
    handle_id: str
    start: tuple[float, float]
    end: tuple[float, float]
    depth: float
    priority: int
    angle_start: float | None = None
    angle_end: float | None = None


@dataclass(frozen=True)
class HandleHit:
    handle_id: str
    distance: float
    segment_fraction: float
    segment: ProjectedSegment | None


def visible_gizmo_axes(camera_mode: str, rotation_mode: bool) -> tuple[str, ...]:
    """Return the world axes that have handles in the active viewport/mode."""
    if camera_mode == "free":
        return ("x", "y", "z")
    if rotation_mode:
        return {"top": ("z",), "front": ("y",), "side": ("x",)}.get(
            camera_mode, ()
        )
    return {
        "top": ("x", "y"),
        "front": ("x", "z"),
        "side": ("y", "z"),
    }.get(camera_mode, ())


def clip_segment_to_rect(
    start: tuple[float, float],
    end: tuple[float, float],
    width: float,
    height: float,
) -> tuple[tuple[float, float], tuple[float, float]] | None:
    """Clip a projected line to viewport bounds using Liang-Barsky."""
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    lower, upper = 0.0, 1.0
    for p, q in (
        (-dx, start[0]),
        (dx, width - start[0]),
        (-dy, start[1]),
        (dy, height - start[1]),
    ):
        if abs(p) <= 1e-12:
            if q < 0.0:
                return None
            continue
        ratio = q / p
        if p < 0.0:
            lower = max(lower, ratio)
        else:
            upper = min(upper, ratio)
        if lower > upper:
            return None
    return (
        (start[0] + lower * dx, start[1] + lower * dy),
        (start[0] + upper * dx, start[1] + upper * dy),
    )


def point_segment_distance(
    point: tuple[float, float],
    start: tuple[float, float],
    end: tuple[float, float],
) -> tuple[float, float]:
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    length_squared = dx * dx + dy * dy
    if length_squared <= 1e-12:
        return math.hypot(point[0] - start[0], point[1] - start[1]), 0.0
    fraction = min(
        1.0,
        max(
            0.0,
            ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy)
            / length_squared,
        ),
    )
    closest_x = start[0] + fraction * dx
    closest_y = start[1] + fraction * dy
    return math.hypot(point[0] - closest_x, point[1] - closest_y), fraction


def pick_gizmo_handle(
    point: tuple[float, float],
    segments: tuple[ProjectedSegment, ...],
    center: tuple[float, float] | None = None,
) -> HandleHit | None:
    """Resolve the closest visible handle; explicit tips beat shafts at overlaps."""
    hits: list[tuple[tuple[float, float, float, str], HandleHit]] = []
    for segment in segments:
        distance, fraction = point_segment_distance(
            point, segment.start, segment.end
        )
        if distance > GIZMO_HIT_TOLERANCE_PIXELS + GIZMO_LINE_HALF_WIDTH_PIXELS:
            continue
        hit = HandleHit(segment.handle_id, distance, fraction, segment)
        hits.append((
            (segment.priority, distance, segment.depth, segment.handle_id),
            hit,
        ))
    if center is not None:
        distance = math.hypot(point[0] - center[0], point[1] - center[1])
        if distance <= GIZMO_CENTER_HIT_RADIUS_PIXELS:
            hit = HandleHit("translate:view-plane", distance, 0.0, None)
            hits.append(((1, distance, 0.0, hit.handle_id), hit))
    return min(hits, key=lambda item: item[0])[1] if hits else None


def ray_axis_parameter(
    ray_origin: tuple[float, float, float],
    ray_direction: tuple[float, float, float],
    axis_origin: tuple[float, float, float],
    axis_direction: tuple[float, float, float],
    parallel_tolerance: float = 1e-2,
) -> float | None:
    """Return the closest-axis parameter for a ray, or None when ill-conditioned."""
    w = tuple(ray_origin[index] - axis_origin[index] for index in range(3))
    a = sum(value * value for value in ray_direction)
    b = sum(ray_direction[index] * axis_direction[index] for index in range(3))
    c = sum(value * value for value in axis_direction)
    d = sum(ray_direction[index] * w[index] for index in range(3))
    e = sum(axis_direction[index] * w[index] for index in range(3))
    denominator = a * c - b * b
    if denominator <= parallel_tolerance:
        return None
    return (a * e - b * d) / denominator


def ray_plane_intersection(
    ray_origin: tuple[float, float, float],
    ray_direction: tuple[float, float, float],
    plane_origin: tuple[float, float, float],
    plane_normal: tuple[float, float, float],
    parallel_tolerance: float = 1e-2,
) -> tuple[float, float, float] | None:
    denominator = sum(
        ray_direction[index] * plane_normal[index] for index in range(3)
    )
    if abs(denominator) <= parallel_tolerance:
        return None
    distance = sum(
        (plane_origin[index] - ray_origin[index]) * plane_normal[index]
        for index in range(3)
    ) / denominator
    if distance < 0.0:
        return None
    return tuple(
        ray_origin[index] + ray_direction[index] * distance
        for index in range(3)
    )


def signed_angle_between(
    previous: tuple[float, float, float],
    current: tuple[float, float, float],
    normal: tuple[float, float, float],
) -> float:
    """Signed shortest angle about a unit normal, in radians."""
    cross = (
        previous[1] * current[2] - previous[2] * current[1],
        previous[2] * current[0] - previous[0] * current[2],
        previous[0] * current[1] - previous[1] * current[0],
    )
    sine = sum(cross[index] * normal[index] for index in range(3))
    cosine = sum(previous[index] * current[index] for index in range(3))
    return math.atan2(sine, cosine)
