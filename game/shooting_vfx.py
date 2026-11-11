"""Declarative shooting presentation. No gameplay state or gameplay RNG lives here.

Coordinates are metres, seconds, Z-up/+Y-forward. Sphere and smoke are
textured planar impostors, not volumetric geometry. Prepared assets are frozen
by asset_loader; the simulation can also run without a graphics window.
"""
from __future__ import annotations

import hashlib
import itertools
import math
import random
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from panda3d.core import (
    ColorBlendAttrib,
    Filename,
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    GeomVertexWriter,
    NodePath,
    PNMImage,
    Quat,
    Shader,
    Texture,
    TexturePool,
    TransparencyAttrib,
    Vec3,
)

# Safety ceilings tuned after offscreen concurrent-fire profiling, not a capacity promise.
MAX_ELEMENTS = 512
MAX_INSTANCE = 192
MAX_SEGMENTS = 2048
MAX_CATCHUP = 64
MAX_INSTANCES = 256

_VERTEX_SHADER = """#version 130
uniform mat4 p3d_ModelViewProjectionMatrix;
in vec4 p3d_Vertex;
in vec4 p3d_Color;
in vec2 p3d_MultiTexCoord0;
out vec4 color;
out vec2 uv;
void main() {
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
    color = p3d_Color;
    uv = p3d_MultiTexCoord0;
}
"""
_FRAGMENT_SHADER = """#version 130
uniform sampler2D p3d_Texture0;
uniform vec4 p3d_ColorScale;
uniform float encode_output;
in vec4 color;
in vec2 uv;
out vec4 fragColor;
vec3 decode(vec3 c) {
    return mix(pow((c + 0.055) / 1.055, vec3(2.4)), c / 12.92,
               lessThanEqual(c, vec3(0.04045)));
}
vec3 encode(vec3 c) {
    c = max(c, vec3(0));
    return mix(1.055 * pow(c, vec3(1.0/2.4)) - 0.055, c * 12.92,
               lessThanEqual(c, vec3(0.0031308)));
}
void main() {
    vec4 texel = texture(p3d_Texture0, uv);
    vec4 result = color * p3d_ColorScale * vec4(decode(texel.rgb), texel.a);
    fragColor = vec4(mix(result.rgb, encode(result.rgb), encode_output), result.a);
}
"""


