"""Deterministic, renderer-independent highway route curves and orientation frames."""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

Vector3 = tuple[float, float, float]


@dataclass(frozen=True)
class RouteGate:
    position: Vector3
    rotation_degrees: tuple[float, float, float]


@dataclass(frozen=True)
class RouteSample:
    position: Vector3
    tangent: Vector3
    up: Vector3
    distance: float


def build_route(
    gates: tuple[RouteGate, ...] | list[RouteGate],
    samples_per_segment: int = 64,
    *,
    gate_straight_length: float = 0.0,
    curve_strength: float = 1.0,
    additional_arcs: int = 0,
) -> tuple[RouteSample, ...]:
    """Sample an open route with straight gate corridors and transported frames."""
    if len(gates) < 2:
        raise ValueError("A highway route requires at least two gates")
    if type(samples_per_segment) is not int or samples_per_segment < 2:
        raise ValueError("samples_per_segment must be an integer of at least two")
    if not math.isfinite(gate_straight_length) or gate_straight_length < 0.0:
        raise ValueError("gate_straight_length must be finite and nonnegative")
    if not math.isfinite(curve_strength) or curve_strength <= 0.0:
        raise ValueError("curve_strength must be finite and positive")
    if type(additional_arcs) is not int or additional_arcs < 0:
        raise ValueError("additional_arcs must be a nonnegative integer")
    if any(_distance(left.position, right.position) <= 0.0 for left, right in itertools.pairwise(gates)):
        raise ValueError("Consecutive highway gate centers must differ")
    centers = [gate.position for gate in gates]
    tangents = [_gate_forward(gate.rotation_degrees) for gate in gates]
    first_start = _sub(centers[0], _scale(tangents[0], gate_straight_length))
    raw: list[tuple[Vector3, Vector3, float]] = [(first_start, tangents[0], 0.0)]

    def append_straight(start: Vector3, end: Vector3, tangent: Vector3, route_t: float) -> None:
        if _distance(start, end) <= 1e-12:
            return
        for step in range(1, samples_per_segment + 1):
            fraction = step / samples_per_segment
            position = _add(start, _scale(_sub(end, start), fraction))
            raw.append((position, tangent, route_t))

    current = first_start
    for index, (center, tangent) in enumerate(zip(centers, tangents)):
        gate_exit = _add(center, _scale(tangent, gate_straight_length))
        append_straight(current, center, tangent, float(index))
        append_straight(center, gate_exit, tangent, float(index))
        current = gate_exit
        if index + 1 < len(gates):
            next_entry = _sub(centers[index + 1], _scale(tangents[index + 1], gate_straight_length))
            raw.extend(_curve_segment_samples(
                current, next_entry, tangent, tangents[index + 1], index,
                samples_per_segment, curve_strength, additional_arcs,
            ))
            current = next_entry

    frame_ups: list[Vector3] = []
    previous_tangent: Vector3 | None = None
    frame_up: Vector3 | None = None
    for position, tangent, route_t in raw:
        if previous_tangent is None:
            reference = (0.0, 0.0, 1.0)
            if abs(_dot(reference, tangent)) > 0.95:
                reference = (1.0, 0.0, 0.0)
            frame_up = _normalize(_sub(reference, _scale(tangent, _dot(reference, tangent))))
        else:
            frame_up = _transport_up(previous_tangent, tangent, frame_up)
        frame_ups.append(frame_up)
        previous_tangent = tangent

    gate_twists = []
    for gate_index, gate in enumerate(gates):
        sample_index = next(index for index, item in enumerate(raw) if abs(item[2] - gate_index) <= 1e-12)
        tangent = raw[sample_index][1]
        base_up = frame_ups[sample_index]
        authored_up = transform_local_point((0.0, 0.0, 1.0), (0.0, 0.0, 0.0), gate.rotation_degrees)
        authored_up = _normalize(_sub(authored_up, _scale(tangent, _dot(authored_up, tangent))))
        sine = _dot(tangent, _cross(base_up, authored_up))
        cosine = max(-1.0, min(1.0, _dot(base_up, authored_up)))
        gate_twists.append(math.atan2(sine, cosine))
    gate_twists = _unwrap_radians(gate_twists)

    samples: list[RouteSample] = []
    distance = 0.0
    previous_position: Vector3 | None = None
    for index, (position, tangent, route_t) in enumerate(raw):
        if previous_position is not None:
            distance += _distance(previous_position, position)
        segment = min(int(route_t), len(gates) - 2)
        blend = route_t - segment
        twist = gate_twists[segment] + (gate_twists[segment + 1] - gate_twists[segment]) * _smoothstep(blend)
        up = _rotate_about_axis(frame_ups[index], tangent, twist)
        samples.append(RouteSample(position, tangent, _normalize(up), distance))
        previous_position = position
    return tuple(samples)


