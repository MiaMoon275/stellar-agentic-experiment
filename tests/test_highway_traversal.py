import unittest

from panda3d.core import LQuaternionf, Vec3

from game.flight import FlightState
from game.highway_geometry import RouteGate, RouteSample, build_route
from game.highway_traversal import (
    HighwayGate,
    HighwayRoute,
    HighwayTraversalController,
    project_route,
)


class HighwayTraversalTests(unittest.TestCase):
    @staticmethod
    def route(*, max_speed: float = 300.0, acceleration: float = 20.0) -> HighwayRoute:
        samples = (
            RouteSample((0.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), 0.0),
            RouteSample((0.0, 1000.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), 1000.0),
        )
        gates = tuple(
            HighwayGate(f"gate_{index}", distance, 100.0)
            for index, distance in enumerate((100.0, 500.0, 800.0, 950.0), start=1)
        )
        return HighwayRoute("highway", samples, gates, 10.0, max_speed, acceleration)

    @staticmethod
    def gate_hulls(damaged: str | None = None) -> dict[str, tuple[float, float]]:
        return {
            f"gate_{index}": (100.0, 100.0) if f"gate_{index}" != damaged else (80.0, 100.0)
            for index in range(1, 5)
        }

    def update(
        self,
        controller: HighwayTraversalController,
        flight: FlightState,
        route: HighwayRoute,
        dt: float,
        *,
        mouse_look: bool = False,
        active_limit: float = 80.0,
        hulls: dict[str, tuple[float, float]] | None = None,
        collision_radius: float = 6.0,
    ) -> None:
        controller.update(
            flight,
            (route,),
            dt,
            mouse_look_active=mouse_look,
            active_speed_limit=active_limit,
            ship_collision_radius=collision_radius,
            gate_hulls=hulls or self.gate_hulls(),
        )

    def test_projection_finds_nearest_route_point_and_entry_does_not_teleport(self) -> None:
        route = self.route()
        controller = HighwayTraversalController()
        flight = FlightState(
            position=Vec3(2.0, 200.0, 3.0),
            velocity=Vec3(7.0, 40.0, -5.0),
        )
        initial_position = Vec3(flight.position)
        projection = project_route(route.samples, flight.position)
        self.assertAlmostEqual(projection.distance, 200.0)
        self.assertEqual(projection.position, Vec3(0, 200, 0))
        self.assertAlmostEqual(projection.distance_from_route, (2.0**2 + 3.0**2) ** 0.5)

        self.update(controller, flight, route, 0.0)

        self.assertTrue(controller.traversing)
        self.assertEqual(flight.position, initial_position)
        self.assertAlmostEqual(flight.velocity.dot(Vec3(0, 1, 0)), 40.0)
        self.assertEqual(controller.state.entry_speed, 40.0)

    def test_start_gate_entry_before_first_sample_continues_without_forward_snap(self) -> None:
        samples = (
            RouteSample((0.0, 113.5, 8.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), 0.0),
            RouteSample((0.0, 120.0, 8.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), 6.5),
            RouteSample((0.0, 200.0, 8.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), 86.5),
        )
        route = HighwayRoute(
            "start-gate",
            samples,
            (HighwayGate("start", 6.5, 100.0), HighwayGate("next", 86.5, 100.0)),
            25.0,
            300.0,
            20.0,
        )
        projection = project_route(samples, Vec3(0, 95.0, 8.0))
        self.assertAlmostEqual(projection.distance, -18.5)
        self.assertEqual(projection.position, Vec3(0, 95.0, 8.0))

        controller = HighwayTraversalController()
        flight = FlightState(
            position=Vec3(0, 95.0, 8.0),
            velocity=Vec3(0, 40.0, 0),
            forward_speed=40.0,
        )
        initial_position = Vec3(flight.position)
        hulls = {"start": (100.0, 100.0), "next": (100.0, 100.0)}
        self.update(controller, flight, route, 0.0, hulls=hulls)
        self.assertTrue(controller.traversing)
        self.assertEqual(flight.position, initial_position)

        self.update(controller, flight, route, 0.1, hulls=hulls)

        self.assertAlmostEqual(flight.position.y - initial_position.y, 4.2, places=3)
        self.assertLess(flight.position.y, 100.0)

    def test_entry_requires_ship_forward_within_45_degrees_of_local_route_tangent(self) -> None:
        route = self.route()
        controller = HighwayTraversalController()
        backward_orientation = LQuaternionf()
        backward_orientation.setFromAxisAngle(180.0, Vec3(0, 0, 1))
        flight = FlightState(
            position=Vec3(0, 200, 0),
            velocity=Vec3(0, 40, 0),
            orientation=backward_orientation,
        )

        self.update(controller, flight, route, 0.0)

        self.assertFalse(controller.traversing)
        flight.orientation = LQuaternionf()
        flight.orientation.setFromAxisAngle(45.0, Vec3(0, 0, 1))
        self.update(controller, flight, route, 0.0)
        self.assertTrue(controller.traversing)

        outside_controller = HighwayTraversalController()
        outside_flight = FlightState(
            position=Vec3(0, 200, 0), velocity=Vec3(0, 40, 0)
        )
        outside_flight.orientation.setFromAxisAngle(46.0, Vec3(0, 0, 1))
        self.update(outside_controller, outside_flight, route, 0.0)
        self.assertFalse(outside_controller.traversing)

    def test_entry_alignment_uses_local_tangent_on_a_steep_route(self) -> None:
        samples = (
            RouteSample((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0), 0.0),
            RouteSample((0.0, 0.0, 1000.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0), 1000.0),
        )
        route = HighwayRoute("steep", samples, (), 10.0, 100.0, 10.0)
        orientation = LQuaternionf()
        orientation.setFromAxisAngle(90.0, Vec3(1, 0, 0))
        flight = FlightState(
            position=Vec3(0, 0, 200),
            velocity=Vec3(0, 0, 40),
            orientation=orientation,
        )
        controller = HighwayTraversalController()

        self.update(controller, flight, route, 0.0)

        self.assertTrue(controller.traversing)

    def test_lateral_offset_and_velocity_converge_with_route_orientation_in_three_seconds(self) -> None:
        route = self.route()
        controller = HighwayTraversalController()
        orientation = LQuaternionf()
        orientation.setFromAxisAngle(45.0, Vec3(0, 0, 1))
        flight = FlightState(
            position=Vec3(2.0, 200.0, 3.0),
            velocity=Vec3(7.0, 40.0, -5.0),
            orientation=orientation,
        )
        original_position = Vec3(flight.position)
        self.update(controller, flight, route, 0.0)
        self.update(controller, flight, route, 1.5)
        self.assertNotEqual(flight.position, original_position)
        self.assertGreater(flight.position.x, 0.0)
        self.assertLess(abs(flight.position.z), 3.0)
        self.assertNotEqual(flight.orientation, orientation)

        self.update(controller, flight, route, 1.5)

        self.assertAlmostEqual(flight.position.x, 0.0, places=5)
        self.assertAlmostEqual(flight.position.z, 0.0, places=5)
        self.assertAlmostEqual(flight.velocity.x, 0.0, places=5)
        self.assertAlmostEqual(flight.velocity.z, 0.0, places=5)
        self.assertAlmostEqual(flight.orientation.xform(Vec3(0, 1, 0)).dot(Vec3(0, 1, 0)), 1.0, places=5)

    def test_entry_below_maximum_preserves_then_accelerates_and_overspeed_is_linear(self) -> None:
        route = self.route(max_speed=100.0, acceleration=20.0)
        controller = HighwayTraversalController()
        flight = FlightState(position=Vec3(0, 200, 0), velocity=Vec3(0, 40, 0), forward_speed=40.0)
        self.update(controller, flight, route, 0.0)
        self.assertEqual(flight.forward_speed, 40.0)
        self.update(controller, flight, route, 0.5)
        self.assertAlmostEqual(flight.forward_speed, 50.0)

        fast_controller = HighwayTraversalController()
        fast_flight = FlightState(
            position=Vec3(0, 200, 0), velocity=Vec3(0, 160, 0), forward_speed=160.0
        )
        self.update(fast_controller, fast_flight, route, 0.0)
        self.update(fast_controller, fast_flight, route, 1.5)
        self.assertAlmostEqual(fast_flight.forward_speed, 130.0)
        self.update(fast_controller, fast_flight, route, 1.5)
        self.assertAlmostEqual(fast_flight.forward_speed, 100.0)

        base_route = self.route(max_speed=100.0, acceleration=5.0)
        slow_acceleration_route = HighwayRoute(
            "long-highway",
            (
                RouteSample((0.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), 0.0),
                RouteSample((0.0, 100000.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), 100000.0),
            ),
            base_route.gates, base_route.capture_radius, base_route.max_speed,
            base_route.acceleration,
        )
        slow_acceleration_controller = HighwayTraversalController()
        slow_acceleration_flight = FlightState(
            position=Vec3(0, 200, 0), velocity=Vec3(0, 40, 0), forward_speed=40.0
        )
        self.update(slow_acceleration_controller, slow_acceleration_flight, slow_acceleration_route, 0.0)
        self.update(slow_acceleration_controller, slow_acceleration_flight, slow_acceleration_route, 12.0)
        self.assertAlmostEqual(slow_acceleration_flight.forward_speed, 100.0)

    def test_mouse_look_exit_continues_tangent_and_linearly_brakes_to_active_limit(self) -> None:
        route = self.route(max_speed=300.0, acceleration=0.0)
        controller = HighwayTraversalController()
        flight = FlightState(position=Vec3(0, 200, 0), velocity=Vec3(0, 160, 0), forward_speed=160.0)
        self.update(controller, flight, route, 0.0)
        self.update(controller, flight, route, 0.0)
        start = Vec3(flight.position)

        self.update(controller, flight, route, 0.1, mouse_look=True, active_limit=80.0)

        self.assertFalse(controller.traversing)
        self.assertAlmostEqual(flight.forward_speed, 144.0)
        self.assertAlmostEqual(flight.position.x, start.x)
        self.assertGreater(flight.position.y, start.y)
        self.assertAlmostEqual(flight.velocity.x, 0.0)
        self.assertAlmostEqual(flight.velocity.z, 0.0)
        self.update(controller, flight, route, 0.4, mouse_look=True, active_limit=80.0)
        self.assertAlmostEqual(flight.forward_speed, 80.0)

    def test_end_gate_exit_releases_traversal_and_carries_speed_correction(self) -> None:
        route = self.route(max_speed=300.0, acceleration=0.0)
        controller = HighwayTraversalController()
        flight = FlightState(
            position=Vec3(0, 900, 0), velocity=Vec3(0, 200, 0), forward_speed=200.0
        )
        self.update(controller, flight, route, 0.0)

        self.update(controller, flight, route, 1.0, active_limit=80.0)

        self.assertFalse(controller.traversing)
        self.assertAlmostEqual(flight.position.y, 1075.0, places=3)
        self.assertAlmostEqual(flight.forward_speed, 100.0)
        self.assertIsNotNone(controller.state.exit_tangent)

    def test_exit_does_not_accelerate_when_already_below_ship_maximum(self) -> None:
        route = self.route(max_speed=300.0, acceleration=0.0)
        controller = HighwayTraversalController()
        flight = FlightState(position=Vec3(0, 200, 0), velocity=Vec3(0, 40, 0), forward_speed=40.0)
        self.update(controller, flight, route, 0.0)

        self.update(controller, flight, route, 0.1, mouse_look=True, active_limit=80.0)

        self.assertFalse(controller.traversing)
        self.assertAlmostEqual(flight.forward_speed, 40.0)
        self.assertIsNone(controller.state.exit_tangent)
        self.assertGreater(flight.position.y, 200.0)

    def test_damaged_gate_ejects_at_exact_preceding_gate_offset_and_blocks_recapture(self) -> None:
        route = self.route()
        controller = HighwayTraversalController()
        flight = FlightState(position=Vec3(0, 450, 0), velocity=Vec3(0, 120, 0), forward_speed=120.0)
        damaged = self.gate_hulls("gate_2")
        self.update(controller, flight, route, 0.0, hulls=damaged, collision_radius=6.0)
        self.assertTrue(controller.traversing)

        self.update(controller, flight, route, 0.0, hulls=damaged, collision_radius=6.0)

        self.assertFalse(controller.traversing)
        self.assertEqual(controller.state.blocked_gate_id, "gate_2")
        self.assertEqual(flight.position, Vec3(0, 106, 0))
        route_position = Vec3(0, 300, 0)
        flight.position = route_position
        flight.velocity = Vec3(0, 0, 0)
        self.update(controller, flight, route, 0.0, hulls=damaged)
        self.assertFalse(controller.traversing)

        flight.position = Vec3(0, 800, 0)
        self.update(controller, flight, route, 0.0, hulls=damaged)
        self.assertTrue(controller.traversing)

        controller = HighwayTraversalController()
        flight = FlightState(position=Vec3(0, 450, 0), velocity=Vec3(0, 120, 0), forward_speed=120.0)
        self.update(controller, flight, route, 0.0, hulls=damaged)
        self.update(controller, flight, route, 0.0, hulls=damaged)
        flight.position = Vec3(0, 500, 0)
        repaired = self.gate_hulls()
        self.update(controller, flight, route, 0.0, hulls=repaired)
        self.assertTrue(controller.traversing)

    def test_first_gate_damage_uses_deterministic_fallback_before_route_start(self) -> None:
        route = self.route()
        controller = HighwayTraversalController()
        flight = FlightState(position=Vec3(0, 90, 0), velocity=Vec3(0, 20, 0), forward_speed=20.0)
        damaged = self.gate_hulls("gate_1")
        self.update(controller, flight, route, 0.0, hulls=damaged)
        self.update(controller, flight, route, 0.0, hulls=damaged, collision_radius=6.0)
        self.assertEqual(flight.position, Vec3(0, -6, 0))

    def test_ejection_offset_is_capped_at_half_distance_to_next_gate(self) -> None:
        samples = (
            RouteSample((0.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), 0.0),
            RouteSample((0.0, 200.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), 200.0),
        )
        route = HighwayRoute(
            "close-gates", samples,
            (HighwayGate("before", 100.0, 100.0), HighwayGate("damaged", 110.0, 100.0)),
            10.0, 100.0, 10.0,
        )
        controller = HighwayTraversalController()
        flight = FlightState(position=Vec3(0, 105, 0), velocity=Vec3(0, 50, 0), forward_speed=50.0)
        hulls = {"before": (100.0, 100.0), "damaged": (80.0, 100.0)}
        self.update(controller, flight, route, 0.0, hulls=hulls, collision_radius=8.0)
        self.update(controller, flight, route, 0.0, hulls=hulls, collision_radius=8.0)
        self.assertAlmostEqual(flight.position.y, 105.0, places=4)

    def test_new_entry_cannot_bypass_damaged_gate_before_downstream_full_gate(self) -> None:
        route = self.route()
        controller = HighwayTraversalController()
        flight = FlightState(position=Vec3(0, 720, 0))
        damaged = self.gate_hulls("gate_2")

        self.update(controller, flight, route, 0.0, hulls=damaged)

        self.assertFalse(controller.traversing)
        flight.position = Vec3(0, 800, 0)
        self.update(controller, flight, route, 0.0, hulls=damaged)
        self.assertTrue(controller.traversing)

    def test_ship_orientation_tracks_rotation_minimizing_frame_through_vertical_loop(self) -> None:
        route_gates = (
            RouteGate((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
            RouteGate((500.0, 0.0, 500.0), (180.0, 0.0, 180.0)),
            RouteGate((1000.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
        )
        samples = build_route(route_gates)
        gates = tuple(
            HighwayGate(f"loop_gate_{index}", project_route(samples, Vec3(*gate.position)).distance, 100.0)
            for index, gate in enumerate(route_gates, start=1)
        )
        route = HighwayRoute("loop", samples, gates, 5.0, 120.0, 0.0)
        controller = HighwayTraversalController()
        initial = project_route(samples, 0.0)
        flight = FlightState(
            position=Vec3(initial.position),
            velocity=Vec3(initial.tangent) * 120.0,
            forward_speed=120.0,
        )
        hulls = {gate.instance_id: (100.0, 100.0) for gate in gates}
        controller.update(
            flight, (route,), 0.0, mouse_look_active=False, active_speed_limit=80.0,
            ship_collision_radius=4.0, gate_hulls=hulls,
        )
        previous_forward = Vec3(flight.orientation.xform(Vec3(0, 1, 0)))
        observed_loop = False
        for _ in range(200):
            controller.update(
                flight, (route,), 0.1, mouse_look_active=False,
                active_speed_limit=80.0, ship_collision_radius=4.0,
                gate_hulls=hulls,
            )
            if not controller.traversing:
                break
            current_forward = Vec3(flight.orientation.xform(Vec3(0, 1, 0)))
            self.assertGreater(previous_forward.dot(current_forward), 0.9)
            previous_forward = current_forward
            if controller.state.convergence_elapsed >= 3.0:
                expected = project_route(samples, controller.state.distance)
                self.assertGreater(current_forward.dot(expected.tangent), 0.999)
                observed_loop = observed_loop or flight.position.z > 100.0
        self.assertTrue(observed_loop)
        self.assertFalse(controller.traversing)


if __name__ == "__main__":
    unittest.main()
