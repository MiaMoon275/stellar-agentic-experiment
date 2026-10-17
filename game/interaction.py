"""Camera-ray interaction that updates target selection only on explicit clicks."""

from __future__ import annotations

import math

from panda3d.core import Lens, NodePath, Point2, Point3, Vec3

from game.geometry import ray_sphere_distance
from game.target_system import TargetManager


def viewport_screen_point(
    pointer_x: float,
    pointer_y: float,
    viewport_width: int,
    viewport_height: int,
) -> Point2 | None:
    """Map viewport pixels to Panda lens coordinates, including its edges."""
    if viewport_width <= 0 or viewport_height <= 0:
        return None
    return Point2(
        2.0 * pointer_x / viewport_width - 1.0,
        1.0 - 2.0 * pointer_y / viewport_height,
    )


def mouse_moved_beyond_click_threshold(
    start: tuple[float, float],
    end: tuple[float, float],
    threshold_pixels: float = 4.0,
) -> bool:
    """Return whether pointer movement is a drag rather than a click."""
    return math.hypot(end[0] - start[0], end[1] - start[1]) > threshold_pixels


def camera_world_ray(
    camera: NodePath,
    lens: Lens,
    screen_point: Point2,
    reference: NodePath,
) -> tuple[Vec3, Vec3] | None:
    """Project a mouse point through the active Panda lens into world coordinates."""
    near_point = Point3()
    far_point = Point3()
    if not lens.extrude(screen_point, near_point, far_point):
        return None
    camera_to_world = camera.getMat(reference)
    world_near = camera_to_world.xformPoint(near_point)
    world_far = camera_to_world.xformPoint(far_point)
    direction = world_far - world_near
    if direction.lengthSquared() < 1e-12:
        return None
    direction.normalize()
    return Vec3(camera.getPos(reference)), direction


def select_from_ray(
    registry: TargetManager,
    origin: Vec3,
    direction: Vec3,
    maximum_distance: float,
) -> str | None:
    """Select the nearest interactive sphere hit, or clear selection on empty space."""
    nearest_id: str | None = None
    nearest_distance = maximum_distance
    for target in registry.objects():
        if not target.interactive or not target.targetable or not target.active or target.destroyed:
            continue
        hit_distance = ray_sphere_distance(
            origin,
            direction,
            Vec3(*target.position),
            target.collision_radius,
            nearest_distance,
        )
        if hit_distance is not None:
            nearest_id = target.id
            nearest_distance = hit_distance
    registry.select_target(nearest_id)
    return nearest_id
