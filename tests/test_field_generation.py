import unittest
from types import SimpleNamespace

from panda3d.core import NodePath

from game.field_generation import (
    FieldDefinitionError,
    generate_field_objects,
    parse_field_definition,
)
from game.map_presentation import create_field_nebula


class FieldGenerationTests(unittest.TestCase):
    @staticmethod
    def _definition(**updates):
        value = {
            "id": "asteroid_belt",
            "name": "Asteroid Belt",
            "asset_type": "field",
            "schema_version": 1,
            "position": {"x": 12.0, "y": -8.0, "z": 3.0},
            "rotation_degrees": {"heading": 25.0, "pitch": -10.0, "roll": 5.0},
            "size": {"x": 30.0, "y": 20.0, "z": 12.0},
            "seed": 982451653,
            "max_count": 500,
            "functions": {
                "objects": {
                    "density": 5.0,
                    "assets": [{
                        "asset_id": "asteroid_mk1",
                        "weight": 1,
                        "minimum_scale": 0.75,
                        "maximum_scale": 1.25,
                    }],
                },
                "nebula": {
                    "density": 0.45,
                    "color": {"r": 0.4, "g": 0.2, "b": 0.8},
                },
            },
        }
        value.update(updates)
        return value

    @staticmethod
    def _object_assets():
        return {
            "asteroid_mk1": SimpleNamespace(
                configs={"collision_radius": 2.0, "scale": 1.0}
            )
        }

    def test_fixed_seed_reproduces_all_generated_properties(self):
        field = parse_field_definition(self._definition(), "asteroid_belt")
        first = generate_field_objects(field, self._object_assets())
        second = generate_field_objects(field, self._object_assets())

        self.assertGreater(len(first), 0)
        self.assertEqual(first, second)
        self.assertEqual(
            tuple(item.instance_id for item in first),
            tuple(f"field_asteroid_belt_slot_{slot:04d}" for slot in range(len(first))),
        )
        self.assertTrue(all(item.field_id == field.id for item in first))
        self.assertTrue(all(item.asset_id == "asteroid_mk1" for item in first))
        self.assertTrue(all(0.75 <= item.scale_multiplier <= 1.25 for item in first))
        self.assertTrue(all(len(item.generation_signature) == 64 for item in first))
        self.assertEqual(
            first[0],
            type(first[0])(
                "field_asteroid_belt_slot_0000",
                "asteroid_belt",
                "asteroid_mk1",
                (2.586, -9.912, 8.364),
                (48.553, -10.0, 5.0),
                0.973007,
                "f14db0714d41074c7bc2d11af237ffc484f1825ffaebaba8273fa85c26797079",
            ),
        )

    def test_position_distribution_respects_rotated_ellipsoid(self):
        field = parse_field_definition(self._definition(), "asteroid_belt")
        objects = generate_field_objects(field, self._object_assets())

        self.assertGreater(len(objects), 0)
        self.assertTrue(all(item.rotation_degrees[1:] == field.rotation_degrees[1:] for item in objects))
        self.assertTrue(all(item.position != field.position for item in objects))

    def test_count_respects_field_maximum(self):
        raw = self._definition()
        raw["size"] = {"x": 1000.0, "y": 1000.0, "z": 1000.0}
        raw["functions"]["objects"]["density"] = 1.0
        raw["max_count"] = 2
        field = parse_field_definition(raw, "asteroid_belt")

        self.assertEqual(len(generate_field_objects(field, self._object_assets())), 2)

    def test_highway_passage_clearance_suppresses_generated_objects(self):
        raw = self._definition()
        raw["position"] = {"x": 0.0, "y": 0.0, "z": 0.0}
        raw["rotation_degrees"] = {"heading": 0.0, "pitch": 0.0, "roll": 0.0}
        raw["size"] = {"x": 30.0, "y": 30.0, "z": 30.0}
        field = parse_field_definition(raw, "asteroid_belt")
        samples = tuple((value, 0, 0) for value in range(-40_000, 40_001, 1000))
        objects = generate_field_objects(
            field, self._object_assets(), ((samples, 5_000),)
        )

        self.assertGreater(len(objects), 0)
        for item in objects:
            x, y, z = (round(value * 1000) for value in item.position)
            self.assertGreaterEqual(y * y + z * z, 7_000 * 7_000)

    def test_invalid_field_contract_is_rejected(self):
        raw = self._definition()
        raw["seed"] = -1
        with self.assertRaisesRegex(FieldDefinitionError, "seed"):
            parse_field_definition(raw, "asteroid_belt")

        raw = self._definition()
        raw["functions"]["objects"]["assets"][0]["asset_id"] = "../object"
        with self.assertRaisesRegex(FieldDefinitionError, "asset_id"):
            parse_field_definition(raw, "asteroid_belt")

    def test_nebula_presentation_is_grouped_and_removable(self):
        field = parse_field_definition(self._definition(), "asteroid_belt")
        scene = NodePath("scene")
        node = create_field_nebula(scene, field)

        self.assertEqual(node.getName(), "field-nebula-asteroid_belt")
        self.assertEqual(node.getNumChildren(), 9)
        node.removeNode()
        self.assertEqual(scene.getNumChildren(), 0)
        scene.removeNode()


if __name__ == "__main__":
    unittest.main()