def validate(data, root: Path, context: str) -> None:
    """Strict replacement contract; every error contains the authored field path."""
    def fail(path, message):
        raise ValueError(f"{context}: {path}: {message}")

    def obj(value, path, required, optional=()):
        if not isinstance(value, dict) or not set(required) <= value.keys() or value.keys() - set(required) - set(optional):
            fail(path, f"expected fields {sorted(required)}; optional {sorted(optional)}")

    def num(value, path, low=-1e6, high=1e6):
        if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
            fail(path, f"expected finite number in [{low}, {high}]")

    def integer(value, path, low, high):
        if type(value) is not int or not low <= value <= high:
            fail(path, f"expected integer in [{low}, {high}]")

    def choice(value, path, choices):
        if not isinstance(value, str) or value not in choices:
            fail(path, f"expected one of {choices}")

    def boolean(value, path):
        if type(value) is not bool:
            fail(path, "expected boolean")

    def vector(value, path):
        if not isinstance(value, list) or len(value) != 3:
            fail(path, "expected XYZ triple")
        for i, n in enumerate(value):
            num(n, f"{path}[{i}]")

    def ranged(value, path, low, high):
        if isinstance(value, list):
            if len(value) != 2:
                fail(path, "expected scalar or [minimum, maximum]")
            for n in value:
                num(n, path, low, high)
            if value[0] > value[1]:
                fail(path, "reversed range")
        else:
            num(value, path, low, high)

    def color(value, path, weighted=False):
        obj(value, path, {"rgb", "opacity"} | ({"weight"} if weighted else set()))
        if not isinstance(value["rgb"], list) or len(value["rgb"]) != 3:
            fail(path + ".rgb", "expected RGB triple")
        for n in value["rgb"]:
            num(n, path + ".rgb", 0, 1)
        num(value["opacity"], path + ".opacity", 0, 1)
        if weighted:
            num(value["weight"], path + ".weight", 0, 1e6)

    def gradient(value, path, spatial=False):
        obj(value, path, {"stops"} | ({"axis"} if spatial else set()))
        if spatial:
            choice(value["axis"], path + ".axis", {"horizontal", "vertical", "radial", "trail_length", "trail_width"})
        stops = value["stops"]
        if not isinstance(stops, list) or not 2 <= len(stops) <= 32:
            fail(path + ".stops", "expected 2..32 ordered stops including endpoints")
        previous = -1
        for i, stop in enumerate(stops):
            p = f"{path}.stops[{i}]"
            obj(stop, p, {"at", "rgb", "opacity"})
            num(stop["at"], p + ".at", 0, 1)
            if stop["at"] <= previous:
                fail(p + ".at", "stops must be strictly increasing")
            previous = stop["at"]
            color({k: stop[k] for k in ("rgb", "opacity")}, p)
        if stops[0]["at"] != 0 or stops[-1]["at"] != 1:
            fail(path, "gradient endpoints must be 0 and 1")

    obj(data, "visual", {"emitters"}, {"header", "events"})
    if "header" in data:
        obj(data["header"], "header", set(), {"duration"})
        if "duration" in data["header"]:
            num(data["header"]["duration"], "header.duration", 0.000001, 3600)
    emitters = data["emitters"]
    if not isinstance(emitters, list) or not 1 <= len(emitters) <= 16:
        fail("emitters", "expected 1..16 emitters")
    ids = set()
    for i, e in enumerate(emitters):
        p = f"emitters[{i}]({e.get('id', '?') if isinstance(e, dict) else '?'})"
        obj(e, p, {"id", "shape", "emission", "size", "lifetime", "binding", "bind_to_source", "orientation", "color"},
            {"offset", "brightness", "growth", "fade_in", "fade_out", "rotation", "angular_velocity",
             "shimmer", "speed_factor", "cone_half_angle_degrees", "palette", "spatial_gradient",
             "lifetime_gradient", "trail", "width", "constant_width", "plane", "texture", "blend",
             "end", "limit", "priority"})
        if not isinstance(e["id"], str) or not e["id"] or e["id"] in ids:
            fail(p + ".id", "expected unique nonempty ID")
        ids.add(e["id"])
        choice(e["shape"], p + ".shape", {"sphere", "ring", "smoke", "horizontal_line", "vertical_line"})
        choice(e["binding"], p + ".binding", {"attached", "free"})
        boolean(e["bind_to_source"], p + ".bind_to_source")
        choice(e["orientation"], p + ".orientation", {"camera", "projectile", "velocity", "world"})
        choice(e.get("end", "stop" if e["binding"] == "attached" else "drain"), p + ".end", {"stop", "drain"})
        choice(e.get("blend", "alpha"), p + ".blend", {"alpha", "additive"})
        if e["shape"] == "ring":
            choice(e.get("plane"), p + ".plane", {"XZ", "XY", "YZ"})
        if e["shape"] in {"ring", "horizontal_line", "vertical_line"}:
            num(e.get("width"), p + ".width", 0.000001, 100)
        if "constant_width" in e:
            boolean(e["constant_width"], p + ".constant_width")
        ranged(e["size"], p + ".size", 0.000001, 100)
        if e["shape"] == "ring":
            minimum_size=e["size"][0] if isinstance(e["size"],list) else e["size"]
            if e["width"] >= minimum_size/2:
                fail(p + ".width", "ring width must be less than the initial radius")
        ranged(e["lifetime"], p + ".lifetime", 0.000001, 60)
        if e["binding"] == "attached" and ({"speed_factor", "cone_half_angle_degrees"} & e.keys()):
            fail(p, "attached elements cannot configure independent velocity")
        if "speed_factor" in e:
            ranged(e["speed_factor"], p + ".speed_factor", -10, 10)
        num(e.get("cone_half_angle_degrees", 0), p + ".cone_half_angle_degrees", 0, 180)
        for key in ("brightness", "fade_in", "fade_out"):
            num(e.get(key, 0), p + "." + key, 0, 100)
        for key in ("growth", "rotation", "angular_velocity"):
            num(e.get(key, 0), p + "." + key)
        vector(e.get("offset", [0, 0, 0]), p + ".offset")
        integer(e.get("limit", 64), p + ".limit", 1, 256)
        integer(e.get("priority", 0), p + ".priority", 0, 10)
        color(e["color"], p + ".color")
        if "palette" in e:
            if not isinstance(e["palette"], list) or not 1 <= len(e["palette"]) <= 32:
                fail(p + ".palette", "expected 1..32 colors")
            for c in e["palette"]:
                color(c, p + ".palette", True)
            if sum(c["weight"] for c in e["palette"]) <= 0:
                fail(p + ".palette", "positive total weight required")
        for key in ("spatial_gradient", "lifetime_gradient"):
            if key in e:
                gradient(e[key], p + "." + key, key == "spatial_gradient")
        if "spatial_gradient" in e:
            choice(e["spatial_gradient"]["axis"], p + ".spatial_gradient.axis", {"horizontal", "vertical", "radial"})
        if "shimmer" in e:
            s = e["shimmer"]
            obj(s, p + ".shimmer", {"frequency", "amplitude", "random_phase"})
            num(s["frequency"], p + ".shimmer.frequency", 0, 1000)
            num(s["amplitude"], p + ".shimmer.amplitude", 0, 1)
            boolean(s["random_phase"], p + ".shimmer.random_phase")
        em = e["emission"]
        obj(em, p + ".emission", {"mode", "count"}, {"interval", "rate", "immediate", "delay", "duration"})
        choice(em["mode"], p + ".emission.mode", {"once", "interval", "rate"})
        integer(em["count"], p + ".emission.count", 1, 64)
        mode = em["mode"]
        if mode == "once":
            if {"interval", "rate", "immediate"} & em.keys():
                fail(p + ".emission", "once has no repeat settings")
        else:
            field_name = "interval" if mode == "interval" else "rate"
            other = "rate" if mode == "interval" else "interval"
            if other in em or field_name not in em or "immediate" not in em:
                fail(p + ".emission", "repeat mode requires its period/rate and explicit immediate")
            num(em[field_name], p + ".emission." + field_name, 0.000001, 10000)
            boolean(em["immediate"], p + ".emission.immediate")
        for key in ("delay", "duration"):
            if key in em:
                num(em[key], p + ".emission." + key, 0, 3600)
        if "texture" in e:
            resource = e["texture"]
            if not isinstance(resource, str) or "\\" in resource or ":" in resource:
                fail(p + ".texture", "expected project-relative resource path")
            target = (root / resource).resolve()
            if not resource.startswith(("assets/", "content/")) or not target.is_relative_to(root) or not target.is_file():
                fail(p + ".texture", f"missing or escaping resource {resource!r}")
            image = PNMImage()
            if not image.read(Filename.fromOsSpecific(str(target))) or image.getXSize() > 4096 or image.getYSize() > 4096:
                fail(p + ".texture", f"undecodable or oversized image {resource!r}")
        if "trail" in e:
            t = e["trail"]
            obj(t, p + ".trail", {"lifetime", "width", "distance", "interval", "segments", "width_falloff", "opacity_falloff", "color"},
                {"spatial_gradient", "break_distance"})
            for key in ("lifetime", "width", "distance", "interval"):
                num(t[key], p + ".trail." + key, 0.000001, 60)
            for key in ("width_falloff", "opacity_falloff"):
                num(t[key], p + ".trail." + key, 0, 8)
            num(t.get("break_distance", 1000), p + ".trail.break_distance", 0.000001, 1e6)
            integer(t["segments"], p + ".trail.segments", 1, 256)
            color(t["color"], p + ".trail.color")
            if "spatial_gradient" in t:
                gradient(t["spatial_gradient"], p + ".trail.spatial_gradient", True)
                choice(t["spatial_gradient"]["axis"], p + ".trail.spatial_gradient.axis", {"trail_length", "trail_width"})
    if "events" in data:
        # Event profiles are weapon-only and validated by the asset loader.
        obj(data["events"], "events", {"size", "brightness", "muzzle_flash", "impacts"})
        num(data["events"]["size"], "events.size", 0.01, 5)
        num(data["events"]["brightness"], "events.brightness", 0, 8)


def linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def rgba(c):
    return tuple(linear(x) for x in c["rgb"]) + (c["opacity"],)


def gradient(g, u):
    """Ordered linear-light interpolation; endpoint-clamped, white neutral."""
    if not g:
        return (1.0,) * 4
    return interpolate_gradient(prepare_gradient(g), u)


def prepare_gradient(g):
    if not g:
        return ()
    return tuple((s["at"], rgba(s)) for s in g["stops"])


def interpolate_gradient(stops, u):
    if not stops:
        return (1.0,) * 4
    u = max(0.0, min(1.0, u))
    for a, b in itertools.pairwise(stops):
        if u <= b[0]:
            f = (u - a[0]) / (b[0] - a[0])
            return tuple(x + (y - x) * f for x, y in zip(a[1], b[1]))
    return stops[-1][1]


def sample(value, rng):
    return rng.uniform(*value) if isinstance(value, (list, tuple)) else float(value)


def frame(direction, previous=None):
    """Parallel-transport right axis, avoiding a world-up pole singularity."""
    forward = Vec3(direction)
    if forward.lengthSquared() < 1e-16:
        forward = Vec3(0, 1, 0)
    forward.normalize()
    right = Vec3(previous[0]) if previous else Vec3(1, 0, 0)
    right -= forward * right.dot(forward)
    if right.lengthSquared() < 1e-12:
        right = forward.cross(Vec3(0, 1, 0) if abs(forward.y) < .9 else Vec3(0, 0, 1))
    right.normalize()
    return right, forward, right.cross(forward)


