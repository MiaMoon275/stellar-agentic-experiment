"""Deterministic visual reference world for the initial runtime milestone."""

from __future__ import annotations

import math
from dataclasses import dataclass

from panda3d.core import (
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    GeomVertexWriter,
    LineSegs,
    NodePath,
    TransparencyAttrib,
    Vec3,
    Vec4,
)

from game.highway_geometry import RouteSample


GRID_SPACING_METERS = 10
GRID_MAJOR_SPACING_METERS = 50
GRID_HALF_EXTENT_METERS = 250
GRID_HEIGHT_METERS = -10
SCALE_CUBES = (
    ("scale-cube-2m", 2.0, (18.0, 8.0, -9.0), (0.2, 0.75, 0.9, 1.0)),
    ("scale-cube-10m", 10.0, (-24.0, 32.0, -5.0), (0.85, 0.65, 0.2, 1.0)),
    ("scale-cube-25m", 25.0, (34.0, 68.0, 2.5), (0.8, 0.35, 0.28, 1.0)),
)
WORLD_BOUNDS = ((-250.0, -250.0, -100.0), (250.0, 250.0, 200.0))


@dataclass(frozen=True)
class TestWorldObject:
    id: str
    name: str
    category: str
    position: tuple[float, float, float]
    collision_radius: float
    visual_size: float
    color: tuple[float, float, float, float]
    shield: float
    hull: float
    shape: str = "cube"


TEST_OBJECTS = (
    TestWorldObject(
        "station_alpha", "Placeholder Station Alpha", "stationary",
        (0.0, 110.0, 8.0), 13.0, 20.0, (0.36, 0.58, 0.72, 1.0), 0.0, 250.0,
    ),
    TestWorldObject(
        "gate_alpha", "Placeholder Gate Alpha", "stationary",
        (0.0, 190.0, 8.0), 3.0, 9.0, (0.28, 0.86, 0.77, 1.0), 0.0, 100.0, "ring",
    ),
    TestWorldObject(
        "enemy_alpha", "Placeholder Enemy Alpha", "enemy",
        (36.0, 58.0, 8.0), 3.5, 5.0, (0.9, 0.32, 0.26, 1.0), 25.0, 100.0,
    ),
    TestWorldObject(
        "neutral_alpha", "Placeholder Neutral Alpha", "neutral",
        (-36.0, 58.0, 8.0), 3.5, 5.0, (0.72, 0.74, 0.54, 1.0), 0.0, 50.0,
    ),
)


def build_test_world(parent: NodePath) -> tuple[NodePath, tuple[str, ...]]:
    """Build the fixed background, XY grid, XYZ axes, and scale cubes."""
    world_root = parent.attachNewNode("test-world")
    _build_starfield(world_root)
    _build_grid(world_root)
    _build_axes(world_root)
    for object_id, edge_length, position, color in SCALE_CUBES:
        cube = world_root.attachNewNode(_make_cube(object_id))
        cube.setName(object_id)
        cube.setScale(edge_length)
        cube.setPos(*position)
        cube.setColor(*color)
        cube.setTwoSided(True)
    for object_spec in TEST_OBJECTS:
        if object_spec.shape == "ring":
            placeholder = _make_gate(world_root, object_spec)
        else:
            placeholder = world_root.attachNewNode(_make_cube(f"placeholder-{object_spec.id}"))
            placeholder.setScale(object_spec.visual_size)
            placeholder.setColor(*object_spec.color)
            placeholder.setTwoSided(True)
        placeholder.setName(f"placeholder-{object_spec.id}")
        placeholder.setPos(*object_spec.position)
    return world_root, tuple(spec[0] for spec in SCALE_CUBES)


def build_highway_route_debug(parent: NodePath, samples: tuple[RouteSample, ...]) -> NodePath:
    """Draw every adjacent route sample as one continuous, high-contrast line."""
    if len(samples) < 2:
        raise ValueError("A visible highway route requires at least two samples")
    lines = LineSegs("highway-route-sampled-centerline")
    lines.setThickness(5.0)
    lines.setColor(Vec4(1.0, 0.78, 0.12, 1.0))
    lines.moveTo(*samples[0].position)
    for sample in samples[1:]:
        lines.drawTo(*sample.position)
    route = parent.attachNewNode(lines.create())
    route.setName("highway-route-sampled-centerline")
    route.setLightOff(1)
    route.setDepthWrite(False)
    return route


def _make_gate(parent: NodePath, object_spec: TestWorldObject) -> NodePath:
    lines = LineSegs(f"placeholder-{object_spec.id}")
    lines.setThickness(3.0)
    lines.setColor(Vec4(*object_spec.color))
    segment_count = 48
    radius = object_spec.visual_size
    for index in range(segment_count):
        start_angle = 2.0 * math.pi * index / segment_count
        end_angle = 2.0 * math.pi * (index + 1) / segment_count
        lines.moveTo(radius * math.cos(start_angle), 0, radius * math.sin(start_angle))
        lines.drawTo(radius * math.cos(end_angle), 0, radius * math.sin(end_angle))
    return parent.attachNewNode(lines.create())


