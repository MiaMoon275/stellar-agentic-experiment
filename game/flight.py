"""Deterministic arcade flight state and movement integration."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from panda3d.core import LQuaternionf, Vec2, Vec3


@dataclass(frozen=True)
class FlightConfig:
    """Central tuning values for propulsion, rotation, and travel transitions."""

    wheel_step_percent: float = 5.0
    maximum_normal_speed: float = 80.0
    maximum_travel_speed: float = 320.0
    normal_acceleration: float = 40.0
    travel_acceleration: float = 80.0
    normal_deceleration: float = 80.0
    travel_deceleration: float = 320.0
    emergency_stop_seconds: float = 1.0
    strafe_acceleration: float = 40.0
    maximum_strafe_speed: float = 30.0
    strafe_damping: float = 0.90
    maximum_mouse_rotation_degrees_per_second: float = 120.0
    mouse_response_exponent: float = 1.3
    maximum_roll_degrees_per_second: float = 90.0
    roll_response_seconds: float = 0.12
    maximum_bank_degrees: float = 18.0
    bank_response_seconds: float = 0.12
    attitude_recovery_seconds: float = 1.0
    joystick_radius_aspect2d: float = 0.3
    travel_transition_seconds: float = 0.35


@dataclass
class FlightState:
    """Authoritative translational, rotational, propulsion, and travel state."""

    position: Vec3 = field(default_factory=Vec3)
    velocity: Vec3 = field(default_factory=Vec3)
    strafe_velocity: Vec3 = field(default_factory=Vec3)
    forward_speed: float = 0.0
    displacement: Vec3 = field(default_factory=Vec3)
    orientation: LQuaternionf = field(default_factory=LQuaternionf)
    speed_input_percent: float = 0.0
    travel_requested: bool = False
    travel_blend: float = 0.0
    speed_limit: float = 80.0
    roll_rate_degrees_per_second: float = 0.0
    emergency_braking_deceleration: float | None = None
    bank_degrees: float = 0.0
    heading_degrees: float = 0.0
    horizon_recovery_enabled: bool = True
    mouse_was_held: bool = False
    horizon_recovery_active: bool = False
    last_collision_id: str | None = None
    last_boundary_contact: str | None = None

    @property
    def travel_active(self) -> bool:
        return self.travel_requested

@dataclass(frozen=True)
class FlightInput:
    """One frame of normalized device state, independent of Panda event polling."""

    up: bool = False
    down: bool = False
    left: bool = False
    right: bool = False
    roll_left: bool = False
    roll_right: bool = False
    mouse_held: bool = False
    joystick_x: float = 0.0
    joystick_y: float = 0.0


def move_virtual_joystick(
    joystick_x: float,
    joystick_y: float,
    mouse_delta_x_pixels: float,
    mouse_delta_y_pixels: float,
    window_height: int,
    maximum_radius: float,
) -> tuple[float, float]:
    """Accumulate mouse motion in aspect2d units and clamp it to a circular gate."""
    if window_height <= 0 or maximum_radius <= 0.0:
        return 0.0, 0.0
    units_per_pixel = 2.0 / window_height
    joystick_x += mouse_delta_x_pixels * units_per_pixel
    joystick_y -= mouse_delta_y_pixels * units_per_pixel
    distance = math.hypot(joystick_x, joystick_y)
    if distance > maximum_radius:
        scale = maximum_radius / distance
        joystick_x *= scale
        joystick_y *= scale
    return joystick_x, joystick_y


def ease_joystick_to_center(joystick: Vec2, dt: float, recovery_seconds: float) -> Vec2:
    """Decay a released virtual-stick position using the attitude recovery timing."""
    if recovery_seconds <= 0.0:
        return Vec2(0, 0)
    blend = 1.0 - math.exp(-max(0.0, dt) / recovery_seconds)
    result = joystick * (1.0 - blend)
    if result.lengthSquared() < 1e-6:
        return Vec2(0, 0)
    return result


def adjust_speed_input(state: FlightState, direction: int, config: FlightConfig) -> None:
    """Adjust the user's persistent forward-speed target by one wheel step."""
    state.speed_input_percent = max(
        0.0,
        min(100.0, state.speed_input_percent + direction * config.wheel_step_percent),
    )
    if state.speed_input_percent == 0.0:
        emergency_stop(state, config)
    else:
        state.emergency_braking_deceleration = None