def _curve_segment_samples(
    start: Vector3,
    end: Vector3,
    start_tangent: Vector3,
    end_tangent: Vector3,
    segment: int,
    samples_per_segment: int,
    curve_strength: float,
    additional_arcs: int,
) -> list[tuple[Vector3, Vector3, float]]:
    chord = _sub(end, start)
    chord_length = _length(chord)
    if chord_length <= 1e-12:
        if _dot(start_tangent, end_tangent) > 1.0 - 1e-9:
            return []
        raise ValueError("Straight gate corridors leave no room for a tangent-continuous curve")
    chord_direction = _scale(chord, 1.0 / chord_length)
    if (
        curve_strength == 1.0
        and additional_arcs == 0
        and _dot(start_tangent, end_tangent) < -0.999999
        and abs(_dot(chord_direction, start_tangent)) < 1e-6
    ):
        return [
            (point, tangent, segment + fraction)
            for point, tangent, fraction in _semicircle_samples(start, end, start_tangent, samples_per_segment)
        ][1:]

    handle_length = chord_length * curve_strength
    start_handle = _scale(start_tangent, handle_length)
    end_handle = _scale(end_tangent, handle_length)
    lateral = _curve_lateral(chord_direction, start_tangent, end_tangent)
    sample_count = samples_per_segment * (additional_arcs + 1)
    result = []
    amplitude = chord_length * 0.5 * curve_strength
    for step in range(1, sample_count + 1):
        t = step / sample_count
        position, derivative = _hermite(start, end, start_handle, end_handle, t)
        if additional_arcs:
            angle = 2.0 * math.pi * additional_arcs * t
            envelope = math.sin(math.pi * t) ** 2
            envelope_derivative = math.pi * math.sin(2.0 * math.pi * t)
            offset = envelope * math.sin(angle)
            offset_derivative = envelope_derivative * math.sin(angle) + envelope * math.cos(angle) * (2.0 * math.pi * additional_arcs)
            position = _add(position, _scale(lateral, amplitude * offset))
            derivative = _add(derivative, _scale(lateral, amplitude * offset_derivative))
        if _length(derivative) <= 1e-12:
            derivative = chord
        result.append((position, _normalize(derivative), segment + t))
    return result


def _curve_lateral(chord_direction: Vector3, start_tangent: Vector3, end_tangent: Vector3) -> Vector3:
    for tangent in (start_tangent, end_tangent):
        projected = _sub(tangent, _scale(chord_direction, _dot(tangent, chord_direction)))
        if _length(projected) > 1e-9:
            return _normalize(projected)
    reference = (0.0, 0.0, 1.0)
    projected = _sub(reference, _scale(chord_direction, _dot(reference, chord_direction)))
    if _length(projected) <= 1e-9:
        reference = (1.0, 0.0, 0.0)
        projected = _sub(reference, _scale(chord_direction, _dot(reference, chord_direction)))
    return _normalize(projected)


def gate_forward(rotation_degrees: tuple[float, float, float]) -> Vector3:
    """Return the map-space direction of local +Y for heading/pitch/roll degrees."""
    return _gate_forward(rotation_degrees)


def transform_local_point(
    point: Vector3,
    position: Vector3,
    rotation_degrees: tuple[float, float, float],
) -> Vector3:
    """Transform a local model-space point using the route's heading/pitch/roll convention."""
    heading, pitch, roll = map(math.radians, rotation_degrees)
    cosine, sine = math.cos(roll), math.sin(roll)
    x, y, z = point
    x, z = cosine * x + sine * z, -sine * x + cosine * z
    cosine, sine = math.cos(pitch), math.sin(pitch)
    y, z = cosine * y - sine * z, sine * y + cosine * z
    cosine, sine = math.cos(heading), math.sin(heading)
    x, y = cosine * x - sine * y, sine * x + cosine * y
    return (position[0] + x, position[1] + y, position[2] + z)


