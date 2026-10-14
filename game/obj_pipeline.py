"""Wavefront OBJ and diffuse-texture loading for the bundled model assets."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Sequence

from panda3d.core import (
    Filename,
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    GeomVertexWriter,
    NodePath,
    Texture,
    Vec3,
)


class ModelLoadError(RuntimeError):
    """A model or one of its required material resources could not be loaded."""


def load_obj_model(
    loader: object,
    parent: NodePath,
    model_path: Path,
    name: str,
    diffuse_texture_path: Path | None = None,
) -> tuple[NodePath, Vec3, Path]:
    """Load one bundled OBJ and its selected or MTL-referenced diffuse texture."""
    model_path = model_path.resolve()
    try:
        source = model_path.read_text(encoding="utf-8-sig")
        vertices, triangles, triangle_uvs = parse_obj_data(source)
        texture_path = (
            diffuse_texture_path.resolve()
            if diffuse_texture_path is not None
            else find_diffuse_texture(model_path, source)
        )
        if not texture_path.is_file():
            raise FileNotFoundError(f"Diffuse-Textur fehlt: {texture_path}")
    except (OSError, UnicodeError, ValueError) as error:
        raise ModelLoadError(f"Modellressource {model_path} ist ungültig: {error}") from error

    try:
        texture = loader.loadTexture(Filename.fromOsSpecific(str(texture_path)))
    except (OSError, RuntimeError) as error:
        raise ModelLoadError(f"Textur {texture_path} für Modell {model_path} konnte nicht geladen werden: {error}") from error
    if texture is None:
        raise ModelLoadError(f"Textur {texture_path} für Modell {model_path} konnte Panda3D nicht laden")
    texture.setWrapU(Texture.WMRepeat)
    texture.setWrapV(Texture.WMRepeat)
    texture.setMinfilter(Texture.FTLinearMipmapLinear)
    texture.setMagfilter(Texture.FTLinear)
    texture.setAnisotropicDegree(8)

    try:
        mesh = make_mesh(vertices, triangles, triangle_uvs)
    except ValueError as error:
        raise ModelLoadError(f"Geometrie in {model_path} konnte nicht aufgebaut werden: {error}") from error
    model_node = parent.attachNewNode(mesh)
    model_node.setName(name)
    model_node.setColor(0.92, 0.96, 0.9, 1)
    model_node.setTexture(texture, 1)
    model_node.setTwoSided(True)

    bounds_min = Vec3(
        min(vertex.x for vertex in vertices),
        min(vertex.y for vertex in vertices),
        min(vertex.z for vertex in vertices),
    )
    bounds_max = Vec3(
        max(vertex.x for vertex in vertices),
        max(vertex.y for vertex in vertices),
        max(vertex.z for vertex in vertices),
    )
    center = (bounds_min + bounds_max) * 0.5
    return model_node, center, texture_path


def find_diffuse_texture(model_path: Path, source: str) -> Path:
    """Resolve the OBJ's MTL map_Kd path; required assets never fall back silently."""
    libraries = []
    for raw_line in source.splitlines():
        fields = raw_line.partition("#")[0].split()
        if fields and fields[0] == "mtllib" and len(fields) > 1:
            libraries.append(model_path.parent / " ".join(fields[1:]))
    if len(libraries) != 1:
        raise ValueError(f"genau eine mtllib-Angabe erwartet, gefunden: {len(libraries)}")

    material_path = libraries[0].resolve()
    if not material_path.is_file():
        raise FileNotFoundError(f"MTL-Datei fehlt: {material_path}")
    material_source = material_path.read_text(encoding="utf-8-sig")
    texture_references = []
    for raw_line in material_source.splitlines():
        fields = raw_line.partition("#")[0].split()
        if fields and fields[0] == "map_Kd" and len(fields) > 1:
            texture_references.append(fields[-1])
    if len(texture_references) != 1:
        raise ValueError(f"{material_path}: genau eine map_Kd-Angabe erwartet, gefunden: {len(texture_references)}")

    texture_path = (material_path.parent / texture_references[0]).resolve()
    if not texture_path.is_file():
        raise FileNotFoundError(f"Diffuse-Textur fehlt: {texture_path} (referenziert in {material_path})")
    return texture_path


