import unittest

from panda3d.core import NodePath, PerspectiveLens, Vec3

from game.flight import (
    FlightConfig,
    FlightInput,
    FlightState,
    adjust_propulsion,
    move_virtual_joystick,
    toggle_travel_drive,
    update_flight,
)
from game.follow_camera import FollowCamera


class FlightStateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = FlightConfig()
        self.state = FlightState()

    def test_zero_propulsion_stops_translation_but_keeps_mouse_rotation(self) -> None:
        self.state.velocity = Vec3(12, -3, 2)
        update_flight(
            self.state,
            FlightInput(joystick_x=0.3),
            1 / 60,
            self.config,
        )
        self.assertEqual(self.state.velocity, Vec3(0, 0, 0))
        self.assertEqual(self.state.position, Vec3(0, 0, 0))
        self.assertNotEqual(self.state.orientation, type(self.state.orientation)())

    def test_strafing_diagonal_is_normalized_and_speed_limited(self) -> None:
        self.state.propulsion_percent = 100
        for _ in range(240):
            update_flight(
                self.state,
                FlightInput(up=True, right=True),
                1 / 60,
                self.config,
            )
        self.assertAlmostEqual(self.state.velocity.length(), 80.0, places=4)
        self.assertAlmostEqual(self.state.velocity.x, self.state.velocity.z, places=4)
        self.assertLessEqual(self.state.velocity.length(), self.config.maximum_normal_speed)

    def test_propulsion_clamps_and_zero_disables_travel(self) -> None:
        for _ in range(30):
            adjust_propulsion(self.state, 1, self.config)
        self.assertEqual(self.state.propulsion_percent, 100.0)
        toggle_travel_drive(self.state)
        self.assertTrue(self.state.travel_active)
        for _ in range(30):
            adjust_propulsion(self.state, -1, self.config)
        self.assertEqual(self.state.propulsion_percent, 0.0)
        self.assertFalse(self.state.travel_active)
        self.assertEqual(self.state.velocity, Vec3(0, 0, 0))

    def test_travel_transition_increases_speed_limit_and_toggles_off(self) -> None:
        self.state.propulsion_percent = 100
        toggle_travel_drive(self.state)
        for _ in range(240):
            update_flight(self.state, FlightInput(), 1 / 60, self.config)
        self.assertTrue(self.state.travel_active)
        self.assertAlmostEqual(self.state.speed_limit, 320.0, places=2)
        toggle_travel_drive(self.state)
        update_flight(self.state, FlightInput(), 0.1, self.config)
        self.assertFalse(self.state.travel_active)
        self.assertLess(self.state.speed_limit, 320.0)

    def test_roll_directions_are_opposite(self) -> None:
        left = FlightState()
        right = FlightState()
        update_flight(left, FlightInput(roll_left=True), 0.1, self.config)
        update_flight(right, FlightInput(roll_right=True), 0.1, self.config)
        self.assertNotEqual(left.orientation, right.orientation)
        self.assertLess(left.roll_rate_degrees_per_second, 0.0)
        self.assertGreater(right.roll_rate_degrees_per_second, 0.0)
        self.assertLess(abs(left.roll_rate_degrees_per_second), self.config.maximum_roll_degrees_per_second)

    def test_mouse_right_turns_right_and_mouse_up_pitches_up(self) -> None:
        yaw = FlightState()
        pitch = FlightState()
        update_flight(yaw, FlightInput(joystick_x=0.3), 1 / 60, self.config)
        update_flight(pitch, FlightInput(joystick_y=0.3), 1 / 60, self.config)
        self.assertGreater(yaw.orientation.xform(Vec3(0, 1, 0)).x, 0.0)
        self.assertGreater(pitch.orientation.xform(Vec3(0, 1, 0)).z, 0.0)

    def test_throttle_persists_forward_motion_and_zero_stops_immediately(self) -> None:
        self.state.position = Vec3(0, 0, 0)
        adjust_propulsion(self.state, 1, self.config)
        for _ in range(60):
            update_flight(self.state, FlightInput(), 1 / 60, self.config)
        self.assertEqual(self.state.propulsion_percent, 5.0)
        self.assertGreater(self.state.velocity.y, 0.0)
        self.assertGreater(self.state.position.y, 0.0)

        position = Vec3(self.state.position)
        adjust_propulsion(self.state, -1, self.config)
        update_flight(self.state, FlightInput(), 1 / 60, self.config)
        self.assertEqual(self.state.velocity, Vec3(0, 0, 0))
        self.assertEqual(self.state.position, position)

    def test_wasd_strafes_on_local_horizontal_and_vertical_axes(self) -> None:
        forward = FlightState(propulsion_percent=100)
        right = FlightState(propulsion_percent=100)
        down = FlightState(propulsion_percent=100)
        for _ in range(120):
            update_flight(forward, FlightInput(up=True), 1 / 60, self.config)
            update_flight(right, FlightInput(right=True), 1 / 60, self.config)
            update_flight(down, FlightInput(down=True), 1 / 60, self.config)
        self.assertGreater(forward.velocity.z, 0.0)
        self.assertGreater(right.velocity.x, 0.0)
        self.assertLess(down.velocity.z, 0.0)

        zero_throttle = FlightState()
        update_flight(zero_throttle, FlightInput(left=True, up=True), 1 / 60, self.config)
        self.assertLess(zero_throttle.velocity.x, 0.0)
        self.assertGreater(zero_throttle.velocity.z, 0.0)

    def test_strafe_velocity_accelerates_caps_and_damps_after_release(self) -> None:
        state = FlightState()
        for _ in range(60):
            update_flight(state, FlightInput(right=True), 1 / 60, self.config)
        peak_speed = state.strafe_velocity.x
        self.assertAlmostEqual(peak_speed, self.config.maximum_strafe_speed, places=4)

        update_flight(state, FlightInput(), 1 / 60, self.config)
        self.assertGreater(state.strafe_velocity.x, 0.0)
        self.assertLess(state.strafe_velocity.x, peak_speed)
        for _ in range(120):
            update_flight(state, FlightInput(), 1 / 60, self.config)
        self.assertEqual(state.strafe_velocity, Vec3(0, 0, 0))

    def test_strafe_damping_is_consistent_across_frame_rates(self) -> None:
        at_30_fps = FlightState()
        at_60_fps = FlightState()
        for _ in range(30):
            update_flight(at_30_fps, FlightInput(right=True), 1 / 30, self.config)
        for _ in range(60):
            update_flight(at_60_fps, FlightInput(right=True), 1 / 60, self.config)
        for _ in range(30):
            update_flight(at_30_fps, FlightInput(), 1 / 30, self.config)
        for _ in range(60):
            update_flight(at_60_fps, FlightInput(), 1 / 60, self.config)
        self.assertAlmostEqual(
            at_30_fps.strafe_velocity.x,
            at_60_fps.strafe_velocity.x,
            places=4,
        )

    def test_quaternion_rotation_continues_smoothly_past_ninety_degrees(self) -> None:
        state = FlightState()
        previous_forward = Vec3(0, 1, 0)
        for _ in range(220):
            update_flight(state, FlightInput(joystick_x=0.3), 1 / 60, self.config)
            forward = state.orientation.xform(Vec3(0, 1, 0))
            self.assertGreater(previous_forward.dot(forward), 0.99)
            self.assertAlmostEqual(forward.length(), 1.0, places=5)
            previous_forward = forward
        self.assertLess(Vec3(0, 1, 0).dot(previous_forward), 0.0)

        state = FlightState()
        previous_forward = Vec3(0, 1, 0)
        for _ in range(220):
            update_flight(state, FlightInput(joystick_y=0.3), 1 / 60, self.config)
            forward = state.orientation.xform(Vec3(0, 1, 0))
            self.assertGreater(previous_forward.dot(forward), 0.99)
            self.assertAlmostEqual(forward.length(), 1.0, places=5)
            previous_forward = forward
        self.assertLess(Vec3(0, 1, 0).dot(previous_forward), 0.0)

    def test_virtual_joystick_clamps_and_maps_mouse_up_to_positive_pitch(self) -> None:
        right_x, right_y = move_virtual_joystick(0.0, 0.0, 1000, 0, 1000, 0.3)
        self.assertAlmostEqual(right_x, 0.3)
        self.assertAlmostEqual(right_y, 0.0)

        up_x, up_y = move_virtual_joystick(0.0, 0.0, 0, -100, 1000, 0.3)
        self.assertAlmostEqual(up_x, 0.0)
        self.assertGreater(up_y, 0.0)

        diagonal_x, diagonal_y = move_virtual_joystick(0.0, 0.0, 1000, -1000, 1000, 0.3)
        self.assertAlmostEqual((diagonal_x**2 + diagonal_y**2) ** 0.5, 0.3, places=6)

    def test_mouse_turn_banks_gently_then_levels_without_more_input(self) -> None:
        update_flight(
            self.state,
            FlightInput(joystick_x=0.3),
            1 / 60,
            self.config,
        )
        bank_after_turn = self.state.bank_degrees
        self.assertGreater(bank_after_turn, 0.0)
        self.assertLessEqual(bank_after_turn, self.config.maximum_bank_degrees)

        for _ in range(120):
            update_flight(self.state, FlightInput(), 1 / 60, self.config)
        self.assertLess(abs(self.state.bank_degrees), abs(bank_after_turn))
        self.assertAlmostEqual(self.state.bank_degrees, 0.0, places=2)
        self.assert_world_level(self.state.orientation)

    def test_explicit_roll_returns_to_world_level_after_release(self) -> None:
        for _ in range(30):
            update_flight(self.state, FlightInput(roll_right=True), 1 / 60, self.config)
        self.assertGreater(abs(self.state.orientation.xform(Vec3(0, 0, 1)).x), 0.1)
        for _ in range(240):
            update_flight(self.state, FlightInput(), 1 / 60, self.config)
        self.assert_world_level(self.state.orientation)

    def assert_world_level(self, orientation) -> None:
        forward = orientation.xform(Vec3(0, 1, 0))
        forward.normalize()
        current_up = orientation.xform(Vec3(0, 0, 1))
        world_up_projected = Vec3(0, 0, 1) - forward * forward.z
        if world_up_projected.lengthSquared() < 1e-8:
            return
        current_up.normalize()
        world_up_projected.normalize()
        self.assertGreater(current_up.dot(world_up_projected), 0.999)


class FollowCameraTests(unittest.TestCase):
    def test_camera_reads_flight_state_without_moving_the_ship(self) -> None:
        state = FlightState(position=Vec3(1, 2, 3), velocity=Vec3(0, 20, 0))
        initial_position = Vec3(state.position)
        initial_velocity = Vec3(state.velocity)
        camera_node = NodePath("test-camera")
        lens = PerspectiveLens()
        camera = FollowCamera(camera_node, lens)

        camera.reset(state)
        self.assertAlmostEqual(
            (camera_node.getPos() - state.position).length(),
            (20.0**2 + 4.0**2) ** 0.5,
            places=3,
        )
        state.travel_blend = 1.0
        camera.reset(state)

        self.assertEqual(state.position, initial_position)
        self.assertEqual(state.velocity, initial_velocity)
        self.assertAlmostEqual(lens.getFov()[0], 78.0, places=4)
        self.assertAlmostEqual(
            (camera_node.getPos() - state.position).length(),
            (26.0**2 + 4.0**2) ** 0.5,
            places=3,
        )


if __name__ == "__main__":
    unittest.main()
