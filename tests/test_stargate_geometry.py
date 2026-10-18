import unittest

from game.stargate_geometry import gate_forward, gate_up, rotation_toward


class StargateGeometryTests(unittest.TestCase):
    def test_rotation_tracks_three_dimensional_target_and_highway_up_rule(self) -> None:
        for target in ((30.0, 40.0, 50.0), (0.01, 0.0, 10.0)):
            rotation = rotation_toward((0.0, 0.0, 0.0), target)
            distance = sum(component * component for component in target) ** 0.5
            expected_forward = tuple(component / distance for component in target)
            actual_forward = gate_forward(rotation)
            self.assertAlmostEqual(
                sum(a * b for a, b in zip(actual_forward, expected_forward)), 1.0, places=6
            )

            reference_up = (0.0, 0.0, 1.0)
            if abs(sum(a * b for a, b in zip(reference_up, expected_forward))) > 0.95:
                reference_up = (1.0, 0.0, 0.0)
            projection = sum(a * b for a, b in zip(reference_up, expected_forward))
            expected_up = tuple(
                reference_up[index] - projection * expected_forward[index]
                for index in range(3)
            )
            up_length = sum(component * component for component in expected_up) ** 0.5
            expected_up = tuple(component / up_length for component in expected_up)
            actual_up = gate_up(rotation)
            self.assertAlmostEqual(
                sum(a * b for a, b in zip(actual_up, expected_up)), 1.0, places=6
            )

    def test_rotation_rejects_coincident_or_non_finite_positions(self) -> None:
        for target in ((1.0, 2.0, 3.0), (float("inf"), 0.0, 0.0)):
            with self.subTest(target=target), self.assertRaises(ValueError):
                rotation_toward((1.0, 2.0, 3.0), target)

    def test_source_and_return_gate_rotations_are_opposed(self) -> None:
        source = rotation_toward((0.0, 0.0, 0.0), (3.0, 4.0, 5.0))
        destination = rotation_toward((3.0, 4.0, 5.0), (0.0, 0.0, 0.0))
        source_forward = gate_forward(source)
        destination_forward = gate_forward(destination)
        self.assertAlmostEqual(
            sum(a * b for a, b in zip(source_forward, destination_forward)), -1.0, places=6
        )


if __name__ == "__main__":
    unittest.main()