def parse_obj_data(
    source: str,
) -> tuple[list[Vec3], list[tuple[int, int, int]], list[tuple[tuple[float, float] | None, ...]]]:
    """Parse the bundled OBJ subset: v, vt, and triangulated f records."""
    vertices: list[Vec3] = []
    texture_coordinates: list[tuple[float, float]] = []
    triangles: list[tuple[int, int, int]] = []
    triangle_uvs: list[tuple[tuple[float, float] | None, ...]] = []

    for line_number, raw_line in enumerate(source.splitlines(), start=1):
        fields = raw_line.partition("#")[0].split()
        if not fields:
            continue
        if fields[0] == "v":
            if len(fields) < 4:
                raise ValueError(f"Zeile {line_number}: Vertex benötigt x-, y- und z-Werte")
            try:
                vertex = Vec3(float(fields[1]), float(fields[2]), float(fields[3]))
            except ValueError as error:
                raise ValueError(f"Zeile {line_number}: ungültige Vertex-Koordinaten") from error
            if not all(math.isfinite(value) for value in vertex):
                raise ValueError(f"Zeile {line_number}: Vertex-Koordinaten müssen endlich sein")
            vertices.append(vertex)
        elif fields[0] == "vt":
            if len(fields) < 3:
                raise ValueError(f"Zeile {line_number}: Texturkoordinate benötigt u- und v-Werte")
            try:
                coordinate = (float(fields[1]), float(fields[2]))
            except ValueError as error:
                raise ValueError(f"Zeile {line_number}: ungültige Texturkoordinaten") from error
            if not all(math.isfinite(value) for value in coordinate):
                raise ValueError(f"Zeile {line_number}: Texturkoordinaten müssen endlich sein")
            texture_coordinates.append(coordinate)
        elif fields[0] == "f":
            if len(fields) < 4:
                raise ValueError(f"Zeile {line_number}: Fläche benötigt mindestens drei Vertices")
            face_indices: list[int] = []
            face_uvs: list[tuple[float, float] | None] = []
            for field in fields[1:]:
                indices = field.split("/")
                try:
                    object_index = int(indices[0])
                except (IndexError, ValueError) as error:
                    raise ValueError(f"Zeile {line_number}: ungültiger Flächenindex '{field}'") from error
                if object_index == 0:
                    raise ValueError(f"Zeile {line_number}: OBJ-Indizes dürfen nicht null sein")
                vertex_index = object_index - 1 if object_index > 0 else len(vertices) + object_index
                if vertex_index < 0 or vertex_index >= len(vertices):
                    raise ValueError(f"Zeile {line_number}: Vertexindex {object_index} außerhalb des Bereichs")
                face_indices.append(vertex_index)

                if len(indices) > 1 and indices[1]:
                    try:
                        texture_index = int(indices[1])
                    except ValueError as error:
                        raise ValueError(f"Zeile {line_number}: ungültiger Texturindex '{indices[1]}'") from error
                    if texture_index == 0:
                        raise ValueError(f"Zeile {line_number}: OBJ-Texturindizes dürfen nicht null sein")
                    texture_index = texture_index - 1 if texture_index > 0 else len(texture_coordinates) + texture_index
                    if texture_index < 0 or texture_index >= len(texture_coordinates):
                        raise ValueError(f"Zeile {line_number}: Texturindex {indices[1]} außerhalb des Bereichs")
                    face_uvs.append(texture_coordinates[texture_index])
                else:
                    face_uvs.append(None)

            for index in range(1, len(face_indices) - 1):
                triangles.append((face_indices[0], face_indices[index], face_indices[index + 1]))
                triangle_uvs.append((face_uvs[0], face_uvs[index], face_uvs[index + 1]))

    if not vertices:
        raise ValueError("keine OBJ-Vertices gefunden")
    if not triangles:
        raise ValueError("keine OBJ-Flächen gefunden")
    return vertices, triangles, triangle_uvs


def make_mesh(
    vertices: Sequence[Vec3],
    triangles: Sequence[tuple[int, int, int]],
    triangle_uvs: Sequence[tuple[tuple[float, float] | None, ...]],
) -> GeomNode:
    """Build textured geometry with area-weighted normals blended below 50 degrees."""
    vertex_data = GeomVertexData("obj-vertices", GeomVertexFormat.getV3n3t2(), Geom.UHStatic)
    vertex_writer = GeomVertexWriter(vertex_data, "vertex")
    normal_writer = GeomVertexWriter(vertex_data, "normal")
    texcoord_writer = GeomVertexWriter(vertex_data, "texcoord")
    primitive = GeomTriangles(Geom.UHStatic)
    raw_normals: list[Vec3 | None] = []
    unit_normals: list[Vec3 | None] = []
    adjacent: dict[int, list[int]] = {}

    for face_id, (first, second, third) in enumerate(triangles):
        raw = (vertices[second] - vertices[first]).cross(vertices[third] - vertices[first])
        if raw.lengthSquared() < 1e-12:
            raw_normals.append(None)
            unit_normals.append(None)
            continue
        unit = Vec3(raw)
        unit.normalize()
        raw_normals.append(raw)
        unit_normals.append(unit)
        for vertex_index in (first, second, third):
            adjacent.setdefault(vertex_index, []).append(face_id)

    crease_cosine = math.cos(math.radians(50))
    row = 0
    for triangle_index, (first, second, third) in enumerate(triangles):
        normal = unit_normals[triangle_index]
        if normal is None:
            continue
        points = (vertices[first], vertices[second], vertices[third])
        corner_normals = []
        for vertex_index in (first, second, third):
            blended = Vec3(0, 0, 0)
            for adjacent_face in adjacent[vertex_index]:
                adjacent_normal = unit_normals[adjacent_face]
                if adjacent_normal is not None and adjacent_normal.dot(normal) > crease_cosine:
                    raw_normal = raw_normals[adjacent_face]
                    if raw_normal is not None:
                        blended += raw_normal
            blended.normalize()
            corner_normals.append(blended)

        absolute_normal = (abs(normal.x), abs(normal.y), abs(normal.z))
        if absolute_normal[2] >= absolute_normal[0] and absolute_normal[2] >= absolute_normal[1]:
            uv_axes = (0, 1)
        elif absolute_normal[0] >= absolute_normal[1]:
            uv_axes = (1, 2)
        else:
            uv_axes = (0, 2)

        face_uvs = triangle_uvs[triangle_index]
        for point_index, point in enumerate(points):
            vertex_writer.addData3(point)
            normal_writer.addData3(corner_normals[point_index])
            uv = face_uvs[point_index]
            if uv is None:
                uv = (point[uv_axes[0]] * 0.6, point[uv_axes[1]] * 0.6)
            texcoord_writer.addData2f(*uv)
        primitive.addVertices(row, row + 1, row + 2)
        primitive.closePrimitive()
        row += 3

    if row == 0:
        raise ValueError("OBJ-Flächen enthalten keine nicht-entarteten Dreiecke")
    geometry = Geom(vertex_data)
    geometry.addPrimitive(primitive)
    mesh_node = GeomNode("obj-model")
    mesh_node.addGeom(geometry)
    return mesh_node
