"""Renderer-independent highway movement for any compatible flight actor."""

from __future__ import annotations

import itertools
import math
from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import dataclass, field

from panda3d.core import LQuaternionf, Vec3

from game.flight import FlightState
from game.highway_geometry import RouteSample

CONVERGENCE_SECONDS = 3.0
OVERSPEED_DECELERATION_SECONDS = 3.0


@dataclass(frozen=True)
class HighwayGate:
    instance_id: str
    distance: float
    maximum_hull: float


@dataclass(frozen=True)
class HighwayRoute:
    instance_id: str
    samples: tuple[RouteSample, ...]
    gates: tuple[HighwayGate, ...]
    capture_radius: float
    max_speed: float
    acceleration: float
    access_allowed: bool = True

    @property
    def length(self) -> float:
        return self.samples[-1].distance


@dataclass(frozen=True)
class RouteProjection:
    position: Vec3
    tangent: Vec3
    up: Vec3
    distance: float
    distance_from_route: float


@dataclass
class HighwayTraversalState:
    route_id: str | None = None
    distance: float = 0.0
    convergence_elapsed: float = 0.0
    entry_orientation: LQuaternionf | None = None
    lateral_offset: Vec3 = field(default_factory=Vec3)
    lateral_velocity: Vec3 = field(default_factory=Vec3)
    entry_speed: float = 0.0
    current_speed: float = 0.0
    speed_elapsed: float = 0.0
    blocked_gate_id: str | None = None
    blocked_gate_index: int | None = None
    exit_tangent: Vec3 | None = None
    exit_speed: float = 0.0
    exit_speed_limit: float = 0.0
    exit_elapsed: float = 0.0


