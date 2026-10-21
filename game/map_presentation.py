"""Panda3D presentation helpers for map skyboxes and route centerlines."""

from __future__ import annotations

import math
from pathlib import Path

from panda3d.core import (
    CardMaker,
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
    TransparencyAttrib,
    Vec4,
)

from game.field_generation import FieldDefinition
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


def create_field_nebula(parent: NodePath, field: FieldDefinition) -> NodePath:
    """Present a nebula as layered, field-bounded soft cards."""
    if field.nebula is None:
        raise ValueError(f"Field '{field.id}' hat keine nebula-Funktion")
    root = parent.attachNewNode(f"field-nebula-{field.id}")
    root.setPos(*field.position)
    root.setHpr(*field.rotation_degrees)
    texture = _create_soft_cloud_texture()
    color = field.nebula.color
    alpha = float(field.nebula.density) * 0.32
    dimensions = field.size
    planes = (
        (0, dimensions[1], dimensions[2], (90.0, 90.0, 0.0)),
        (1, dimensions[0], dimensions[2], (0.0, 90.0, 0.0)),
        (2, dimensions[0], dimensions[1], (0.0, 0.0, 0.0)),
    )
    for normal_axis, width_radius, height_radius, hpr in planes:
        for offset_fraction in (-0.52, 0.0, 0.52):
            cross_section = math.sqrt(1.0 - offset_fraction * offset_fraction)
            offset = dimensions[normal_axis] * offset_fraction
            maker = CardMaker(f"nebula-layer-{normal_axis}")
            maker.setFrame(
                -width_radius * cross_section,
                width_radius * cross_section,
                -height_radius * cross_section,
                height_radius * cross_section,
            )
            card = root.attachNewNode(maker.generate())
            card.setHpr(*hpr)
            if normal_axis == 0:
                card.setX(offset)
            elif normal_axis == 1:
                card.setY(offset)
            else:
                card.setZ(offset)
            card.setTexture(texture, 1)
            card.setColor(color[0], color[1], color[2], alpha)
            card.setTransparency(TransparencyAttrib.MAlpha)
            card.setDepthWrite(False)
            card.setTwoSided(True)
            card.setBin("transparent", 10)
    root.setLightOff(1)
    return root


def _create_soft_cloud_texture() -> Texture:
    size = 64
    pixels = bytearray()
    for y in range(size):
        for x in range(size):
            nx = (x + 0.5) / size * 2.0 - 1.0
            ny = (y + 0.5) / size * 2.0 - 1.0
            radius_squared = nx * nx + ny * ny
            if radius_squared >= 1.0:
                opacity = 0
            else:
                cloud = (
                    0.64
                    + 0.20 * math.sin(nx * 9.0 + math.cos(ny * 5.0))
                    + 0.16 * math.cos(ny * 11.0 - math.sin(nx * 7.0))
                )
                opacity = round(255 * (1.0 - radius_squared) ** 2 * max(0.0, cloud))
            pixels.extend((255, 255, 255, opacity))
    texture = Texture("field-soft-cloud")
    texture.setup2dTexture(
        size, size, Texture.T_unsigned_byte, Texture.F_rgba
    )
    texture.setRamImage(bytes(pixels))
    texture.setMinfilter(Texture.FTLinearMipmapLinear)
    texture.setMagfilter(Texture.FTLinear)
    return texture