def _build_starfield(parent: NodePath) -> None:
    lines = LineSegs("fixed-starfield")
    lines.setThickness(1.4)
    lines.setColor(Vec4(0.56, 0.68, 0.78, 0.85))
    star_count = 144
    golden_angle = math.pi * (3.0 - math.sqrt(5.0))
    for index in range(star_count):
        z = 1.0 - 2.0 * (index + 0.5) / star_count
        radius = math.sqrt(1.0 - z * z)
        angle = index * golden_angle
        point = Vec3(radius * math.cos(angle), radius * math.sin(angle), z) * 450.0
        tangent = Vec3(-math.sin(angle), math.cos(angle), 0)
        tangent.normalize()
        tangent *= 0.7
        lines.moveTo(point - tangent)
        lines.drawTo(point + tangent)
    starfield = parent.attachNewNode(lines.create())
    starfield.setName("fixed-starfield")
    starfield.setDepthWrite(False)
    starfield.setTransparency(TransparencyAttrib.MAlpha)


def _build_grid(parent: NodePath) -> None:
    minor = LineSegs("xy-grid-minor-10m")
    major = LineSegs("xy-grid-major-50m")
    minor.setThickness(1.1)
    minor.setColor(Vec4(0.19, 0.31, 0.38, 0.32))
    major.setThickness(1.8)
    major.setColor(Vec4(0.31, 0.49, 0.56, 0.52))
    line_count = GRID_HALF_EXTENT_METERS // GRID_SPACING_METERS
    for index in range(-line_count, line_count + 1):
        coordinate = float(index * GRID_SPACING_METERS)
        lines = major if coordinate % GRID_MAJOR_SPACING_METERS == 0 else minor
        lines.moveTo(-GRID_HALF_EXTENT_METERS, coordinate, GRID_HEIGHT_METERS)
        lines.drawTo(GRID_HALF_EXTENT_METERS, coordinate, GRID_HEIGHT_METERS)
        lines.moveTo(coordinate, -GRID_HALF_EXTENT_METERS, GRID_HEIGHT_METERS)
        lines.drawTo(coordinate, GRID_HALF_EXTENT_METERS, GRID_HEIGHT_METERS)
    for node in (parent.attachNewNode(minor.create()), parent.attachNewNode(major.create())):
        node.setTransparency(TransparencyAttrib.MAlpha)
        node.setDepthWrite(False)


def _build_axes(parent: NodePath) -> None:
    axes = LineSegs("world-axes-xyz")
    axes.setThickness(3.0)
    axes.setColor(Vec4(0.92, 0.3, 0.24, 1.0))
    axes.moveTo(0, 0, 0)
    axes.drawTo(30, 0, 0)
    axes.setColor(Vec4(0.28, 0.88, 0.52, 1.0))
    axes.moveTo(0, 0, 0)
    axes.drawTo(0, 30, 0)
    axes.setColor(Vec4(0.32, 0.62, 1.0, 1.0))
    axes.moveTo(0, 0, 0)
    axes.drawTo(0, 0, 30)
    parent.attachNewNode(axes.create()).setName("world-axes-xyz")


def _make_cube(name: str) -> GeomNode:
    half = 0.5
    faces = (
        (((-half, -half, -half), (-half, half, -half), (half, half, -half), (half, -half, -half)), (0, 0, -1)),
        (((-half, -half, half), (half, -half, half), (half, half, half), (-half, half, half)), (0, 0, 1)),
        (((-half, -half, -half), (half, -half, -half), (half, -half, half), (-half, -half, half)), (0, -1, 0)),
        (((-half, half, -half), (-half, half, half), (half, half, half), (half, half, -half)), (0, 1, 0)),
        (((-half, -half, -half), (-half, -half, half), (-half, half, half), (-half, half, -half)), (-1, 0, 0)),
        (((half, -half, -half), (half, half, -half), (half, half, half), (half, -half, half)), (1, 0, 0)),
    )
    vertex_data = GeomVertexData(name, GeomVertexFormat.getV3n3(), Geom.UHStatic)
    vertex_writer = GeomVertexWriter(vertex_data, "vertex")
    normal_writer = GeomVertexWriter(vertex_data, "normal")
    primitive = GeomTriangles(Geom.UHStatic)
    row = 0
    for points, normal_values in faces:
        normal = Vec3(*normal_values)
        for point in points:
            vertex_writer.addData3(*point)
            normal_writer.addData3(normal)
        primitive.addVertices(row, row + 1, row + 2)
        primitive.addVertices(row, row + 2, row + 3)
        row += 4
    geometry = Geom(vertex_data)
    geometry.addPrimitive(primitive)
    node = GeomNode(name)
    node.addGeom(geometry)
    return node
