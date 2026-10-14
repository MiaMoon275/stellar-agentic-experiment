"""Toggleable read-only DirectGUI overlay for live flight diagnostics."""

from __future__ import annotations

import math

from direct.gui.DirectGui import DirectFrame, DirectLabel
from panda3d.core import NodePath, TextNode, TransparencyAttrib, Vec2, Vec3

from game.flight import FlightConfig, FlightState


def format_flight_debug(
    state: FlightState,
    config: FlightConfig,
    frame_dt: float,
    acceleration: Vec3,
    held_keys: set[str],
    mouse_held: bool,
    joystick: Vec2,
    ship_name: str,
) -> str:
    """Format authoritative flight state and active ship tuning for display."""
    speed_limit = max(0.0, state.speed_limit)
    target_speed = speed_limit * state.speed_input_percent / 100.0
    actual_speed = state.velocity.length()
    active_acceleration = config.normal_acceleration + (
        config.travel_acceleration - config.normal_acceleration
    ) * state.travel_blend
    active_deceleration = config.normal_deceleration + (
        config.travel_deceleration - config.normal_deceleration
    ) * state.travel_blend
    forward = state.orientation.xform(Vec3(0, 1, 0))
    pitch = math.degrees(math.asin(max(-1.0, min(1.0, forward.z))))
    if state.travel_requested:
        travel_status = "ACTIVE" if state.travel_blend >= 0.999 else "ENTERING"
    elif state.travel_blend > 0.001:
        travel_status = "EXITING"
    else:
        travel_status = "OFF"

    if state.emergency_braking_deceleration is None:
        brake_status = "idle"
        stop_remaining = "-"
    else:
        brake_status = f"{state.emergency_braking_deceleration:.1f} m/s^2"
        stop_remaining = f"{actual_speed / state.emergency_braking_deceleration:.2f} s"

    controls = sorted(held_keys)
    if mouse_held:
        controls.append("MOUSE1")
    control_text = ",".join(controls) if controls else "none"
    normalized_joystick = joystick / max(config.joystick_radius_aspect2d, 1e-6)
    fps = 1.0 / frame_dt if frame_dt > 1e-6 else 0.0
    position = state.position
    velocity = state.velocity

    return "\n".join(
        (
            "FLIGHT DEBUG  [F11]",
            f"SHIP      {ship_name}",
            f"FRAME     {fps:5.1f} fps | {frame_dt * 1000.0:5.1f} ms",
            f"SPEED IN  {state.speed_input_percent:5.1f}% | target {target_speed:7.2f} m/s",
            f"SPEED NOW {actual_speed:7.2f} m/s | forward {state.forward_speed:7.2f} m/s",
            f"VELOCITY  world {velocity.x:7.2f}, {velocity.y:7.2f}, {velocity.z:7.2f} m/s",
            f"RCS       local X {state.strafe_velocity.x:7.2f} | Z {state.strafe_velocity.z:7.2f} m/s",
            f"ACCEL     world {acceleration.x:7.2f}, {acceleration.y:7.2f}, {acceleration.z:7.2f} | {acceleration.length():.2f} m/s^2",
            f"POSITION  {position.x:7.2f}, {position.y:7.2f}, {position.z:7.2f} m",
            f"LIMIT     normal {config.maximum_normal_speed:.1f} | travel {config.maximum_travel_speed:.1f} m/s",
            f"TRAVEL    {travel_status:8s} | request {state.travel_requested} | blend {state.travel_blend * 100:5.1f}%",
            f"BRAKE     {brake_status:14s} | remaining {stop_remaining}",
            f"PROFILE   accel {config.normal_acceleration:.1f}/{config.travel_acceleration:.1f} m/s^2",
            f"PROFILE   decel {config.normal_deceleration:.1f}/{config.travel_deceleration:.1f} m/s^2",
            f"ACTIVE    accel {active_acceleration:.1f} | decel {active_deceleration:.1f} m/s^2",
            f"PROFILE   stop {config.emergency_stop_seconds:.2f} s | RCS max {config.maximum_strafe_speed:.1f} m/s",
            f"PROFILE   RCS accel {config.strafe_acceleration:.1f} m/s^2 | damping {config.strafe_damping:.2f}",
            f"ATTITUDE  heading {state.heading_degrees:7.2f} | pitch {pitch:7.2f} | bank input {state.bank_degrees:6.2f} deg",
            f"ROTATION  roll rate {state.roll_rate_degrees_per_second:7.2f}/{config.maximum_roll_degrees_per_second:.1f} deg/s",
            f"ORIENT Q  {state.orientation.getR():.3f}, {state.orientation.getI():.3f}, {state.orientation.getJ():.3f}, {state.orientation.getK():.3f}",
            f"AUTOLEVEL enabled {state.horizon_recovery_enabled} | recovering {state.horizon_recovery_active}",
            f"MOUSE     held {mouse_held} | stick {normalized_joystick.x:+.2f}, {normalized_joystick.y:+.2f}",
            f"INPUT     {control_text}",
        )
    )


class FlightDebugOverlay:
    """Read-only DirectGUI debug panel positioned at the top-left of the view."""

    def __init__(self, parent: NodePath) -> None:
        self._visible = False
        self._refresh_elapsed = 1.0
        self._frame = DirectFrame(
            parent=parent,
            frameColor=(0.015, 0.025, 0.04, 0.8),
            frameSize=(0.0, 1.48, -1.72, 0.0),
            relief=1,
            borderWidth=(0.008, 0.008),
        )
        self._frame.setTransparency(TransparencyAttrib.M_alpha)
        self._label = DirectLabel(
            parent=self._frame,
            text="",
            text_align=TextNode.ALeft,
            text_scale=0.027,
            text_fg=(0.82, 0.91, 0.94, 1.0),
            frameColor=(0.0, 0.0, 0.0, 0.0),
            pos=(0.035, 0.0, -0.045),
            textMayChange=True,
        )
        self._frame.hide()
        self.layout(1.6)

    @property
    def visible(self) -> bool:
        return self._visible

    def toggle(self) -> None:
        self._visible = not self._visible
        if self._visible:
            self._frame.show()
        else:
            self._frame.hide()

    def layout(self, aspect_ratio: float) -> None:
        self._frame.setPos(-max(0.8, aspect_ratio) + 0.035, 0.0, 0.96)

    def update(
        self,
        state: FlightState,
        config: FlightConfig,
        frame_dt: float,
        acceleration: Vec3,
        held_keys: set[str],
        mouse_held: bool,
        joystick: Vec2,
        ship_name: str,
    ) -> None:
        if not self._visible:
            return
        self._refresh_elapsed += max(frame_dt, 0.0)
        if self._refresh_elapsed < 1.0:
            return
        self._refresh_elapsed %= 1.0
        self._label["text"] = format_flight_debug(
            state,
            config,
            frame_dt,
            acceleration,
            held_keys,
            mouse_held,
            joystick,
            ship_name,
        )
