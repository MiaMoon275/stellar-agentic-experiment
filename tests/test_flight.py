import math
import unittest

from panda3d.core import (
    LQuaternionf,
    NodePath,
    PandaNode,
    PerspectiveLens,
    Point2,
    Point3,
    Vec2,
    Vec3,
)

from game.flight import (
    FlightConfig,
    FlightInput,
    FlightState,
    adjust_speed_input,
    emergency_stop,
    constrain_flight_motion,
    ease_joystick_to_center,
    move_virtual_joystick,
    toggle_horizon_recovery,
    toggle_travel_drive,
    update_flight,
)
from game.follow_camera import FollowCamera


class FlightStateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = FlightConfig()
        self.state = FlightState()

    def test_emergency_stop_zeros_target_and_brakes_actual_speed_in_one_second(self) -> None:
        self.state.speed_input_percent = 100.0
        self.state.forward_speed = 80.0

        emergency_stop(self.state, self.config)

        self.assertEqual(self.state.speed_input_percent, 0.0)
        self.assertEqual(self.state.forward_speed, 80.0)
        for _ in range(5):
            update_flight(self.state, FlightInput(), 0.1, self.config)
        self.assertAlmostEqual(self.state.forward_speed, 40.0, places=4)
        self.assertGreater(self.state.position.y, 0.0)
        emergency_stop(self.state, self.config)
        for _ in range(5):
            update_flight(self.state, FlightInput(), 0.1, self.config)
        self.assertEqual(self.state.forward_speed, 0.0)
        self.assertEqual(self.state.velocity, Vec3(0, 0, 0))

        previous_orientation = self.state.orientation
        update_flight(self.state, FlightInput(joystick_x=0.3), 1 / 60, self.config)
        self.assertNotEqual(self.state.orientation, previous_orientation)

    def test_strafing_diagonal_is_normalized_and_speed_limited(self) -> None:
        self.state.speed_input_percent = 100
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

    def test_swept_obstacle_contact_stops_translation_without_tunneling(self) -> None:
        state = FlightState(position=Vec3(0, 20, 0), velocity=Vec3(0, 200, 0), forward_speed=200)

        contact = constrain_flight_motion(
            state,
            Vec3(0, 0, 0),
            1.0,
            (("station_alpha", Vec3(0, 10, 0), 2.0),),
            (Vec3(-50, -50, -50), Vec3(50, 50, 50)),
        )

        self.assertEqual(contact, "station_alpha")
        self.assertEqual(state.position, Vec3(0, 0, 0))
        self.assertEqual(state.velocity, Vec3(0, 0, 0))
        self.assertEqual(state.last_collision_id, "station_alpha")

    def test_world_boundary_clamps_ship_sphere_and_stops_translation(self) -> None:
        state = FlightState(position=Vec3(12, 0, 0), velocity=Vec3(4, 0, 0))

        contact = constrain_flight_motion(
            state,
            Vec3(8, 0, 0),
            1.0,
            (),
            (Vec3(-10, -10, -10), Vec3(10, 10, 10)),
        )

        self.assertEqual(contact, "world_boundary")
        self.assertEqual(state.position, Vec3(9, 0, 0))
        self.assertEqual(state.velocity, Vec3(0, 0, 0))
        self.assertEqual(state.last_boundary_contact, "x_max")

    def test_propulsion_clamps_and_zero_disables_travel(self) -> None:
        for _ in range(30):
            adjust_speed_input(self.state, 1, self.config)
        self.assertEqual(self.state.speed_input_percent, 100.0)
        toggle_travel_drive(self.state)
        self.assertTrue(self.state.travel_active)
        for _ in range(30):
            adjust_speed_input(self.state, -1, self.config)
        self.assertEqual(self.state.speed_input_percent, 0.0)
        self.assertFalse(self.state.travel_active)
        self.assertEqual(self.state.velocity, Vec3(0, 0, 0))

    def test_auto_level_toggle_disables_active_recovery(self) -> None:
        self.state.horizon_recovery_active = True
        toggle_horizon_recovery(self.state)
        self.assertFalse(self.state.horizon_recovery_enabled)
        self.assertFalse(self.state.horizon_recovery_active)
        toggle_horizon_recovery(self.state)
        self.assertTrue(self.state.horizon_recovery_enabled)

    def test_travel_transition_increases_speed_limit_and_toggles_off(self) -> None:
        self.state.speed_input_percent = 100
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

    def test_mouse_response_softens_center_without_changing_maximum_rate(self) -> None:
        center_input = FlightState()
        edge_input = FlightState()
        config = FlightConfig(maximum_bank_degrees=0.0)
        dt = 0.1
        update_flight(
            center_input,
            FlightInput(mouse_held=True, joystick_x=0.15),
            dt,
            config,
        )
        update_flight(
            edge_input,
            FlightInput(mouse_held=True, joystick_x=0.3),
            dt,
            config,
        )

        expected_center_angle = (
            config.maximum_mouse_rotation_degrees_per_second
            * 0.5**config.mouse_response_exponent
            * dt
        )
        self.assertAlmostEqual(center_input.orientation.getAngle(), expected_center_angle, places=3)
        self.assertAlmostEqual(
            edge_input.orientation.getAngle(),
            config.maximum_mouse_rotation_degrees_per_second * dt,
            places=3,
        )

    def test_speed_input_persists_and_zero_target_brakes_without_velocity_snap(self) -> None:
        self.state.position = Vec3(0, 0, 0)
        adjust_speed_input(self.state, 1, self.config)
        for _ in range(60):
            update_flight(self.state, FlightInput(), 1 / 60, self.config)
        self.assertEqual(self.state.speed_input_percent, 5.0)
        self.assertGreater(self.state.velocity.y, 0.0)
        self.assertGreater(self.state.position.y, 0.0)

        position = Vec3(self.state.position)
        current_speed = self.state.forward_speed
        adjust_speed_input(self.state, -1, self.config)
        self.assertEqual(self.state.speed_input_percent, 0.0)
        self.assertEqual(self.state.forward_speed, current_speed)
        update_flight(self.state, FlightInput(), 1 / 60, self.config)
        self.assertGreater(self.state.forward_speed, 0.0)
        self.assertLess(self.state.forward_speed, current_speed)
        self.assertGreater(self.state.position.y, position.y)

    def test_wasd_strafes_on_local_horizontal_and_vertical_axes(self) -> None:
        forward = FlightState(speed_input_percent=100)
        right = FlightState(speed_input_percent=100)
        down = FlightState(speed_input_percent=100)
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
        for _ in range(55):
            update_flight(state, FlightInput(joystick_x=0.3), 1 / 60, self.config)
            forward = state.orientation.xform(Vec3(0, 1, 0))
            self.assertGreater(previous_forward.dot(forward), 0.99)
            self.assertAlmostEqual(forward.length(), 1.0, places=5)
            previous_forward = forward
        self.assertLess(Vec3(0, 1, 0).dot(previous_forward), 0.0)

    def test_flight_has_no_world_up_roll_correction_near_vertical_poles(self) -> None:
        for pitch in (89.9, 90.0, -89.9, -90.0):
            state = FlightState()
            state.orientation.setFromAxisAngle(pitch, Vec3.right())
            before_forward = state.orientation.xform(Vec3(0, 1, 0))
            before_up = state.orientation.xform(Vec3(0, 0, 1))

            for _ in range(10):
                update_flight(state, FlightInput(), 1 / 60, self.config)

            self.assertGreater(before_forward.dot(state.orientation.xform(Vec3(0, 1, 0))), 0.99999)
            self.assertGreater(before_up.dot(state.orientation.xform(Vec3(0, 0, 1))), 0.99999)

    def test_local_yaw_remains_smooth_when_facing_a_pole(self) -> None:
        state = FlightState()
        state.orientation.setFromAxisAngle(90.0, Vec3.right())
        previous_forward = state.orientation.xform(Vec3(0, 1, 0))
        for _ in range(120):
            update_flight(state, FlightInput(joystick_x=0.3), 1 / 60, self.config)
            forward = state.orientation.xform(Vec3(0, 1, 0))
            self.assertGreater(previous_forward.dot(forward), 0.99)
            previous_forward = forward
        self.assertLess(
            state.orientation.xform(Vec3(0, 1, 0)).dot(Vec3(0, 1, 0)),
            0.99,
        )

        state = FlightState()
        previous_forward = Vec3(0, 1, 0)
        for _ in range(55):
            update_flight(state, FlightInput(joystick_y=0.3), 1 / 60, self.config)
            forward = state.orientation.xform(Vec3(0, 1, 0))
            self.assertGreater(previous_forward.dot(forward), 0.99)
            self.assertAlmostEqual(forward.length(), 1.0, places=5)
            previous_forward = forward
        self.assertLess(Vec3(0, 1, 0).dot(previous_forward), 0.0)

    def test_mouse_release_levels_pitch_and_roll_but_preserves_yaw(self) -> None:
        state = FlightState()
        for _ in range(30):
            update_flight(
                state,
                FlightInput(mouse_held=True, joystick_x=0.15, joystick_y=0.15),
                1 / 60,
                self.config,
            )
        self.assertGreater(abs(state.orientation.xform(Vec3(0, 1, 0)).z), 0.1)
        heading = state.heading_degrees
        expected_orientation = LQuaternionf()
        expected_orientation.setFromAxisAngle(heading, Vec3.up())
        self.assertLess(abs(state.orientation.dot(expected_orientation)), 0.999)

        previous_orientation = state.orientation
        for _ in range(360):
            update_flight(state, FlightInput(), 1 / 60, self.config)
            self.assertGreater(previous_orientation.dot(state.orientation), 0.99)
            previous_orientation = state.orientation

        self.assertGreater(abs(state.orientation.dot(expected_orientation)), 0.9999)
        self.assertAlmostEqual(state.orientation.xform(Vec3(0, 1, 0)).z, 0.0, places=3)
        self.assertAlmostEqual(state.orientation.xform(Vec3(0, 0, 1)).z, 1.0, places=3)

    def test_mouse_release_recovers_from_vertical_flight_without_losing_yaw(self) -> None:
        state = FlightState()
        for _ in range(30):
            update_flight(
                state,
                FlightInput(mouse_held=True, joystick_x=0.15),
                1 / 60,
                self.config,
            )
        for _ in range(45):
            update_flight(
                state,
                FlightInput(mouse_held=True, joystick_y=0.3),
                1 / 60,
                self.config,
            )
        self.assertGreater(abs(state.orientation.xform(Vec3(0, 1, 0)).z), 0.99)
        heading = state.heading_degrees

        previous_orientation = state.orientation
        for _ in range(360):
            update_flight(state, FlightInput(), 1 / 60, self.config)
            self.assertGreater(previous_orientation.dot(state.orientation), 0.99)
            previous_orientation = state.orientation

        expected_orientation = LQuaternionf()
        expected_orientation.setFromAxisAngle(heading, Vec3.up())
        self.assertGreater(abs(state.orientation.dot(expected_orientation)), 0.9999)

    def test_mouse_release_preserves_actual_heading_after_combined_maneuvers(self) -> None:
        state = FlightState()
        maneuvers = (
            (0.22, 0.16, 140),
            (-0.18, 0.12, 90),
            (0.12, -0.20, 120),
        )
        for joystick_x, joystick_y, frame_count in maneuvers:
            for _ in range(frame_count):
                update_flight(
                    state,
                    FlightInput(
                        mouse_held=True,
                        joystick_x=joystick_x,
                        joystick_y=joystick_y,
                    ),
                    1 / 60,
                    self.config,
                )

        forward = state.orientation.xform(Vec3(0, 1, 0))
        actual_heading = math.degrees(math.atan2(-forward.x, forward.y))
        self.assertAlmostEqual(state.heading_degrees, actual_heading, places=4)
        target = LQuaternionf()
        target.setFromAxisAngle(actual_heading, Vec3.up())

        for _ in range(360):
            update_flight(state, FlightInput(), 1 / 60, self.config)

        self.assertGreater(abs(state.orientation.dot(target)), 0.9999)

    def test_virtual_joystick_clamps_and_maps_mouse_up_to_positive_pitch(self) -> None:
        right_x, right_y = move_virtual_joystick(0.0, 0.0, 1000, 0, 1000, 0.3)
        self.assertAlmostEqual(right_x, 0.3)
        self.assertAlmostEqual(right_y, 0.0)

        up_x, up_y = move_virtual_joystick(0.0, 0.0, 0, -100, 1000, 0.3)
        self.assertAlmostEqual(up_x, 0.0)
        self.assertGreater(up_y, 0.0)

        diagonal_x, diagonal_y = move_virtual_joystick(0.0, 0.0, 1000, -1000, 1000, 0.3)
        self.assertAlmostEqual((diagonal_x**2 + diagonal_y**2) ** 0.5, 0.3, places=6)

    def test_virtual_joystick_returns_smoothly_to_center(self) -> None:
        initial = Vec2(0.3, -0.15)
        returned = ease_joystick_to_center(initial, 1 / 60, self.config.attitude_recovery_seconds)
        expected_ratio = math.exp(-1 / 60 / self.config.attitude_recovery_seconds)
        self.assertAlmostEqual(returned.x / initial.x, expected_ratio, places=6)
        self.assertAlmostEqual(returned.y / initial.y, expected_ratio, places=6)
        self.assertGreater(returned.length(), 0.0)
        self.assertLess(returned.length(), initial.length())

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
        self.assertAlmostEqual(self.state.orientation.length(), 1.0, places=5)

    def test_explicit_roll_stops_when_released_without_forcing_world_level(self) -> None:
        for _ in range(30):
            update_flight(self.state, FlightInput(roll_right=True), 1 / 60, self.config)
        self.assertGreater(abs(self.state.orientation.xform(Vec3(0, 0, 1)).x), 0.1)
        for _ in range(240):
            update_flight(self.state, FlightInput(), 1 / 60, self.config)
        settled_up = self.state.orientation.xform(Vec3(0, 0, 1))
        self.assertAlmostEqual(self.state.roll_rate_degrees_per_second, 0.0, places=2)
        for _ in range(60):
            update_flight(self.state, FlightInput(), 1 / 60, self.config)
        current_up = self.state.orientation.xform(Vec3(0, 0, 1))
        self.assertGreater(settled_up.dot(current_up), 0.99999)
        self.assertGreater(abs(current_up.x), 0.1)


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
            (22.0**2 + 6.0**2) ** 0.5,
            places=3,
        )
        state.travel_blend = 1.0
        camera.reset(state)

        self.assertEqual(state.position, initial_position)
        self.assertEqual(state.velocity, initial_velocity)
        self.assertAlmostEqual(lens.getFov()[0], 78.0, places=4)
        self.assertAlmostEqual(
            (camera_node.getPos() - state.position).length(),
            (28.0**2 + 6.0**2) ** 0.5,
            places=3,
        )

    def test_camera_distance_increases_smoothly_with_normal_flight_speed(self) -> None:
        camera_node = NodePath("speed-distance-camera")
        camera = FollowCamera(camera_node, PerspectiveLens())
        distances = []
        for speed in (0.0, 40.0, 80.0):
            state = FlightState(velocity=Vec3(0, speed, 0), speed_limit=80.0)
            camera.reset(state)
            distances.append(-(camera_node.getPos() - state.position).y)

        self.assertAlmostEqual(distances[0], 20.0, places=4)
        self.assertAlmostEqual(distances[1], 24.0, places=4)
        self.assertAlmostEqual(distances[2], 28.0, places=4)

        state = FlightState(speed_limit=80.0)
        camera.reset(state)
        state.velocity = Vec3(0, 80.0, 0)
        camera.update(state, 0.1)
        current_distance = -(camera_node.getPos() - state.position).y
        self.assertGreater(current_distance, 20.0)
        self.assertLess(current_distance, 28.0)

    def test_ship_is_composed_into_lower_half_of_camera_view(self) -> None:
        state = FlightState()
        scene_root = NodePath(PandaNode("camera-test-root"))
        camera_node = scene_root.attachNewNode("camera")
        lens = PerspectiveLens()
        lens.setFov(65.0)
        camera = FollowCamera(camera_node, lens)
        camera.reset(state)

        ship_in_camera = camera_node.getRelativePoint(scene_root, Point3(0, 0, 0))
        film_position = Point2()
        self.assertTrue(lens.project(ship_in_camera, film_position))
        self.assertLess(film_position.y, 0.0)
        self.assertGreater(film_position.y, -0.5)

    def test_camera_rotation_lags_in_normal_and_travel_flight(self) -> None:
        for travel_blend in (0.0, 1.0):
            with self.subTest(travel_blend=travel_blend):
                state = FlightState(travel_blend=travel_blend)
                scene_root = NodePath(PandaNode("camera-follow-test-root"))
                camera_node = scene_root.attachNewNode("camera")
                camera = FollowCamera(camera_node, PerspectiveLens())
                camera.reset(state)
                initial_camera_position = Vec3(camera_node.getPos())
                state.orientation.setFromAxisAngle(30.0, Vec3.right())

                camera.update(state, 1 / 60)

                desired_position, _ = camera._desired_offsets(state, state.orientation)
                current_offset = camera_node.getPos() - state.position
                self.assertGreater((current_offset - initial_camera_position).length(), 0.0)
                self.assertGreater((desired_position - current_offset).length(), 0.1)

    def test_camera_stays_with_fast_ship_during_auto_level_recovery(self) -> None:
        config = FlightConfig()
        average_distances = []
        for recovery_enabled in (False, True):
            state = FlightState(
                forward_speed=80.0,
                speed_input_percent=100.0,
                horizon_recovery_enabled=recovery_enabled,
                mouse_was_held=True,
            )
            state.orientation.setFromAxisAngle(25.0, Vec3.right())
            state.velocity = state.orientation.xform(Vec3(0, 80.0, 0))
            scene_root = NodePath(PandaNode("fast-camera-test-root"))
            camera_node = scene_root.attachNewNode("camera")
            lens = PerspectiveLens()
            camera = FollowCamera(camera_node, lens)
            camera.reset(state)
            measured_distance = []

            for _ in range(120):
                update_flight(state, FlightInput(), 1 / 60, config)
                camera.update(state, 1 / 60)
                measured_distance.append((camera_node.getPos() - state.position).length())
                ship_in_camera = camera_node.getRelativePoint(
                    scene_root,
                    Point3(state.position),
                )
                film_position = Point2()
                self.assertTrue(lens.project(ship_in_camera, film_position))
                self.assertLess(film_position.y, 0.0)
                self.assertGreater(film_position.y, -0.5)

            self.assertLess(max(measured_distance) - min(measured_distance), 1.0)
            average_distances.append(sum(measured_distance) / len(measured_distance))

        self.assertLess(abs(average_distances[0] - average_distances[1]), 1.0)

    def test_camera_up_tracks_ship_through_vertical_orientation(self) -> None:
        for pitch in (89.9, 90.0, -89.9, -90.0):
            state = FlightState()
            state.orientation = LQuaternionf()
            state.orientation.setFromAxisAngle(pitch, Vec3.right())
            camera_node = NodePath("vertical-test-camera")
            camera = FollowCamera(camera_node, PerspectiveLens())
            camera.reset(state)
            initial_up = camera_node.getQuat().xform(Vec3(0, 0, 1))
            camera.update(state, 1 / 60)
            current_up = camera_node.getQuat().xform(Vec3(0, 0, 1))
            self.assertGreater(initial_up.dot(current_up), 0.99999)


if __name__ == "__main__":
    unittest.main()