def transform(v, axes):
    return axes[0] * v[0] + axes[1] * v[1] + axes[2] * v[2]


@dataclass
class Element:
    emitter: Mapping
    identity: tuple
    birth: float
    lifetime: float
    initial_size: float
    origin: Vec3
    velocity: Vec3
    axes: tuple
    color: tuple
    phase: float
    position: Vec3
    lifetime_stops: tuple = ()
    spatial_stops: tuple = ()
    trail_stops: tuple = ()
    age: float = 0
    visible: bool = True
    points: list = field(default_factory=list)
    last_sample: float = 0
    last_position: Vec3 | None = None
    node: NodePath | None = None
    trail_node: NodePath | None = None
    trail_topology: tuple | None = None

    @property
    def size(self):
        return max(0, self.initial_size + self.emitter.get("growth", 0) * self.age)

    def tint(self, spatial=None, age=None):
        e = self.emitter
        age = self.age if age is None else age
        g = interpolate_gradient(self.lifetime_stops, age / self.lifetime)
        s = interpolate_gradient(self.spatial_stops, spatial) if spatial is not None else (1,1,1,1)
        fade = 1.
        if e.get("fade_in", 0):
            fade *= min(1, age / e["fade_in"])
        if e.get("fade_out", 0):
            fade *= min(1, max(0, (self.lifetime - age) / e["fade_out"]))
        shimmer = e.get("shimmer", {})
        brightness = e.get("brightness", 1) * (1 + shimmer.get("amplitude", 0) * math.sin(
            math.tau * shimmer.get("frequency", 0) * age + self.phase))
        return tuple(self.color[i] * g[i] * s[i] * (brightness if i < 3 else fade) for i in range(4))


class Shot:
    def __init__(self, definition, seed, position, direction, speed, key=None, axes=None):
        self.definition = definition
        self.seed = seed
        self.key = key
        self.position = Vec3(position)
        self.direction = Vec3(direction)
        self.speed = speed
        self.axes = frame(direction, axes) if axes is not None else frame(direction)
        self.age = 0.
        self.ended = False
        self.elements: list[Element] = []
        self.next_events = {e["id"]: 0 for e in definition["emitters"]}