class HighwayTraversalController:
    """Advance one actor along authorized route instances without choosing a route."""

    def __init__(self) -> None:
        self.state = HighwayTraversalState()
        self._gate_hulls: Mapping[str, tuple[float, float]] = {}

    @property
    def traversing(self) -> bool:
        return self.state.route_id is not None

    def update(
        self,
        flight: FlightState,
        routes: tuple[HighwayRoute, ...],
        dt: float,
        *,
        mouse_look_active: bool,
        active_speed_limit: float,
        ship_collision_radius: float,
        gate_hulls: Mapping[str, tuple[float, float]],
        emergency_stop_seconds: float = 1.0,
    ) -> None:
        elapsed = max(0.0, float(dt))
        was_traversing = self.traversing
        self._gate_hulls = gate_hulls
        route_by_id = {route.instance_id: route for route in routes}
        if self.state.route_id is not None:
            route = route_by_id.get(self.state.route_id)
            if route is None:
                self._clear_route()
            elif mouse_look_active:
                projection = project_route(route.samples, self.state.distance)
                self._start_exit(flight, projection.tangent, active_speed_limit)
            else:
                blocked_gate = self._first_blocked_gate(route, gate_hulls)
                if blocked_gate is not None:
                    self._eject(
                        flight, route, blocked_gate, ship_collision_radius,
                        active_speed_limit,
                    )
                else:
                    self._advance_route(
                        flight, route, elapsed, emergency_stop_seconds
                    )
                    return

        if not mouse_look_active and self._try_enter(
            flight, routes, gate_hulls
        ):
            return
        if self.state.exit_tangent is not None:
            self._advance_exit(
                flight,
                elapsed,
                active_speed_limit,
                emergency_stop_seconds,
                integrate_position=was_traversing,
            )

    def _try_enter(
        self,
        flight: FlightState,
        routes: tuple[HighwayRoute, ...],
        gate_hulls: Mapping[str, tuple[float, float]],
    ) -> bool:
        candidates = []
        for route in routes:
            if not route.access_allowed:
                continue
            projection = project_route(route.samples, flight.position)
            if projection.distance_from_route <= route.capture_radius:
                candidates.append((projection.distance_from_route, route.instance_id, route, projection))
        for _offset, _route_id, route, projection in sorted(candidates):
            ship_forward = flight.orientation.xform(Vec3(0, 1, 0))
            if ship_forward.lengthSquared() <= 1e-12:
                continue
            ship_forward.normalize()
            if ship_forward.dot(projection.tangent) + 1e-6 < math.cos(math.radians(45.0)):
                continue
            if not self._reentry_allowed(route, projection, gate_hulls):
                continue
            tangent = projection.tangent
            velocity = Vec3(flight.velocity)
            tangential_speed = velocity.dot(tangent)
            lateral_velocity = velocity - tangent * tangential_speed
            lateral_offset = flight.position - projection.position
            lateral_offset -= tangent * lateral_offset.dot(tangent)
            right = tangent.cross(projection.up)
            right.normalize()
            lateral_velocity = Vec3(
                lateral_velocity.dot(right), 0.0, lateral_velocity.dot(projection.up)
            )
            lateral_offset = Vec3(
                lateral_offset.dot(right), 0.0, lateral_offset.dot(projection.up)
            )
            self.state.route_id = route.instance_id
            self.state.distance = projection.distance
            self.state.convergence_elapsed = 0.0
            self.state.entry_orientation = LQuaternionf(flight.orientation)
            self.state.lateral_offset = lateral_offset
            self.state.lateral_velocity = lateral_velocity
            self.state.entry_speed = tangential_speed
            self.state.current_speed = tangential_speed
            self.state.speed_elapsed = 0.0
            self.state.exit_tangent = None
            self.state.exit_elapsed = 0.0
            self.state.exit_speed = 0.0
            if self.state.blocked_gate_id is not None:
                self.state.blocked_gate_id = None
                self.state.blocked_gate_index = None
            flight.velocity = velocity
            flight.forward_speed = tangential_speed
            flight.strafe_velocity = Vec3(0, 0, 0)
            flight.displacement = Vec3(0, 0, 0)
            return True
        return False

    def _reentry_allowed(
        self,
        route: HighwayRoute,
        projection: RouteProjection,
        gate_hulls: Mapping[str, tuple[float, float]],
    ) -> bool:
        blocked_index = self.state.blocked_gate_index
        if blocked_index is None:
            blocked_before_projection = [
                index for index, gate in enumerate(route.gates)
                if gate.distance <= projection.distance
                and not _gate_is_full(gate_hulls.get(gate.instance_id))
            ]
            if not blocked_before_projection:
                return True
            blocked_index = blocked_before_projection[-1]
        blocked_gate = route.gates[blocked_index]
        if _gate_is_full(gate_hulls.get(blocked_gate.instance_id)) and (
            abs(projection.distance - blocked_gate.distance) <= route.capture_radius
        ):
            return True
        for gate in route.gates[blocked_index + 1:]:
            if not _gate_is_full(gate_hulls.get(gate.instance_id)):
                continue
            return gate.distance <= projection.distance <= gate.distance + route.capture_radius
        return False

    def _first_blocked_gate(
        self,
        route: HighwayRoute,
        gate_hulls: Mapping[str, tuple[float, float]],
    ) -> HighwayGate | None:
        return next((
            gate for gate in route.gates
            if gate.distance >= self.state.distance - 1e-6
            and not _gate_is_full(gate_hulls.get(gate.instance_id))
        ), None)

    def _advance_route(
        self,
        flight: FlightState,
        route: HighwayRoute,
        dt: float,
        emergency_stop_seconds: float,
    ) -> None:
        old_position = Vec3(flight.position)
        self.state.convergence_elapsed = min(
            CONVERGENCE_SECONDS, self.state.convergence_elapsed + dt
        )
        self.state.speed_elapsed += dt
        speed = _route_speed(self.state, route)
        self.state.current_speed = speed
        previous_distance = self.state.distance
        next_distance = self.state.distance + speed * dt
        if next_distance >= route.length:
            self.state.distance = route.length
            projection = project_route(route.samples, route.length)
            flight.position = projection.position
            flight.orientation = _orientation_from_frame(projection.tangent, projection.up)
            self._start_exit(flight, projection.tangent, flight.speed_limit)
            travel_time = (
                0.0 if speed <= 1e-9
                else (route.length - previous_distance) / speed
            )
            self._advance_exit(
                flight,
                max(0.0, dt - travel_time),
                flight.speed_limit,
                emergency_stop_seconds,
                integrate_position=True,
            )
            return
        self.state.distance = next_distance
        projection = project_route(route.samples, self.state.distance)
        offset, lateral_velocity = _converging_lateral(self.state)
        right = projection.tangent.cross(projection.up)
        right.normalize()
        flight.position = projection.position + right * offset.x + projection.up * offset.z
        flight.velocity = projection.tangent * speed + right * lateral_velocity.x + projection.up * lateral_velocity.z
        flight.forward_speed = speed
        flight.strafe_velocity = Vec3(0, 0, 0)
        flight.displacement = flight.position - old_position
        if self.state.entry_orientation is not None:
            target = _orientation_from_frame(projection.tangent, projection.up)
            blend = self.state.convergence_elapsed / CONVERGENCE_SECONDS
            flight.orientation = _slerp(self.state.entry_orientation, target, blend)
            if blend >= 1.0:
                flight.orientation = target

    def _eject(
        self,
        flight: FlightState,
        route: HighwayRoute,
        blocked_gate: HighwayGate,
        ship_collision_radius: float,
        active_speed_limit: float,
    ) -> None:
        blocked_index = route.gates.index(blocked_gate)
        safe_gates = [
            gate for gate in route.gates[:blocked_index]
            if _gate_is_full(self._gate_hulls.get(gate.instance_id))
        ]
        if safe_gates:
            safe_gate = safe_gates[-1]
            next_gate = route.gates[route.gates.index(safe_gate) + 1]
            offset = min(ship_collision_radius, (next_gate.distance - safe_gate.distance) * 0.5)
            ejection_distance = safe_gate.distance + offset
            projection = project_route(route.samples, ejection_distance)
        else:
            start_projection = project_route(route.samples, 0.0)
            projection = RouteProjection(
                start_projection.position - start_projection.tangent * ship_collision_radius,
                start_projection.tangent,
                start_projection.up,
                start_projection.distance,
                start_projection.distance_from_route,
            )
        self.state.blocked_gate_id = blocked_gate.instance_id
        self.state.blocked_gate_index = blocked_index
        speed = _route_speed(self.state, route)
        self._clear_route()
        flight.position = projection.position
        flight.orientation = _orientation_from_frame(projection.tangent, projection.up)
        flight.forward_speed = speed
        flight.strafe_velocity = Vec3(0, 0, 0)
        flight.velocity = projection.tangent * speed
        self._start_exit(flight, projection.tangent, active_speed_limit)

    def _start_exit(self, flight: FlightState, tangent: Vec3, speed_limit: float) -> None:
        speed = max(0.0, flight.forward_speed)
        if self.state.route_id is not None:
            speed = max(0.0, self.state.current_speed)
        self.state.route_id = None
        self.state.exit_tangent = Vec3(tangent)
        self.state.exit_tangent.normalize()
        self.state.exit_speed = speed
        self.state.exit_speed_limit = max(0.0, speed_limit)
        self.state.exit_elapsed = 0.0
        flight.velocity = self.state.exit_tangent * speed
        flight.forward_speed = speed
        flight.strafe_velocity = Vec3(0, 0, 0)

    def _advance_exit(
        self,
        flight: FlightState,
        dt: float,
        active_speed_limit: float,
        emergency_stop_seconds: float,
        *,
        integrate_position: bool,
    ) -> None:
        tangent = self.state.exit_tangent
        if tangent is None:
            return
        old_position = Vec3(flight.position)
        self.state.exit_speed_limit = max(0.0, active_speed_limit)
        current_speed = flight.velocity.length()
        if self.state.exit_speed <= self.state.exit_speed_limit or current_speed <= self.state.exit_speed_limit:
            if integrate_position:
                flight.position += flight.velocity * dt
                flight.displacement = flight.velocity * dt
            self.state.exit_tangent = None
            return
        elapsed_before = self.state.exit_elapsed
        self.state.exit_elapsed += dt
        braking_seconds = max(1e-6, emergency_stop_seconds)
        deceleration = self.state.exit_speed / braking_seconds
        target_speed = max(
            self.state.exit_speed_limit,
            self.state.exit_speed - deceleration * self.state.exit_elapsed,
        )
        if current_speed > target_speed:
            flight.velocity *= target_speed / current_speed
            local_velocity = flight.orientation.conjugate().xform(flight.velocity)
            flight.forward_speed = local_velocity.y
            flight.strafe_velocity = Vec3(local_velocity.x, 0.0, local_velocity.z)
        if integrate_position:
            speed_before = max(
                self.state.exit_speed_limit,
                self.state.exit_speed - deceleration * elapsed_before,
            )
            average_speed = (speed_before + target_speed) * 0.5
            flight.position = old_position + tangent * average_speed * dt
            flight.displacement = flight.position - old_position
        elif dt > 0.0:
            corrected_displacement = flight.velocity * dt
            flight.position += corrected_displacement - flight.displacement
            flight.displacement = corrected_displacement
        if flight.velocity.length() <= self.state.exit_speed_limit + 1e-6:
            self.state.exit_tangent = None

    def _clear_route(self) -> None:
        self.state.route_id = None
        self.state.entry_orientation = None
        self.state.convergence_elapsed = 0.0
        self.state.speed_elapsed = 0.0


