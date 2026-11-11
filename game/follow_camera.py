"""Read-only smoothed follow camera for normal, travel, and idle flight."""

from __future__ import annotations

import math

from panda3d.core import Lens, LQuaternionf, NodePath, Vec3

from game.flight import FlightState


class FollowCamera:
    """Follow ship pose without writing to or advancing the ship state."""

    def __init__(
        self,
        camera: NodePath,
        lens: Lens,
    ) -> None:
        self.camera = camera
        self.lens = lens
        self._follow_orientation: LQuaternionf | None = None
        self._follow_distance: float | None = None
        self._transition_seconds = 0.2
        self._distance_transition_seconds = 0.35

    def reset(self, state: FlightState) -> None:
        """Place the camera at the correct initial pose without a startup glide."""
        self._follow_orientation = LQuaternionf(state.orientation)
        self._follow_distance = self._desired_distance(state)
        position_offset, look_offset = self._desired_offsets(
            state,
            self._follow_orientation,
            self._follow_distance,
        )
        self.camera.setPos(state.position + position_offset)
        self.camera.lookAt(
            state.position + look_offset,
            self._ship_up(self._follow_orientation),
        )
        self.lens.setFov(65.0 + 13.0 * state.travel_blend)

    def update(self, state: FlightState, dt: float) -> None:
        """Smoothly follow the current ship state; never mutate flight values."""
        if self._follow_orientation is None or self._follow_distance is None:
            self.reset(state)
            return

        blend = 1.0 - math.exp(-max(0.0, dt) / self._transition_seconds)
        self._follow_orientation = _interpolate_orientation(
            self._follow_orientation,
            state.orientation,
            blend,
        )
        distance_blend = 1.0 - math.exp(
            -max(0.0, dt) / self._distance_transition_seconds
        )
        desired_distance = self._desired_distance(state)
        self._follow_distance += (desired_distance - self._follow_distance) * distance_blend
        position_offset, look_offset = self._desired_offsets(
            state,
            self._follow_orientation,
            self._follow_distance,
        )
        self.camera.setPos(state.position + position_offset)
        self.camera.lookAt(
            state.position + look_offset,
            self._ship_up(self._follow_orientation),
        )
        self.lens.setFov(65.0 + 13.0 * state.travel_blend)

    @staticmethod
    def _ship_up(orientation: LQuaternionf) -> Vec3:
        up = orientation.xform(Vec3(0, 0, 1))
        up.normalize()
        return up

    @staticmethod
    def _desired_offsets(
        state: FlightState,
        orientation: LQuaternionf,
        distance: float | None = None,
    ) -> tuple[Vec3, Vec3]:
        if distance is None:
            distance = FollowCamera._desired_distance(state)
        position_offset = orientation.xform(Vec3(0, -distance, 6.0))
        look_offset = orientation.xform(Vec3(0, 5.0, 3.0))
        return position_offset, look_offset

    @staticmethod
    def _desired_distance(state: FlightState) -> float:
        speed_limit = max(1.0, state.speed_limit)
        speed_fraction = max(0.0, min(1.0, state.velocity.length() / speed_limit))
        return 20.0 + 6.0 * state.travel_blend + 8.0 * speed_fraction


def _interpolate_orientation(
    current: LQuaternionf,
    target: LQuaternionf,
    blend: float,
) -> LQuaternionf:
    """Interpolate along the shortest quaternion arc by a normalized time blend."""
    target = LQuaternionf(target)
    if current.dot(target) < 0.0:
        target = LQuaternionf(
            -target.getR(),
            -target.getI(),
            -target.getJ(),
            -target.getK(),
        )
    delta = target * current.conjugate()
    axis = Vec3(delta.getI(), delta.getJ(), delta.getK())
    axis_length = axis.length()
    if axis_length < 1e-7:
        return target
    angle = math.degrees(2.0 * math.atan2(axis_length, delta.getR()))
    axis /= axis_length
    step = LQuaternionf()
    step.setFromAxisAngle(angle * blend, axis)
    result = step * current
    result.normalize()
    return result
