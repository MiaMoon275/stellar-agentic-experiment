import itertools
import unittest

from game.highway_geometry import (
    RouteGate,
    build_route,
    gate_forward,
    transform_local_point,
)


class HighwayGeometryTests(unittest.TestCase):
    def test_local_path_center_uses_gate_transform(self) -> None:
        result = transform_local_point((2.0, 0.0, 0.0), (10.0, 20.0, 30.0), (90.0, 0.0, 0.0))
        for actual, expected in zip(result, (10.0, 22.0, 30.0)):
            self.assertAlmostEqual(actual, expected, places=6)

    def test_hairpin_is_exact_semicircle_with_gate_tangents_and_repeatable_samples(self) -> None:
        gates = (
            RouteGate((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
            RouteGate((1000.0, 0.0, 0.0), (180.0, 0.0, 0.0)),
        )
        samples = build_route(gates)
        self.assertEqual(samples, build_route(gates))
        self.assertEqual(samples[0].position, gates[0].position)
        self.assertEqual(samples[-1].position, gates[-1].position)
        self.assertAlmostEqual(samples[len(samples) // 2].position[1], 500.0, places=6)
        self.assertAlmostEqual(samples[0].tangent[1], 1.0, places=6)
        self.assertAlmostEqual(samples[-1].tangent[1], -1.0, places=6)
        self.assertGreater(max(sample.position[1] for sample in samples), 400.0)
        self.assertGreater(samples[-1].distance, 1.5 * 1000.0)

    def test_three_gate_vertical_loop_incorporates_inverted_gate_roll_continuously(self) -> None:
        gates = (
            RouteGate((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
            RouteGate((500.0, 0.0, 500.0), (180.0, 0.0, 180.0)),
            RouteGate((1000.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
        )
        samples = build_route(gates)
        self.assertEqual(samples, build_route(gates))
        for gate_index, gate in enumerate(gates):
            sample = samples[gate_index * 64] if gate_index < 2 else samples[-1]
            self.assertEqual(sample.position, gate.position)
            expected = gate_forward(gate.rotation_degrees)
            self.assertAlmostEqual(sum(a * b for a, b in zip(sample.tangent, expected)), 1.0, places=6)
            expected_up = transform_local_point((0.0, 0.0, 1.0), (0.0, 0.0, 0.0), gate.rotation_degrees)
            self.assertAlmostEqual(sum(a * b for a, b in zip(sample.up, expected_up)), 1.0, places=6)
        self.assertGreater(max(sample.position[2] for sample in samples), 499.0)
        self.assertGreater(max(sample.position[1] for sample in samples), 200.0)
        for left, right in itertools.pairwise(samples):
            self.assertGreater(sum(a * b for a, b in zip(left.up, right.up)), 0.9)

    def test_general_hermite_route_interpolates_gate_centers_and_tangents(self) -> None:
        gates = (
            RouteGate((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
            RouteGate((100.0, 30.0, 20.0), (0.0, 0.0, 15.0)),
            RouteGate((220.0, 60.0, 70.0), (0.0, 0.0, 25.0)),
        )
        samples = build_route(gates)
        self.assertEqual(samples[0].position, gates[0].position)
        self.assertEqual(samples[64].position, gates[1].position)
        self.assertEqual(samples[-1].position, gates[-1].position)
        for index, gate in enumerate(gates):
            sample = samples[index * 64] if index < 2 else samples[-1]
            expected = gate_forward(gate.rotation_degrees)
            self.assertGreater(sum(a * b for a, b in zip(sample.tangent, expected)), 0.99)

    def test_straight_gate_corridors_extend_on_both_sides_with_authored_tangents(self) -> None:
        gates = (
            RouteGate((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
            RouteGate((100.0, 100.0, 0.0), (0.0, 0.0, 0.0)),
        )
        straight_length = 8.0
        samples = build_route(gates, gate_straight_length=straight_length)
        for point in (
            (0.0, -straight_length, 0.0),
            (0.0, 0.0, 0.0),
            (0.0, straight_length, 0.0),
            (100.0, 100.0 - straight_length, 0.0),
            (100.0, 100.0, 0.0),
            (100.0, 100.0 + straight_length, 0.0),
        ):
            sample = next(item for item in samples if item.position == point)
            self.assertAlmostEqual(sample.tangent[1], 1.0, places=6)
            self.assertAlmostEqual(sample.tangent[0], 0.0, places=6)

    def test_curve_strength_and_additional_arcs_change_only_the_intergate_curve(self) -> None:
        gates = (
            RouteGate((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
            RouteGate((100.0, 100.0, 0.0), (0.0, 0.0, 0.0)),
        )
        baseline = build_route(gates)
        stronger = build_route(gates, curve_strength=1.5)
        arced = build_route(gates, additional_arcs=1)
        self.assertNotEqual(baseline[16].position, stronger[16].position)
        self.assertNotEqual(baseline[16].position, arced[32].position)
        self.assertEqual(arced, build_route(gates, additional_arcs=1))
        self.assertEqual(arced[0].position, gates[0].position)
        self.assertEqual(arced[-1].position, gates[-1].position)
        self.assertAlmostEqual(arced[0].tangent[1], 1.0, places=6)
        self.assertAlmostEqual(arced[-1].tangent[1], 1.0, places=6)


if __name__ == "__main__":
    unittest.main()