def emergency_stop(state: FlightState, config: FlightConfig) -> None:
    """Zero the user's speed target and smoothly brake all current translation."""
    state.speed_input_percent = 0.0
    state.travel_requested = False
    if state.emergency_braking_deceleration is not None:
        return
    local_velocity = Vec3(
        state.strafe_velocity.x,
        state.forward_speed,
        state.strafe_velocity.z,
    )
    current_speed = local_velocity.length()
    if current_speed <= 1e-6:
        state.forward_speed = 0.0
        state.strafe_velocity = Vec3(0, 0, 0)
        state.emergency_braking_deceleration = None
        return
    state.emergency_braking_deceleration = current_speed / max(
        config.emergency_stop_seconds,
        1e-6,
    )


def toggle_travel_drive(state: FlightState) -> None:
    """Toggle travel mode only when propulsion is nonzero."""
    if state.travel_requested:
        state.travel_requested = False
    elif state.speed_input_percent > 0.0:
        state.travel_requested = True


def toggle_horizon_recovery(state: FlightState) -> None:
    """Toggle automatic pitch/roll recovery without changing the ship attitude."""
    state.horizon_recovery_enabled = not state.horizon_recovery_enabled
    if not state.horizon_recovery_enabled:
        state.horizon_recovery_active = False


