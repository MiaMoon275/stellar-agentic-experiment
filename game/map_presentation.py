"""Panda3D presentation helpers for map skyboxes and route centerlines."""

from __future__ import annotations

import math
from pathlib import Path

from panda3d.core import (
    Filename,
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    GeomVertexWriter,
    LineSegs,
    NodePath,
    Texture,
    Vec4,
)

from game.highway_geometry import RouteSample
from game.obj_pipeline import ModelLoadError


def create_equirectangular_skybox(
    loader: object, parent: NodePath, texture_path: Path | None
) -> NodePath | None:
    """Build the runtime's inward-facing equirectangular map skybox."""
    if texture_path is None:
        return None
    texture = loader.loadTexture(Filename.fromOsSpecific(str(texture_path)))
    if texture is None:
        raise ModelLoadError(f"Skybox-Textur konnte nicht geladen werden: {texture_path}")
    texture.setWrapU(Texture.WMRepeat)
    texture.setMinfilter(Texture.FTLinearMipmapLinear)
    texture.setMagfilter(Texture.FTLinear)

    rings = 32
    segments = 64
    vertex_data = GeomVertexData("map-skybox", GeomVertexFormat.getV3t2(), Geom.UHStatic)
    vertex_writer = GeomVertexWriter(vertex_data, "vertex")
    texcoord_writer = GeomVertexWriter(vertex_data, "texcoord")
    for ring in range(rings + 1):
        latitude = -math.pi * 0.5 + math.pi * ring / rings
        ring_radius = math.cos(latitude)
        for segment in range(segments + 1):
            longitude = 2.0 * math.pi * segment / segments
            vertex_writer.addData3(
                ring_radius * math.sin(longitude),
                ring_radius * math.cos(longitude),
                math.sin(latitude),
            )
            texcoord_writer.addData2(segment / segments, ring / rings)

    triangles = GeomTriangles(Geom.UHStatic)
    for ring in range(rings):
        for segment in range(segments):
            lower_left = ring * (segments + 1) + segment
            lower_right = lower_left + 1
            upper_left = lower_left + segments + 1
            upper_right = upper_left + 1
            triangles.addVertices(lower_left, upper_left, lower_right)
            triangles.addVertices(lower_right, upper_left, upper_right)
    triangles.closePrimitive()
    geometry = Geom(vertex_data)
    geometry.addPrimitive(triangles)
    geometry_node = GeomNode("map-skybox")
    geometry_node.addGeom(geometry)
    skybox = parent.attachNewNode(geometry_node)
    skybox.setName("map-skybox")
    skybox.setScale(10000.0)
    skybox.setTexture(texture, 1)
    skybox.setTwoSided(True)
    skybox.setLightOff(1)
    skybox.setDepthTest(False)
    skybox.setDepthWrite(False)
    skybox.setBin("background", 0)
    return skybox


def build_route_visualization(
    parent: NodePath,
    samples: tuple[RouteSample, ...],
    name: str = "highway-route-sampled-centerline",
) -> NodePath:
    """Draw the deterministic route samples as a continuous high-contrast line."""
    if len(samples) < 2:
        raise ValueError("A visible highway route requires at least two samples")
    lines = LineSegs(name)
    lines.setThickness(5.0)
    lines.setColor(Vec4(1.0, 0.78, 0.12, 1.0))
    lines.moveTo(*samples[0].position)
    for sample in samples[1:]:
        lines.drawTo(*sample.position)
    route = parent.attachNewNode(lines.create())
    route.setName(name)
    route.setLightOff(1)
    route.setDepthWrite(False)
    return route