def project_route(
    samples: tuple[RouteSample, ...],
    point_or_distance: Vec3 | float,
) -> RouteProjection:
    if not samples:
        raise ValueError("Cannot project onto an empty route")
    if isinstance(point_or_distance, (int, float)):
        distance = float(point_or_distance)
        if distance < samples[0].distance:
            first = samples[0]
            offset = distance - first.distance
            return RouteProjection(
                Vec3(*first.position) + Vec3(*first.tangent) * offset,
                Vec3(*first.tangent),
                Vec3(*first.up),
                distance,
                0.0,
            )
        if distance > samples[-1].distance:
            last = samples[-1]
            offset = distance - last.distance
            return RouteProjection(
                Vec3(*last.position) + Vec3(*last.tangent) * offset,
                Vec3(*last.tangent),
                Vec3(*last.up),
                distance,
                0.0,
            )
        distances = [item.distance for item in samples]
        index = max(0, min(len(samples) - 2, bisect_right(distances, distance) - 1))
        left, right = samples[index], samples[index + 1]
        span = right.distance - left.distance
        fraction = 0.0 if span <= 1e-12 else (distance - left.distance) / span
        return _interpolate_projection(left, right, fraction, distance, 0.0)

    point = Vec3(point_or_distance)
    nearest: RouteProjection | None = None
    for left, right in itertools.pairwise(samples):
        start, end = Vec3(*left.position), Vec3(*right.position)
        segment = end - start
        fraction = 0.0 if segment.lengthSquared() <= 1e-12 else max(
            0.0, min(1.0, (point - start).dot(segment) / segment.lengthSquared())
        )
        projected = start + segment * fraction
        route_distance = left.distance + (right.distance - left.distance) * fraction
        candidate = _interpolate_projection(
            left, right, fraction, route_distance, (point - projected).length()
        )
        if nearest is None or candidate.distance_from_route < nearest.distance_from_route:
            nearest = candidate
    first = samples[0]
    first_position = Vec3(*first.position)
    first_tangent = Vec3(*first.tangent)
    first_offset = (point - first_position).dot(first_tangent)
    if first_offset < 0.0:
        projected = first_position + first_tangent * first_offset
        candidate = RouteProjection(
            projected, first_tangent, Vec3(*first.up),
            first.distance + first_offset, (point - projected).length(),
        )
        if nearest is None or candidate.distance_from_route < nearest.distance_from_route:
            nearest = candidate
    last = samples[-1]
    last_position = Vec3(*last.position)
    last_tangent = Vec3(*last.tangent)
    last_offset = (point - last_position).dot(last_tangent)
    if last_offset > 0.0:
        projected = last_position + last_tangent * last_offset
        candidate = RouteProjection(
            projected, last_tangent, Vec3(*last.up),
            last.distance + last_offset, (point - projected).length(),
        )
        if nearest is None or candidate.distance_from_route < nearest.distance_from_route:
            nearest = candidate
    return nearest or RouteProjection(
        Vec3(*samples[0].position), Vec3(*samples[0].tangent), Vec3(*samples[0].up),
        samples[0].distance, (point - Vec3(*samples[0].position)).length(),
    )


