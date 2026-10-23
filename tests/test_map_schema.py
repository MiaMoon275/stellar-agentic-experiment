import copy
import unittest

from game.map_schema import (
    MapSchemaError,
    parse_map_document,
    serialize_map_document,
)


class MapSchemaTests(unittest.TestCase):
    @staticmethod
    def _map_data() -> dict:
        return {
            "id": "sol",
            "name": "Sol",
            "asset_type": "map",
            "schema_version": 3,
            "faction_id": None,
            "visible_by_default": True,
            "galaxy_position": {"x": 0, "y": 0, "z": 1},
            "fields": [],
            "stargates": [],
            "stations": [],
            "objects": [
                {
                    "instance_id": "asteroid_a",
                    "asset_id": "asteroid_mk1",
                    "position": {"x": 1.0, "y": 2.0, "z": 3.0},
                    "rotation_degrees": {"heading": 0.0, "pitch": 0.0, "roll": 0.0},
                }
            ],
            "highways": [
                {
                    "instance_id": "highway_a",
                    "gate_asset_id": "gate_placeholder",
                    "max_speed": 800.0,
                    "acceleration": 20.0,
                    "gates": [
                        {
                            "instance_id": "gate_a",
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "rotation_degrees": {"heading": 0.0, "pitch": 0.0, "roll": 0.0},
                        },
                        {
                            "instance_id": "gate_b",
                            "position": {"x": 100.0, "y": 0.0, "z": 0.0},
                            "rotation_degrees": {"heading": 180.0, "pitch": 0.0, "roll": 0.0},
                        },
                    ],
                }
            ],
            "skybox": "content/textures/skyboxes/purple-glow.png",
        }

    def test_parse_and_serialize_preserve_stable_instance_ids(self) -> None:
        document = parse_map_document(self._map_data(), expected_id="sol")
        serialized = serialize_map_document(document)
        reloaded = parse_map_document(serialized)

        self.assertEqual(reloaded, document)
        self.assertEqual(reloaded.highways[0].gates[0].instance_id, "gate_a")
        self.assertEqual(reloaded.galaxy_position, (0, 0, 1))

    def test_gate_ids_do_not_depend_on_route_order(self) -> None:
        data = self._map_data()
        data["highways"][0]["gates"].reverse()

        document = parse_map_document(data)

        self.assertEqual(
            tuple(gate.instance_id for gate in document.highways[0].gates),
            ("gate_b", "gate_a"),
        )

    def test_rejects_legacy_schema_and_non_integer_xyz(self) -> None:
        data = self._map_data()
        data["schema_version"] = 2
        with self.assertRaisesRegex(MapSchemaError, "schema_version"):
            parse_map_document(data)

    def test_rejects_legacy_asteroids_key_and_roundtrips_generic_transform(self) -> None:
        data = self._map_data()
        data["objects"][0]["rotation_degrees"] = {
            "heading": 15.0, "pitch": -20.0, "roll": 30.0,
        }
        document = parse_map_document(data)
        serialized = serialize_map_document(document)
        self.assertNotIn("asteroids", serialized)
        self.assertEqual(serialized["objects"][0]["rotation_degrees"], data["objects"][0]["rotation_degrees"])
        legacy = self._map_data()
        legacy["asteroids"] = legacy.pop("objects")
        with self.assertRaises(MapSchemaError):
            parse_map_document(legacy)

        data = self._map_data()
        data["galaxy_position"]["z"] = 1.5
        with self.assertRaisesRegex(MapSchemaError, "galaxy_position"):
            parse_map_document(data)

    def test_rejects_duplicate_ids_and_invalid_route_geometry(self) -> None:
        data = self._map_data()
        data["highways"][0]["gates"][0]["instance_id"] = "asteroid_a"
        with self.assertRaisesRegex(MapSchemaError, "Doppelte map-lokale Instanz-ID"):
            parse_map_document(data)

        data = self._map_data()
        data["highways"][0]["gates"][1]["position"] = copy.deepcopy(
            data["highways"][0]["gates"][0]["position"]
        )
        with self.assertRaisesRegex(MapSchemaError, "Geometrie"):
            parse_map_document(data)

    def test_highway_clearance_margin_roundtrips_and_rejects_invalid_values(self) -> None:
        data = self._map_data()
        data["highways"][0]["field_clearance_margin"] = 4.5
        document = parse_map_document(data)
        self.assertEqual(document.highways[0].field_clearance_margin, 4.5)
        self.assertEqual(
            parse_map_document(serialize_map_document(document)), document
        )
        for invalid in (-1.0, True, float("inf")):
            data["highways"][0]["field_clearance_margin"] = invalid
            with self.subTest(invalid=invalid):
                with self.assertRaisesRegex(MapSchemaError, "field_clearance_margin"):
                    parse_map_document(data)

    def test_map_field_instances_store_transform_size_and_seed(self) -> None:
        data = self._map_data()
        data["fields"] = [{
            "instance_id": "belt_instance",
            "asset_id": "asteroid_belt",
            "position": {"x": 500, "y": 0, "z": 0},
            "rotation_degrees": {"heading": 12, "pitch": 0, "roll": 0},
            "size": {"x": 500, "y": 400, "z": 300},
            "seed": 20261021,
            "object_max_count": 120,
            "object_spacing": 25,
            "object_area": 0.75,
            "nebula_intensity_area": 0.7,
        }]
        document = parse_map_document(data)
        field = document.fields[0]
        self.assertEqual(field.instance_id, "belt_instance")
        self.assertEqual(field.asset_id, "asteroid_belt")
        self.assertEqual(field.position, (500, 0, 0))
        self.assertEqual(field.size, (500, 400, 300))
        self.assertEqual(field.seed, 20261021)
        self.assertEqual(field.object_max_count, 120)
        self.assertEqual(field.object_spacing, 25)
        self.assertEqual(field.object_area, 0.75)
        self.assertEqual(field.nebula_intensity_area, 0.7)
        self.assertEqual(parse_map_document(serialize_map_document(document)), document)

        for object_area in (0.1, 1.0):
            endpoint_data = copy.deepcopy(data)
            endpoint_data["fields"][0]["object_area"] = object_area
            endpoint_document = parse_map_document(endpoint_data)
            self.assertEqual(endpoint_document.fields[0].object_area, object_area)
            self.assertEqual(
                parse_map_document(serialize_map_document(endpoint_document)),
                endpoint_document,
            )

        data["fields"][0] = {
            "instance_id": "belt_instance",
            "asset_id": "asteroid_belt",
            "position": {"x": 0, "y": 0, "z": 0},
            "rotation_degrees": {"heading": 0, "pitch": 0, "roll": 0},
            "size": {"x": 1, "y": 1, "z": 1},
            "seed": 1,
        }
        defaults = parse_map_document(data).fields[0]
        self.assertEqual(defaults.object_max_count, 500)
        self.assertIsNone(defaults.object_spacing)
        self.assertEqual(defaults.object_area, 0.75)
        self.assertEqual(defaults.nebula_intensity_area, 0.7)
        default_roundtrip = parse_map_document(
            serialize_map_document(parse_map_document(data))
        )
        self.assertEqual(default_roundtrip, parse_map_document(data))

        for key, invalid in (
            ("object_max_count", 0),
            ("object_max_count", True),
            ("object_spacing", -1),
            ("object_area", 0.099999),
            ("object_area", 1.000001),
            ("object_area", float("nan")),
            ("object_area", float("inf")),
            ("object_area", float("-inf")),
            ("object_area", True),
            ("nebula_intensity_area", -0.1),
            ("nebula_intensity_area", 1),
        ):
            invalid_data = copy.deepcopy(data)
            invalid_data["fields"][0][key] = invalid
            with self.subTest(key=key, invalid=invalid):
                with self.assertRaisesRegex(
                    MapSchemaError, f"fields\\[0\\]\\.{key}"
                ):
                    parse_map_document(invalid_data)

        for legacy_key in ("max_count", "spacing"):
            legacy_data = copy.deepcopy(data)
            legacy_data["fields"][0][legacy_key] = 5
            with self.subTest(legacy_key=legacy_key):
                with self.assertRaisesRegex(MapSchemaError, "Field-Instanz"):
                    parse_map_document(legacy_data)

        data["fields"] = ["asteroid_belt"]
        with self.assertRaisesRegex(MapSchemaError, "Field-Instanz"):
            parse_map_document(data)

        data["fields"][0] = {
            "instance_id": "asteroid_a",
            "asset_id": "asteroid_belt",
            "position": {"x": 0, "y": 0, "z": 0},
            "rotation_degrees": {"heading": 0, "pitch": 0, "roll": 0},
            "size": {"x": 1, "y": 1, "z": 1},
            "seed": 1,
        }
        with self.assertRaisesRegex(MapSchemaError, "Doppelte map-lokale Instanz-ID"):
            parse_map_document(data)


if __name__ == "__main__":
    unittest.main()