class ShootingSimulation:
    """Deterministic schedule with bounded lossy catch-up and independent RNG streams."""
    def __init__(self):
        self.shots: list[Shot] = []
        self.dropped_births = 0
        self.dropped_segments = 0
        self._element_total = 0
        self._segment_total = 0

    @property
    def element_count(self):
        return self._element_total

    @property
    def segment_count(self):
        return self._segment_total

    def start(self, definition, seed, position, direction, speed, key=None, axes=None):
        if len(self.shots) >= MAX_INSTANCES:
            self.dropped_births += 1
            return None
        shot = Shot(definition, seed, position, direction, speed, key, axes)
        self.shots.append(shot)
        self.advance(shot, 0, position, direction, speed, axes=axes)
        return shot

    def end(self, shot):
        shot.ended = True
        for e in shot.elements:
            if e.emitter.get("end", "stop" if e.emitter["binding"] == "attached" else "drain") == "stop":
                e.visible = False

    def advance(self, shot, age, position, direction, speed, discontinuity=False, axes=None):
        age = max(shot.age, age)
        old_age, old_pos, old_axes, old_speed = shot.age, Vec3(shot.position), shot.axes, shot.speed
        shot.axes = frame(direction, axes) if axes is not None else frame(direction, old_axes)
        shot.position, shot.direction, shot.speed = Vec3(position), Vec3(direction), speed
        dt = age - old_age
        if not shot.ended:
            work_left = MAX_CATCHUP
            # Priority keeps attached cores before decorative emitters under saturation.
            for em in sorted(shot.definition["emitters"], key=lambda e: -e.get("priority", 0)):
                schedule = em["emission"]
                period = (schedule.get("interval") if schedule["mode"] == "interval" else
                          1 / schedule["rate"] if schedule["mode"] == "rate" else None)
                start = schedule.get("delay", 0) + (period if period and not schedule["immediate"] else 0)
                limit = min(age, shot.definition.get("header", {}).get("duration", math.inf),
                            schedule.get("delay", 0) + schedule.get("duration", math.inf))
                n = shot.next_events[em["id"]]
                last = (math.floor((limit - start + 1e-10) / period) if period else 0) if limit + 1e-10 >= start else -1
                if not period and n:
                    continue
                count = max(0, last - n + 1)
                # Advance identity even when work is dropped; never defer a burst.
                shot.next_events[em["id"]] = max(n, last + 1)
                allowed = min(count, work_left // schedule["count"])
                work_left -= allowed*schedule["count"]
                self.dropped_births += (count - allowed) * schedule["count"]
                for event in range(n, n + allowed):
                    born = start + (event * period if period else 0)
                    f = min(1, max(0, (born - old_age) / dt)) if dt else 1
                    birth_pos = shot.position if discontinuity else old_pos + (shot.position - old_pos) * f
                    birth_dir = old_axes[1] * (1-f) + shot.axes[1] * f
                    birth_right = old_axes[0] * (1-f) + shot.axes[0] * f if axes is not None else old_axes[0]
                    axes = frame(birth_dir, (birth_right,))
                    birth_speed = old_speed + (speed-old_speed)*f
                    for j in range(schedule["count"]):
                        if (sum(e.visible and e.emitter["id"] == em["id"] for e in shot.elements) >= em.get("limit", 64)
                                or len(shot.elements) >= MAX_INSTANCE or self.element_count >= MAX_ELEMENTS):
                            self.dropped_births += 1
                            continue
                        identity = (em["id"], event, j)
                        digest = hashlib.sha256(f"{shot.seed}:{identity!r}".encode()).digest()
                        rng = random.Random(int.from_bytes(digest[:16], "big"))
                        size, lifetime = sample(em["size"], rng), sample(em["lifetime"], rng)
                        factor = sample(em.get("speed_factor", 0), rng)
                        cosine = rng.uniform(math.cos(math.radians(em.get("cone_half_angle_degrees", 0))), 1)
                        azimuth = rng.uniform(0, math.tau)
                        sine = math.sqrt(max(0, 1-cosine*cosine))
                        local_velocity = Vec3(
                            sine*math.cos(azimuth), cosine, sine*math.sin(azimuth)
                        ) * (birth_speed*factor)
                        velocity = (
                            Vec3(0) if em["binding"] == "attached"
                            else local_velocity if em["bind_to_source"]
                            else transform(local_velocity, axes)
                        )
                        palette = em.get("palette")
                        color = rgba(em["color"])
                        if palette:
                            selected = rng.choices(palette, [c["weight"] for c in palette])[0]
                            color = tuple(a*b for a,b in zip(color, rgba(selected)))
                        phase = rng.uniform(0, math.tau) if em.get("shimmer", {}).get("random_phase") else 0
                        origin = birth_pos + transform(em.get("offset", (0,0,0)), axes)
                        e = Element(
                            em, identity, born, lifetime, size, origin, velocity, axes,
                            color, phase, Vec3(origin),
                            prepare_gradient(em.get("lifetime_gradient")),
                            prepare_gradient(em.get("spatial_gradient")),
                            prepare_gradient(em.get("trail", {}).get("spatial_gradient")),
                        )
                        e.last_sample = born
                        if "trail" in em:
                            e.points.append((born, Vec3(origin), False))
                        shot.elements.append(e)
                        self._element_total+=1
        available_segments = max(0,MAX_SEGMENTS-self.segment_count)
        for e in tuple(shot.elements):
            previous_segments=max(0,len(e.points)-1)
            added_segments=0
            was_visible = e.visible
            new_age = max(0, age - e.birth)
            end_age = min(new_age, e.lifetime)
            if e.emitter.get("growth", 0) < 0:
                end_age = min(end_age, e.initial_size / -e.emitter["growth"])
            end_time = e.birth + end_age
            previous = Vec3(e.position)
            if e.emitter["binding"] == "attached":
                e.position = (
                    shot.position + transform(e.emitter.get("offset", (0,0,0)), shot.axes)
                    if e.emitter["bind_to_source"] else e.origin
                )
            elif e.emitter["bind_to_source"]:
                local_position = Vec3(e.emitter.get("offset", (0,0,0))) + e.velocity * end_age
                e.position = shot.position + transform(local_position, shot.axes)
            else:
                e.position = e.origin + e.velocity * end_age
            t = e.emitter.get("trail")
            if t and was_visible:
                distance = (e.position - previous).length()
                broken = discontinuity or distance > t.get("break_distance", 1000)
                if broken:
                    if available_segments:
                        e.points.append((end_time, Vec3(e.position), True))
                        available_segments-=1
                        added_segments+=1
                    else:
                        # Clearing history prevents connecting across a dropped break.
                        e.points.clear()
                        e.points.append((end_time, Vec3(e.position), True))
                        self.dropped_segments+=1
                    e.last_sample = end_time
                elif distance > 1e-9:
                    # Fixed elapsed sampling lattice; interpolate along actual visual motion.
                    travel_dt = max(1e-9, end_time-max(old_age,e.birth))
                    spacing = min(t["interval"], t["distance"] / max(1e-9, distance / travel_dt))
                    due = int((end_time-e.last_sample+1e-10) / spacing)
                    samples = min(due, t["segments"], 256)
                    for k in range(samples):
                        tm = e.last_sample + (k+1)*spacing
                        a = max(old_age, e.birth)
                        f = max(0, min(1, (tm-a)/max(1e-9,end_time-a)))
                        if available_segments <= 0:
                            self.dropped_segments += samples-k
                            break
                        e.points.append((tm, previous + (e.position-previous)*f, False))
                        available_segments-=1
                        added_segments+=1
                    if due:
                        e.last_sample += due*spacing
                e.last_position = Vec3(e.position)
            e.age = new_age
            e.visible = was_visible and new_age < e.lifetime and e.size > 0
            if t:
                e.points[:] = [p for p in e.points if age-p[0] < t["lifetime"]][-t["segments"]-1:]
                available_segments += previous_segments+added_segments-max(0,len(e.points)-1)
                self._segment_total+=max(0,len(e.points)-1)-previous_segments
            if not e.visible and len(e.points) < 2:
                self.release(e)
                shot.elements.remove(e)
                self._element_total-=1
        shot.age = age

    def release(self, e):
        for node in (e.node, e.trail_node):
            if node is not None:
                node.removeNode()

    def cleanup(self):
        for s in tuple(self.shots):
            self.discard(s)

    def discard(self, shot):
        """Force teardown, including retained trail counters, without a drain."""
        if shot not in self.shots:
            return
        for e in shot.elements:
            self.release(e)
            self._segment_total-=max(0,len(e.points)-1)
            self._element_total-=1
        shot.elements.clear()
        self.shots.remove(shot)


def mesh(name, vertices, triangles):
    data = GeomVertexData(name, GeomVertexFormat.getV3c4t2(), Geom.UH_dynamic)
    pos, col, uv = (GeomVertexWriter(data, n) for n in ("vertex", "color", "texcoord"))
    for p, c, t in vertices:
        pos.addData3(*p)
        col.addData4(*c)
        uv.addData2(*t)
    primitive = GeomTriangles(Geom.UH_dynamic)
    for tri in triangles:
        primitive.addVertices(*tri)
    geom = Geom(data)
    geom.addPrimitive(primitive)
    node = GeomNode(name)
    node.addGeom(geom)
    return node


class ShootingRenderer(ShootingSimulation):
    """Shared gameplay/preview renderer. Bounded nodes and cached unit geometry."""
    def __init__(self, parent, texture_provider, project_root, srgb_framebuffer=False):
        super().__init__()
        self.parent = parent
        self.texture_provider = texture_provider
        self.project_root = Path(project_root)
        self.geometry = {}
        self.resources = {}
        self.pool = []
        self.encode_output = 0. if srgb_framebuffer else 1.
        self.shader = Shader.make(Shader.SL_GLSL,_VERTEX_SHADER,_FRAGMENT_SHADER)
        image=PNMImage(1,1,4)
        image.fill(1)
        image.alphaFill(1)
        self.white=Texture("shooting-white")
        self.white.load(image)

    def release(self, e):
        for node in (e.node,e.trail_node):
            if node is not None:
                node.hide()
                node.clearTexture()
                node.clearAttrib(ColorBlendAttrib)
                node.clearBillboard()
                node.setColorScale(1,1,1,1)
                node.setPosHprScale(0,0,0,0,0,0,1,1,1)
                node.node().removeAllGeoms()
                if len(self.pool)<128:
                    self.pool.append(node)
                else:
                    node.removeNode()
        e.node=e.trail_node=None

    def _node(self, geometry, name):
        if self.pool:
            node=self.pool.pop()
            node.setName(name)
            node.node().addGeom(geometry.modifyGeom(0))
            node.show()
            return node
        # Share Geoms, not the GeomNode: each element needs an independent path/state.
        node=self.parent.attachNewNode(geometry.makeCopy())
        node.setName(name)
        return node

    def _state(self, node, blend="alpha"):
        node.setLightOff(1)
        node.setDepthWrite(False)
        node.setTransparency(TransparencyAttrib.M_alpha)
        node.setTwoSided(True)
        node.setShader(self.shader)
        node.setShaderInput("encode_output",self.encode_output)
        node.setTexture(self.white,1)
        if blend == "additive":
            node.setAttrib(ColorBlendAttrib.make(ColorBlendAttrib.M_add, ColorBlendAttrib.O_incoming_alpha, ColorBlendAttrib.O_one))

    def _geometry(self, e):
        em = e.emitter
        ring_ratio = min(.5, em.get("width",0)/max(1e-9,e.size if em.get("constant_width") else e.initial_size))
        key = (em["shape"], ring_ratio if em["shape"] == "ring" else 0, em.get("plane", "XZ"),
               repr(em.get("spatial_gradient")))
        cacheable = em["shape"] != "ring" or not em.get("constant_width") and not isinstance(em["size"],(list,tuple))
        if cacheable and key in self.geometry:
            return self.geometry[key]
        vertices, triangles = [], []
        spatial = em.get("spatial_gradient")
        def vertex(x, z, u, v):
            axis = spatial["axis"] if spatial else ""
            coord = u if axis == "horizontal" else v if axis == "vertical" else min(1, math.hypot(x,z)*2)
            c = gradient(spatial, coord) if spatial else (1,1,1,1)
            p = (x, 0, z)
            if em["shape"] == "ring":
                plane = em["plane"]
                p = (x, z, 0) if plane == "XY" else (0,x,z) if plane == "YZ" else p
            vertices.append((p,c,(u,v)))
        if em["shape"] == "ring":
            ratio = ring_ratio
            for i in range(65):
                angle = math.tau*i/64
                for r in (.5, .5-ratio):
                    x,z = math.cos(angle)*r, math.sin(angle)*r
                    vertex(x,z,x+.5,z+.5)
            for i in range(64):
                a=i*2
                triangles.extend(((a,a+1,a+2),(a+1,a+3,a+2)))
        else:
            # Grid preserves ordered spatial/radial color modulation on sprites/lines.
            n=24
            for j in range(n+1):
                for i in range(n+1):
                    vertex(i/n-.5,j/n-.5,i/n,j/n)
            for j in range(n):
                for i in range(n):
                    a=j*(n+1)+i
                    triangles.extend(((a,a+1,a+n+1),(a+1,a+n+2,a+n+1)))
        node = mesh("shooting-"+em["shape"],vertices,triangles)
        if cacheable:
            if len(self.geometry)>=128:
                self.geometry.clear()
            self.geometry[key] = node
        return node

    def render(self, camera=None):
        if self.shader.getErrorFlag():
            raise RuntimeError("VFX1 shooting shader failed: a working GLSL 1.30 renderer is required")
        for shot in tuple(self.shots):
            for e in shot.elements:
                em=e.emitter
                if e.node is None:
                    e.node=self._node(self._geometry(e),"shooting-"+em["shape"])
                    self._state(e.node,em.get("blend","alpha"))
                    if em.get("texture"):
                        path = str((self.project_root/em["texture"]).resolve())
                        texture=self.resources.get(path)
                        if texture is None:
                            texture=TexturePool.loadTexture(Filename.fromOsSpecific(path))
                            if texture is None:
                                raise RuntimeError(f"{em['id']}.texture: cannot decode {path}")
                            if len(self.resources)>=128:
                                TexturePool.releaseTexture(self.resources.pop(next(iter(self.resources))))
                            self.resources[path]=texture
                        e.node.setTexture(texture,1)
                    elif em["shape"] in {"sphere","smoke"}:
                        e.node.setTexture(self.texture_provider("orb"),1)
                node=e.node
                node.show() if e.visible else node.hide()
                node.setPos(e.position)
                axes=shot.axes if em["orientation"] == "projectile" else frame(e.velocity,e.axes) if em["orientation"] == "velocity" and e.velocity.lengthSquared() else e.axes
                if em["orientation"] == "velocity" and em["binding"] == "attached":
                    axes=shot.axes if em["bind_to_source"] else e.axes
                elif em["orientation"] == "velocity" and em["bind_to_source"]:
                    axes=frame(transform(e.velocity,shot.axes),shot.axes) if e.velocity.lengthSquared() else shot.axes
                if em["orientation"] == "camera":
                    node.setBillboardPointEye()
                    node.setHpr(0,0,0)
                else:
                    node.lookAt(e.position+axes[1],axes[2])
                rotation=em.get("rotation",0)+em.get("angular_velocity",0)*e.age
                axis=Vec3(0,0,1) if em.get("plane")=="XY" else Vec3(1,0,0) if em.get("plane")=="YZ" else Vec3(0,1,0)
                spin=Quat()
                spin.setFromAxisAngle(rotation,axis)
                node.setQuat(node.getQuat()*spin)
                if em["shape"] == "ring" and em.get("constant_width"):
                    node.node().removeAllGeoms()
                    node.node().addGeom(self._geometry(e).modifyGeom(0))
                size=e.size
                width=em.get("width",e.initial_size)
                width=width if em.get("constant_width") else width*size/e.initial_size
                node.setScale(size, size, size)
                if em["shape"] == "horizontal_line":
                    node.setScale(size,1,width)
                elif em["shape"] == "vertical_line":
                    node.setScale(width,1,size)
                node.setColorScale(*e.tint())
                self._trail(e,shot.age,camera)
            if shot.ended and not shot.elements:
                self.shots.remove(shot)

    def _trail(self,e,now,camera):
        t=e.emitter.get("trail")
        if not t or len(e.points)<2:
            if e.trail_node is not None:
                e.trail_node.hide()
            return
        vertices=[]
        gradient_data=t.get("spatial_gradient")
        trail_color=rgba(t["color"])
        width_gradient=gradient_data and gradient_data["axis"]=="trail_width"
        # Subdivide ribbon width at every authored stop: parallel rainbow bands.
        widths=[s["at"] for s in gradient_data["stops"]] if width_gradient else [0,1]
        total=0
        distances=[0.]
        for a,b in zip(e.points,e.points[1:]):
            total+=(b[1]-a[1]).length()
            distances.append(total)
        for i,(tm,p,broken) in enumerate(e.points):
            delta=e.points[min(i+1,len(e.points)-1)][1]-e.points[max(0,i-1)][1]
            view=(camera.getPos(self.parent)-p) if camera is not None else Vec3(0,-1,0)
            side=delta.cross(view)
            if side.lengthSquared()<1e-12:
                side=Vec3(1,0,0)
            side.normalize()
            remaining=max(0,1-(now-tm)/t["lifetime"])
            point_color=e.tint(age=tm-e.birth)
            if not width_gradient:
                coord=distances[i]/max(1e-9,total) if gradient_data else 0
                spatial=interpolate_gradient(e.trail_stops,coord)
            for w in widths:
                p2=p+side*((w-.5)*t["width"]*remaining**t["width_falloff"])
                spatial=interpolate_gradient(e.trail_stops,w) if width_gradient else spatial
                c=tuple(a*b*d for a,b,d in zip(trail_color,spatial,point_color))
                c=c[:3]+(c[3]*remaining**t["opacity_falloff"],)
                vertices.append((tuple(p2),c,(w,0)))
        topology=(len(e.points),tuple(widths),tuple(point[2] for point in e.points))
        if e.trail_node is None:
            triangles=[]
            for i in range(1,len(e.points)):
                if not e.points[i][2]:
                    for j in range(len(widths)-1):
                        a=(i-1)*len(widths)+j
                        b=i*len(widths)+j
                        triangles.extend(((a,b,a+1),(a+1,b,b+1)))
            geometry=mesh("shooting-trail",vertices,triangles)
            e.trail_node=self._node(geometry,"shooting-trail")
            e.trail_topology=topology
        else:
            geom_node=e.trail_node.node()
            geom=geom_node.modifyGeom(0)
            data=geom.modifyVertexData()
            data.setNumRows(len(vertices))
            pos,col,uv=(GeomVertexWriter(data,name) for name in ("vertex","color","texcoord"))
            for writer in (pos,col,uv):
                writer.setRow(0)
            for point,color_value,texcoord in vertices:
                pos.setData3(*point)
                col.setData4(*color_value)
                uv.setData2(*texcoord)
            if topology != e.trail_topology:
                primitive=geom.modifyPrimitive(0)
                primitive.clearVertices()
                for i in range(1,len(e.points)):
                    if not e.points[i][2]:
                        for j in range(len(widths)-1):
                            a=(i-1)*len(widths)+j
                            b=i*len(widths)+j
                            primitive.addVertices(a,b,a+1)
                            primitive.addVertices(a+1,b,b+1)
                primitive.closePrimitive()
                e.trail_topology=topology
            e.trail_node.show()
        self._state(e.trail_node,e.emitter.get("blend","alpha"))

    def cleanup(self):
        super().cleanup()
        for node in self.pool:
            node.removeNode()
        self.pool.clear()
        self.geometry.clear()
        for texture in self.resources.values():
            TexturePool.releaseTexture(texture)
        self.resources.clear()
