"""Panda3D presentation helpers for map skyboxes and route centerlines."""

from __future__ import annotations

import math
from pathlib import Path

from panda3d.core import (
    CullFaceAttrib,
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    GeomVertexWriter,
    LQuaternionf,
    LineSegs,
    NodePath,
    Shader,
    Texture,
    TransparencyAttrib,
    Vec4,
    Vec3,
)

from game.field_generation import FieldDefinition
from game.highway_geometry import RouteSample
from game.obj_pipeline import ModelLoadError, load_texture_cached


def create_equirectangular_skybox(
    loader: object, parent: NodePath, texture_path: Path | None
) -> NodePath | None:
    """Build the runtime's inward-facing equirectangular map skybox."""
    if texture_path is None:
        return None
    texture = load_texture_cached(loader, texture_path)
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


def create_nebula_volume_node(
    parent: NodePath,
    field: FieldDefinition,
    noise_texture: Texture,
    shader: Shader,
) -> NodePath:
    """Create an ellipsoid proxy whose visible surface raymarches its volume."""
    if field.nebula is None:
        raise ValueError(f"Field '{field.id}' hat keine nebula-Funktion")
    rings = 16
    segments = 32
    vertex_data = GeomVertexData(
        f"field-volume-{field.id}",
        GeomVertexFormat.getV3(),
        Geom.UHStatic,
    )
    writer = GeomVertexWriter(vertex_data, "vertex")
    for ring in range(rings + 1):
        latitude = -math.pi * 0.5 + math.pi * ring / rings
        ring_radius = math.cos(latitude)
        for segment in range(segments + 1):
            longitude = 2.0 * math.pi * segment / segments
            writer.addData3(
                ring_radius * math.sin(longitude),
                ring_radius * math.cos(longitude),
                math.sin(latitude),
            )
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
    geometry_node = GeomNode(f"field-volume-{field.id}")
    geometry_node.addGeom(geometry)
    node = parent.attachNewNode(geometry_node)
    node.setName(f"field-nebula-{field.id}")
    node.setPos(*field.position)
    node.setHpr(*field.rotation_degrees)
    node.setScale(*field.size)
    node.setShader(shader)
    node.setShaderInput("fieldCenter", Vec3(*field.position))
    axis_x, axis_y, axis_z = field_orientation_axes(field)
    node.setShaderInput("fieldAxisX", axis_x)
    node.setShaderInput("fieldAxisY", axis_y)
    node.setShaderInput("fieldAxisZ", axis_z)
    node.setShaderInput("fieldRadii", Vec3(*field.size))
    node.setShaderInput(
        "fieldColor",
        Vec3(*(float(channel) for channel in field.nebula.color)),
    )
    node.setShaderInput("fieldDensity", float(field.nebula.density))
    node.setShaderInput(
        "nebulaIntensityArea", float(field.nebula_intensity_area)
    )
    node.setShaderInput(
        "fieldNoiseOffset",
        Vec3(
            (field.seed & 0xFFFF) / 65536.0,
            ((field.seed >> 16) & 0xFFFF) / 65536.0,
            ((field.seed >> 32) & 0xFFFF) / 65536.0,
        ),
    )
    node.setShaderInput("nebulaNoiseTexture", noise_texture)
    node.setTransparency(TransparencyAttrib.MAlpha)
    node.setDepthTest(True)
    node.setDepthWrite(False)
    node.setAttrib(CullFaceAttrib.make(CullFaceAttrib.MCullClockwise))
    node.setBin("transparent", 10)
    return node


