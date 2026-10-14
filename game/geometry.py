"""Small deterministic ray intersection helpers shared by combat and interaction."""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

from panda3d.core import Vec3


Triangle = tuple[Vec3, Vec3, Vec3]


@dataclass(frozen=True, slots=True)
class _TriangleBvhNode:
    minimum: Vec3
    maximum: Vec3
    left: _TriangleBvhNode | None = None
    right: _TriangleBvhNode | None = None
    triangles: tuple[Triangle, ...] = ()


class TriangleMesh:
    """Static triangle mesh with a BVH for repeated exact ray queries."""

    _LEAF_SIZE = 8

    def __init__(self, triangles: Iterable[Triangle]) -> None:
        records = []
        for triangle in triangles:
            vertices = tuple(Vec3(vertex) for vertex in triangle)
            minimum = Vec3(
                min(vertex.x for vertex in vertices),
                min(vertex.y for vertex in vertices),
                min(vertex.z for vertex in vertices),
            )
            maximum = Vec3(
                max(vertex.x for vertex in vertices),
                max(vertex.y for vertex in vertices),
                max(vertex.z for vertex in vertices),
            )
            centroid = (vertices[0] + vertices[1] + vertices[2]) / 3.0
            records.append((vertices, minimum, maximum, centroid))
        self.triangle_count = len(records)
        self._root = self._build(records)

    @classmethod
    def _build(cls, records) -> _TriangleBvhNode | None:
        if not records:
            return None
        minimum = Vec3(
            min(record[1].x for record in records),
            min(record[1].y for record in records),
            min(record[1].z for record in records),
        )
        maximum = Vec3(
            max(record[2].x for record in records),
            max(record[2].y for record in records),
            max(record[2].z for record in records),
        )
        if len(records) <= cls._LEAF_SIZE:
            return _TriangleBvhNode(
                minimum,
                maximum,
                triangles=tuple(record[0] for record in records),
            )

        axis = max(range(3), key=lambda index: maximum[index] - minimum[index])
        records.sort(key=lambda record: record[3][axis])
        midpoint = len(records) // 2
        return _TriangleBvhNode(
            minimum,
            maximum,
            left=cls._build(records[:midpoint]),
            right=cls._build(records[midpoint:]),
        )

    def ray_hit_distance(
        self,
        origin: Vec3,
        direction: Vec3,
        maximum_distance: float,
    ) -> float | None:
        root = self._root
        if root is None:
            return None
        root_distance = ray_aabb_distance(
            origin, direction, root.minimum, root.maximum, maximum_distance
        )
        if root_distance is None:
            return None

        nearest: float | None = None
        pending = [(root_distance, root)]
        while pending:
            entry_distance, node = pending.pop()
            if nearest is not None and entry_distance > nearest:
                continue
            if node.triangles:
                distance_limit = nearest if nearest is not None else maximum_distance
                for triangle in node.triangles:
                    hit_distance = ray_triangle_distance(
                        origin, direction, triangle, distance_limit
                    )
                    if hit_distance is not None and (
                        nearest is None or hit_distance < nearest
                    ):
                        nearest = hit_distance
                continue

            children = []
            distance_limit = nearest if nearest is not None else maximum_distance
            for child in (node.left, node.right):
                if child is None:
                    continue
                child_distance = ray_aabb_distance(
                    origin,
                    direction,
                    child.minimum,
                    child.maximum,
                    distance_limit,
                )
                if child_distance is not None:
                    children.append((child_distance, child))
            children.sort(key=lambda child: child[0], reverse=True)
            pending.extend(children)
        return nearest


def ray_sphere_distance(
    origin: Vec3,
    direction: Vec3,
    center: Vec3,
    radius: float,
    maximum_distance: float,
) -> float | None:
    """Return the nearest nonnegative ray distance to a sphere, if within range."""
    if radius <= 0.0 or maximum_distance < 0.0 or direction.lengthSquared() < 1e-12:
        return None
    ray = Vec3(direction)
    ray.normalize()
    offset = Vec3(origin) - center
    projected = offset.dot(ray)
    discriminant = projected * projected - (offset.lengthSquared() - radius * radius)
    if discriminant < 0.0:
        return None
    root = math.sqrt(discriminant)
    near_distance = -projected - root
    far_distance = -projected + root
    distance = near_distance if near_distance >= 0.0 else far_distance
    return distance if 0.0 <= distance <= maximum_distance else None


def ray_triangle_distance(
    origin: Vec3,
    direction: Vec3,
    triangle: Triangle,
    maximum_distance: float,
) -> float | None:
    """Return a ray/triangle hit distance using a two-sided Moller-Trumbore test."""
    edge_one = triangle[1] - triangle[0]
    edge_two = triangle[2] - triangle[0]
    cross = direction.cross(edge_two)
    determinant = edge_one.dot(cross)
    if abs(determinant) < 1e-8:
        return None
    inverse_determinant = 1.0 / determinant
    offset = origin - triangle[0]
    barycentric_u = offset.dot(cross) * inverse_determinant
    if barycentric_u < 0.0 or barycentric_u > 1.0:
        return None
    second_cross = offset.cross(edge_one)
    barycentric_v = direction.dot(second_cross) * inverse_determinant
    if barycentric_v < 0.0 or barycentric_u + barycentric_v > 1.0:
        return None
    distance = edge_two.dot(second_cross) * inverse_determinant
    if 1e-4 < distance <= maximum_distance:
        return distance
    return None


def ray_mesh_hit_distance(
    origin: Vec3,
    direction: Vec3,
    triangles: Iterable[Triangle],
    maximum_distance: float,
) -> float | None:
    """Return the nearest positive intersection against actual triangle geometry."""
    nearest: float | None = None
    for triangle in triangles:
        distance = ray_triangle_distance(origin, direction, triangle, maximum_distance)
        if distance is not None and (nearest is None or distance < nearest):
            nearest = distance
    return nearest


def ray_aabb_distance(
    origin: Vec3,
    direction: Vec3,
    minimum: Vec3,
    maximum: Vec3,
    maximum_distance: float,
) -> float | None:
    """Return the nearest nonnegative ray distance through an axis-aligned box."""
    near_distance = 0.0
    far_distance = maximum_distance
    for axis in range(3):
        component = direction[axis]
        if abs(component) < 1e-8:
            if origin[axis] < minimum[axis] or origin[axis] > maximum[axis]:
                return None
            continue
        first = (minimum[axis] - origin[axis]) / component
        second = (maximum[axis] - origin[axis]) / component
        if first > second:
            first, second = second, first
        near_distance = max(near_distance, first)
        far_distance = min(far_distance, second)
        if near_distance > far_distance:
            return None
    return near_distance if near_distance <= maximum_distance else None