def _hermite(p0: Vector3, p1: Vector3, m0: Vector3, m1: Vector3, t: float) -> tuple[Vector3, Vector3]:
    t2, t3 = t * t, t * t * t
    h00, h10, h01, h11 = 2 * t3 - 3 * t2 + 1, t3 - 2 * t2 + t, -2 * t3 + 3 * t2, t3 - t2
    dh00, dh10, dh01, dh11 = 6 * t2 - 6 * t, 3 * t2 - 4 * t + 1, -6 * t2 + 6 * t, 3 * t2 - 2 * t
    position = _add(_add(_scale(p0, h00), _scale(m0, h10)), _add(_scale(p1, h01), _scale(m1, h11)))
    derivative = _add(_add(_scale(p0, dh00), _scale(m0, dh10)), _add(_scale(p1, dh01), _scale(m1, dh11)))
    return position, derivative


def _semicircle_samples(start: Vector3, end: Vector3, start_tangent: Vector3, count: int):
    _sub(end, start)
    center = _scale(_add(start, end), 0.5)
    start_radius = _sub(start, center)
    normal = _normalize(_cross(start_radius, start_tangent))
    points = []
    for index in range(count + 1):
        fraction = index / count
        angle = math.pi * fraction
        radial = _rotate_about_axis(start_radius, normal, angle)
        tangent = _normalize(_cross(normal, radial))
        position = start if index == 0 else end if index == count else _add(center, radial)
        points.append((position, tangent, fraction))
    return points


def _gate_forward(rotation: tuple[float, float, float]) -> Vector3:
    heading, pitch, _roll = map(math.radians, rotation)
    # Z-up; heading rotates +Y around +Z, then pitch rotates around local X.
    forward = (-math.sin(heading) * math.cos(pitch), math.cos(heading) * math.cos(pitch), math.sin(pitch))
    return _normalize(forward)


def _transport_up(old_tangent: Vector3, new_tangent: Vector3, old_up: Vector3 | None) -> Vector3:
    assert old_up is not None
    axis = _cross(old_tangent, new_tangent)
    sine = _length(axis)
    cosine = max(-1.0, min(1.0, _dot(old_tangent, new_tangent)))
    if sine <= 1e-12:
        transported = old_up
    else:
        transported = _rotate_about_axis(old_up, _scale(axis, 1.0 / sine), math.atan2(sine, cosine))
    projected = _sub(transported, _scale(new_tangent, _dot(transported, new_tangent)))
    if _length(projected) <= 1e-12:
        fallback = (1.0, 0.0, 0.0) if abs(new_tangent[0]) < 0.9 else (0.0, 0.0, 1.0)
        projected = _sub(fallback, _scale(new_tangent, _dot(fallback, new_tangent)))
    return _normalize(projected)


def _unwrap_radians(values: list[float]) -> list[float]:
    result = [values[0]]
    for value in values[1:]:
        previous = result[-1]
        delta = (value - previous + math.pi) % (2.0 * math.pi) - math.pi
        result.append(previous + delta)
    return result


def _rotate_about_axis(vector: Vector3, axis: Vector3, angle: float) -> Vector3:
    cosine, sine = math.cos(angle), math.sin(angle)
    return _add(_add(_scale(vector, cosine), _scale(_cross(axis, vector), sine)), _scale(axis, _dot(axis, vector) * (1.0 - cosine)))


def _smoothstep(value: float) -> float:
    return value * value * (3.0 - 2.0 * value)


def _add(a: Vector3, b: Vector3) -> Vector3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a: Vector3, b: Vector3) -> Vector3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _scale(a: Vector3, value: float) -> Vector3:
    return (a[0] * value, a[1] * value, a[2] * value)


def _dot(a: Vector3, b: Vector3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vector3, b: Vector3) -> Vector3:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _length(value: Vector3) -> float:
    return math.sqrt(_dot(value, value))


def _normalize(value: Vector3) -> Vector3:
    length = _length(value)
    if length == 0.0 or not math.isfinite(length):
        raise ValueError("Cannot normalize a zero or non-finite vector")
    return _scale(value, 1.0 / length)


def _distance(a: Vector3, b: Vector3) -> float:
    return _length(_sub(a, b))
