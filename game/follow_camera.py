"""Read-only smoothed follow camera for normal, travel, and idle flight."""

from __future__ import annotations

import math

from panda3d.core import Lens, NodePath, Vec3

from game.flight import FlightState


class FollowCamera:
    """Follow ship pose without writing to or advancing the ship state."""

    def __init__(
        self,
        camera: NodePath,
        lens: Lens,
        recovery_seconds: float = 0.8,
    ) -> None:
        self.camera = camera
        self.lens = lens
        self._position: Vec3 | None = None
        self._look_point: Vec3 | None = None
        self._transition_seconds = 0.2
        self._recovery_seconds = max(0.0, recovery_seconds)

    def reset(self, state: FlightState) -> None:
        """Place the camera at the correct initial pose without a startup glide."""
        self._position, self._look_point = self._desired_pose(state)
        self.camera.setPos(self._position)
        self.camera.lookAt(self._look_point, self._ship_up(state))
        self.lens.setFov(65.0 + 13.0 * state.travel_blend)

    def update(self, state: FlightState, dt: float) -> None:
        """Smoothly follow the current ship state; never mutate flight values."""
        desired_position, desired_look_point = self._desired_pose(state)
        if self._position is None or self._look_point is None:
            self.reset(state)
            return

        transition_seconds = (
            self._recovery_seconds
            if state.horizon_recovery_active and self._recovery_seconds > 0.0
            else self._transition_seconds
        )
        blend = 1.0 - math.exp(-max(0.0, dt) / transition_seconds)
        self._position += (desired_position - self._position) * blend
        self._look_point += (desired_look_point - self._look_point) * blend
        self.camera.setPos(self._position)
        self.camera.lookAt(self._look_point, self._ship_up(state))
        self.lens.setFov(65.0 + 13.0 * state.travel_blend)

    @staticmethod
    def _ship_up(state: FlightState) -> Vec3:
        up = state.orientation.xform(Vec3(0, 0, 1))
        up.normalize()
        return up

    @staticmethod
    def _desired_pose(state: FlightState) -> tuple[Vec3, Vec3]:
        distance = 20.0 + 6.0 * state.travel_blend
        position = state.position + state.orientation.xform(Vec3(0, -distance, 6.0))
        look_point = state.position + state.orientation.xform(Vec3(0, 5.0, 3.0))
        return position, look_point