def _interpolate_projection(
    left: RouteSample,
    right: RouteSample,
    fraction: float,
    distance: float,
    distance_from_route: float,
) -> RouteProjection:
    position = Vec3(*left.position) + (Vec3(*right.position) - Vec3(*left.position)) * fraction
    tangent = Vec3(*left.tangent) + (Vec3(*right.tangent) - Vec3(*left.tangent)) * fraction
    tangent.normalize()
    up = Vec3(*left.up) + (Vec3(*right.up) - Vec3(*left.up)) * fraction
    up -= tangent * up.dot(tangent)
    if up.lengthSquared() <= 1e-12:
        up = Vec3(*left.up)
        up -= tangent * up.dot(tangent)
    up.normalize()
    return RouteProjection(position, tangent, up, distance, distance_from_route)


def _route_speed(state: HighwayTraversalState, route: HighwayRoute) -> float:
    if state.entry_speed > route.max_speed:
        fraction = min(1.0, state.speed_elapsed / OVERSPEED_DECELERATION_SECONDS)
        return state.entry_speed + (route.max_speed - state.entry_speed) * fraction
    return min(route.max_speed, state.entry_speed + route.acceleration * state.speed_elapsed)


def _converging_lateral(state: HighwayTraversalState) -> tuple[Vec3, Vec3]:
    elapsed = state.convergence_elapsed
    duration = CONVERGENCE_SECONDS
    offset = Vec3(0, 0, 0)
    velocity = Vec3(0, 0, 0)
    for axis in range(3):
        start = state.lateral_offset[axis]
        start_velocity = state.lateral_velocity[axis]
        a = 2.0 * start / duration**3 + start_velocity / duration**2
        b = -3.0 * start / duration**2 - 2.0 * start_velocity / duration
        offset[axis] = start + start_velocity * elapsed + b * elapsed**2 + a * elapsed**3
        velocity[axis] = start_velocity + 2.0 * b * elapsed + 3.0 * a * elapsed**2
    if elapsed >= duration:
        return Vec3(0, 0, 0), Vec3(0, 0, 0)
    return offset, velocity