def update_flight(
    state: FlightState,
    controls: FlightInput,
    dt: float,
    config: FlightConfig,
) -> None:
    """Update ship orientation and translation for one bounded time step."""
    dt = max(0.0, min(dt, 0.1))
    if controls.mouse_held:
        state.horizon_recovery_active = False
    elif state.mouse_was_held and state.horizon_recovery_enabled:
        state.horizon_recovery_active = True
    state.mouse_was_held = controls.mouse_held

    target_blend = 1.0 if state.travel_requested and state.speed_input_percent > 0 else 0.0
    if config.travel_transition_seconds > 0.0 and dt > 0.0:
        blend_step = 1.0 - math.exp(-dt / config.travel_transition_seconds)
        state.travel_blend += (target_blend - state.travel_blend) * blend_step
    else:
        state.travel_blend = target_blend

    joystick_x = _shape_mouse_axis(
        max(-1.0, min(1.0, controls.joystick_x / config.joystick_radius_aspect2d)),
        config.mouse_response_exponent,
    )
    joystick_y = _shape_mouse_axis(
        max(-1.0, min(1.0, controls.joystick_y / config.joystick_radius_aspect2d)),
        config.mouse_response_exponent,
    )
    yaw_degrees = -joystick_x * config.maximum_mouse_rotation_degrees_per_second * dt
    pitch_degrees = joystick_y * config.maximum_mouse_rotation_degrees_per_second * dt
    previous_bank = state.bank_degrees
    bank_target = max(
        -config.maximum_bank_degrees,
        min(
            config.maximum_bank_degrees,
            joystick_x * config.maximum_bank_degrees,
        ),
    )
    if config.bank_response_seconds > 0.0 and dt > 0.0:
        bank_blend = 1.0 - math.exp(-dt / config.bank_response_seconds)
        next_bank = state.bank_degrees + (bank_target - state.bank_degrees) * bank_blend
    else:
        next_bank = bank_target
    state.bank_degrees = next_bank

    roll_axis = int(controls.roll_right) - int(controls.roll_left)
    target_roll_rate = roll_axis * config.maximum_roll_degrees_per_second
    if config.roll_response_seconds > 0.0 and dt > 0.0:
        roll_blend = 1.0 - math.exp(-dt / config.roll_response_seconds)
        state.roll_rate_degrees_per_second += (
            target_roll_rate - state.roll_rate_degrees_per_second
        ) * roll_blend
    else:
        state.roll_rate_degrees_per_second = target_roll_rate
    roll_degrees = state.roll_rate_degrees_per_second * dt
    _rotate_local(state, yaw_degrees, Vec3.up())
    _rotate_local(state, pitch_degrees, Vec3.right())
    manual_roll_active = roll_axis != 0 or abs(state.roll_rate_degrees_per_second) > 0.5
    if manual_roll_active:
        _rotate_local(state, roll_degrees, Vec3(0, 1, 0))
    _rotate_local(state, state.bank_degrees - previous_bank, Vec3(0, 1, 0))
    if state.horizon_recovery_active and not controls.mouse_held and not manual_roll_active:
        _recover_horizon(state, dt, config)
    if not state.horizon_recovery_active:
        _update_heading_from_orientation(state)

    maximum_speed = config.maximum_normal_speed + (
        config.maximum_travel_speed - config.maximum_normal_speed
    ) * state.travel_blend
    state.speed_limit = maximum_speed
    strafe_input = Vec3(
        int(controls.right) - int(controls.left),
        0.0,
        int(controls.up) - int(controls.down),
    )
    if state.emergency_braking_deceleration is None:
        if strafe_input.lengthSquared() > 1.0:
            strafe_input.normalize()
        state.strafe_velocity = Vec3(
            _update_strafe_axis(state.strafe_velocity.x, strafe_input.x, dt, config),
            0.0,
            _update_strafe_axis(state.strafe_velocity.z, strafe_input.z, dt, config),
        )
        if state.strafe_velocity.length() > config.maximum_strafe_speed:
            state.strafe_velocity.normalize()
            state.strafe_velocity *= config.maximum_strafe_speed

    maximum_acceleration = config.normal_acceleration + (
        config.travel_acceleration - config.normal_acceleration
    ) * state.travel_blend
    maximum_deceleration = config.normal_deceleration + (
        config.travel_deceleration - config.normal_deceleration
    ) * state.travel_blend
    target_forward_speed = maximum_speed * state.speed_input_percent / 100.0
    if state.emergency_braking_deceleration is not None:
        local_velocity = Vec3(
            state.strafe_velocity.x,
            state.forward_speed,
            state.strafe_velocity.z,
        )
        current_speed = local_velocity.length()
        next_speed = max(0.0, current_speed - state.emergency_braking_deceleration * dt)
        if next_speed == 0.0 or current_speed <= 1e-6:
            local_velocity = Vec3(0, 0, 0)
            state.emergency_braking_deceleration = None
        else:
            local_velocity *= next_speed / current_speed
        state.forward_speed = local_velocity.y
        state.strafe_velocity = Vec3(local_velocity.x, 0.0, local_velocity.z)
    else:
        forward_delta = target_forward_speed - state.forward_speed
        maximum_forward_delta = (
            maximum_acceleration if forward_delta >= 0.0 else maximum_deceleration
        ) * dt
        state.forward_speed += max(
            -maximum_forward_delta,
            min(maximum_forward_delta, forward_delta),
        )

    local_velocity = Vec3(
        state.strafe_velocity.x,
        state.forward_speed,
        state.strafe_velocity.z,
    )
    if (
        state.emergency_braking_deceleration is None
        and state.forward_speed <= maximum_speed
        and local_velocity.length() > maximum_speed
    ):
        local_velocity.normalize()
        local_velocity *= maximum_speed
    state.velocity = state.orientation.xform(local_velocity)
    state.displacement = local_velocity * dt
    state.position += state.orientation.xform(state.displacement)