def create_nebula_volume_shader() -> Shader:
    """Build the fragment shader used by one ellipsoid proxy."""
    vertex_shader = """#version 130
uniform mat4 p3d_ModelViewProjectionMatrix;
uniform mat4 p3d_ModelMatrix;
in vec4 p3d_Vertex;
out vec3 worldSurface;

void main() {
    worldSurface = (p3d_ModelMatrix * p3d_Vertex).xyz;
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
}
"""
    fragment_shader = """#version 130
uniform sampler3D nebulaNoiseTexture;
uniform vec3 cameraOrigin;
uniform vec3 fieldCenter;
uniform vec3 fieldAxisX;
uniform vec3 fieldAxisY;
uniform vec3 fieldAxisZ;
uniform vec3 fieldRadii;
uniform vec3 fieldColor;
uniform vec3 fieldNoiseOffset;
uniform float fieldDensity;
uniform float nebulaIntensityArea;
in vec3 worldSurface;
out vec4 p3d_FragColor;

vec4 marchField(
    vec3 rayOrigin,
    vec3 rayDirection,
    vec3 radii,
    vec3 nebulaColor,
    float nebulaDensity,
    float intensityArea,
    vec3 noiseOffset
) {
    float quadratic = dot(rayDirection, rayDirection);
    float halfLinear = dot(rayOrigin, rayDirection);
    float constant = dot(rayOrigin, rayOrigin) - 1.0;
    float discriminant = halfLinear * halfLinear - quadratic * constant;
    if (discriminant <= 0.0 || quadratic <= 0.000001) {
        return vec4(0.0);
    }

    float root = sqrt(discriminant);
    float enterDistance = (-halfLinear - root) / quadratic;
    float exitDistance = (-halfLinear + root) / quadratic;
    float startDistance = max(enterDistance, 0.0);
    float endDistance = exitDistance;
    if (endDistance <= startDistance) {
        return vec4(0.0);
    }

    const int STEPS = 16;
    float stepLength = (endDistance - startDistance) / float(STEPS);
    float extinction = nebulaDensity * 6.0 / max(2.0 * max(radii.x, max(radii.y, radii.z)), 1.0);
    float transmittance = 1.0;
    vec3 inScatter = vec3(0.0);
    for (int stepIndex = 0; stepIndex < STEPS; ++stepIndex) {
        float distanceAlongRay = startDistance + (float(stepIndex) + 0.5) * stepLength;
        vec3 localPosition = rayOrigin + rayDirection * distanceAlongRay;
        float edgeFade = 1.0 - smoothstep(
            intensityArea, 1.0, length(localPosition)
        );
        vec3 noisePosition = fract(localPosition * 2.7 + noiseOffset);
        float broadNoise = texture(nebulaNoiseTexture, noisePosition).r;
        float cloudDensity = smoothstep(0.22, 0.78, broadNoise);
        float opticalDepth = cloudDensity * edgeFade * extinction * stepLength;
        float sampleAlpha = 1.0 - exp(-opticalDepth);
        inScatter += transmittance * nebulaColor * sampleAlpha
            * (0.82 + 0.18 * broadNoise);
        transmittance *= 1.0 - sampleAlpha;
        if (transmittance < 0.015) {
            break;
        }
    }
    float alpha = 1.0 - transmittance;
    return vec4(inScatter / max(alpha, 0.0001), alpha);
}

void main() {
    vec3 worldRay = normalize(worldSurface - cameraOrigin);
    vec3 relative = cameraOrigin - fieldCenter;
    vec3 localOrigin = vec3(
        dot(relative, fieldAxisX) / fieldRadii.x,
        dot(relative, fieldAxisY) / fieldRadii.y,
        dot(relative, fieldAxisZ) / fieldRadii.z
    );
    vec3 localDirection = vec3(
        dot(worldRay, fieldAxisX) / fieldRadii.x,
        dot(worldRay, fieldAxisY) / fieldRadii.y,
        dot(worldRay, fieldAxisZ) / fieldRadii.z
    );
    p3d_FragColor = marchField(
        localOrigin, localDirection, fieldRadii, fieldColor,
        fieldDensity, nebulaIntensityArea, fieldNoiseOffset
    );
}
"""
    return Shader.make(Shader.SL_GLSL, vertex_shader, fragment_shader)


def create_nebula_noise_texture(size: int = 32) -> Texture:
    """Create a small deterministic seamless 3D value-noise texture."""
    if type(size) is not int or size < 4:
        raise ValueError("Noise-Texturgröße muss mindestens 4 sein")
    texture = Texture("field-nebula-3d-noise")
    texture.setup3dTexture(size, size, size, Texture.T_unsigned_byte, Texture.F_rgba8)
    texture.setWrapU(Texture.WMRepeat)
    texture.setWrapV(Texture.WMRepeat)
    texture.setWrapW(Texture.WMRepeat)
    texture.setMinfilter(Texture.FTLinear)
    texture.setMagfilter(Texture.FTLinear)
    data = bytearray()
    for z in range(size):
        for y in range(size):
            for x in range(size):
                value = (
                    (x * 0x8DA6B343)
                    ^ (y * 0xD8163841)
                    ^ (z * 0xCB1AB31F)
                    ^ 0x9E3779B9
                ) & 0xFFFFFFFF
                value ^= value >> 16
                value = (value * 0x7FEB352D) & 0xFFFFFFFF
                value ^= value >> 15
                value = (value * 0x846CA68B) & 0xFFFFFFFF
                value ^= value >> 16
                channel = value >> 24
                data.extend((channel, channel, channel, 255))
    texture.setRamImage(bytes(data))
    return texture


def field_orientation_axes(
    field: FieldDefinition,
) -> tuple[Vec3, Vec3, Vec3]:
    orientation = LQuaternionf()
    orientation.setHpr(Vec3(*field.rotation_degrees))
    return (
        orientation.xform(Vec3(1.0, 0.0, 0.0)),
        orientation.xform(Vec3(0.0, 1.0, 0.0)),
        orientation.xform(Vec3(0.0, 0.0, 1.0)),
    )