def _gate_is_full(status: tuple[float, float] | None) -> bool:
    return status is not None and status[0] >= status[1] - 1e-6


def _orientation_from_frame(tangent: Vec3, up: Vec3) -> LQuaternionf:
    forward = Vec3(tangent)
    forward.normalize()
    corrected_up = Vec3(up) - forward * Vec3(up).dot(forward)
    corrected_up.normalize()
    right = forward.cross(corrected_up)
    right.normalize()
    corrected_up = right.cross(forward)
    matrix = (
        (right.x, forward.x, corrected_up.x),
        (right.y, forward.y, corrected_up.y),
        (right.z, forward.z, corrected_up.z),
    )
    trace = matrix[0][0] + matrix[1][1] + matrix[2][2]
    if trace > 0.0:
        scale = math.sqrt(trace + 1.0) * 2.0
        values = (0.25 * scale,
                  (matrix[2][1] - matrix[1][2]) / scale,
                  (matrix[0][2] - matrix[2][0]) / scale,
                  (matrix[1][0] - matrix[0][1]) / scale)
    else:
        index = max(range(3), key=lambda item: matrix[item][item])
        if index == 0:
            scale = math.sqrt(1.0 + matrix[0][0] - matrix[1][1] - matrix[2][2]) * 2.0
            values = ((matrix[2][1] - matrix[1][2]) / scale, 0.25 * scale,
                      (matrix[0][1] + matrix[1][0]) / scale,
                      (matrix[0][2] + matrix[2][0]) / scale)
        elif index == 1:
            scale = math.sqrt(1.0 + matrix[1][1] - matrix[0][0] - matrix[2][2]) * 2.0
            values = ((matrix[0][2] - matrix[2][0]) / scale,
                      (matrix[0][1] + matrix[1][0]) / scale, 0.25 * scale,
                      (matrix[1][2] + matrix[2][1]) / scale)
        else:
            scale = math.sqrt(1.0 + matrix[2][2] - matrix[0][0] - matrix[1][1]) * 2.0
            values = ((matrix[1][0] - matrix[0][1]) / scale,
                      (matrix[0][2] + matrix[2][0]) / scale,
                      (matrix[1][2] + matrix[2][1]) / scale, 0.25 * scale)
    result = LQuaternionf(*values)
    result.normalize()
    return result


def _slerp(start: LQuaternionf, end: LQuaternionf, fraction: float) -> LQuaternionf:
    t = max(0.0, min(1.0, fraction))
    first = LQuaternionf(start)
    second = LQuaternionf(end)
    dot = first.dot(second)
    if dot < 0.0:
        second = LQuaternionf(-second.getR(), -second.getI(), -second.getJ(), -second.getK())
        dot = -dot
    if dot > 0.9995:
        result = LQuaternionf(
            first.getR() + (second.getR() - first.getR()) * t,
            first.getI() + (second.getI() - first.getI()) * t,
            first.getJ() + (second.getJ() - first.getJ()) * t,
            first.getK() + (second.getK() - first.getK()) * t,
        )
    else:
        angle = math.acos(max(-1.0, min(1.0, dot)))
        sine = math.sin(angle)
        left = math.sin((1.0 - t) * angle) / sine
        right = math.sin(t * angle) / sine
        result = LQuaternionf(
            first.getR() * left + second.getR() * right,
            first.getI() * left + second.getI() * right,
            first.getJ() * left + second.getJ() * right,
            first.getK() * left + second.getK() * right,
        )
    result.normalize()
    return result