def constrain_flight_motion(
    state: FlightState,
    previous_position: Vec3,
    ship_radius: float,
    obstacles: tuple[tuple[str, Vec3, float], ...],
    world_bounds: tuple[Vec3, Vec3],
) -> str | None:
    """Stop translation at swept sphere contacts or clamp the ship to world bounds."""
    state.last_collision_id = None
    state.last_boundary_contact = None
    start = Vec3(previous_position)
    end = Vec3(state.position)

    for object_id, center, radius in obstacles:
        combined_radius = ship_radius + radius
        segment = end - start
        segment_length_squared = segment.lengthSquared()
        if segment_length_squared == 0.0:
            closest = start
        else:
            amount = max(0.0, min(1.0, (Vec3(center) - start).dot(segment) / segment_length_squared))
            closest = start + segment * amount
        if (closest - center).lengthSquared() < combined_radius * combined_radius - 1e-5:
            state.position = start
            _stop_translation(state, Vec3(0, 0, 0))
            state.last_collision_id = object_id
            return object_id

    minimum, maximum = world_bounds
    bounded = Vec3(end)
    contacts: list[str] = []
    for axis, axis_name in enumerate(("x", "y", "z")):
        lower = minimum[axis] + ship_radius
        upper = maximum[axis] - ship_radius
        if bounded[axis] < lower:
            bounded[axis] = lower
            contacts.append(f"{axis_name}_min")
        elif bounded[axis] > upper:
            bounded[axis] = upper
            contacts.append(f"{axis_name}_max")

    if contacts:
        state.position = bounded
        _stop_translation(state, bounded - start)
        state.last_boundary_contact = ",".join(contacts)
        return "world_boundary"
    return None


def _stop_translation(state: FlightState, displacement: Vec3) -> None:
    state.velocity = Vec3(0, 0, 0)
    state.forward_speed = 0.0
    state.strafe_velocity = Vec3(0, 0, 0)
    state.displacement = Vec3(displacement)
    state.emergency_braking_deceleration = None


def _rotate_local(state: FlightState, angle_degrees: float, axis: Vec3) -> None:
    if angle_degrees == 0.0:
        return
    delta = LQuaternionf()
    delta.setFromAxisAngle(angle_degrees, axis)
    state.orientation = delta * state.orientation
    state.orientation.normalize()


def _shape_mouse_axis(value: float, exponent: float) -> float:
    """Soften small mouse-stick inputs while retaining full response at the edge."""
    return math.copysign(abs(value) ** max(1.0, exponent), value)


def _update_strafe_axis(
    current_speed: float,
    input_axis: float,
    dt: float,
    config: FlightConfig,
) -> float:
    if input_axis != 0.0:
        current_speed += input_axis * config.strafe_acceleration * dt
    else:
        damping = max(0.0, min(1.0, config.strafe_damping))
        current_speed *= damping ** (dt * 60.0)
    if abs(current_speed) < 0.01:
        return 0.0
    return current_speed


def _recover_horizon(state: FlightState, dt: float, config: FlightConfig) -> None:
    target = LQuaternionf()
    target.setFromAxisAngle(state.heading_degrees, Vec3.up())
    current = state.orientation
    dot = current.dot(target)
    if dot < 0.0:
        target = LQuaternionf(
            -target.getR(),
            -target.getI(),
            -target.getJ(),
            -target.getK(),
        )
        dot = -dot
    if dot >= 0.999999:
        state.orientation = target
        state.horizon_recovery_active = False
        return

    if config.attitude_recovery_seconds <= 0.0:
        blend = 1.0
    else:
        blend = 1.0 - math.exp(-dt / config.attitude_recovery_seconds)
    state.orientation = LQuaternionf(
        current.getR() + (target.getR() - current.getR()) * blend,
        current.getI() + (target.getI() - current.getI()) * blend,
        current.getJ() + (target.getJ() - current.getJ()) * blend,
        current.getK() + (target.getK() - current.getK()) * blend,
    )
    state.orientation.normalize()


def _update_heading_from_orientation(state: FlightState) -> None:
    forward = state.orientation.xform(Vec3(0, 1, 0))
    if forward.x * forward.x + forward.y * forward.y > 1e-4:
        state.heading_degrees = math.degrees(math.atan2(-forward.x, forward.y))
