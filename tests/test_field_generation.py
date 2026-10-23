import unittest
from dataclasses import replace
from decimal import Decimal
from types import SimpleNamespace

from panda3d.core import LQuaternionf, NodePath, Vec3

from game.field_generation import (
    FieldDefinitionError,
    _build_highway_segment_index,
    _inside_highway_corridor,
    _rotate_fixed,
    generate_field_objects,
    instantiate_field,
    parse_field_asset,
)
from game.map_presentation import (
    create_nebula_noise_texture,
    create_nebula_volume_node,
    create_nebula_volume_shader,
)
from game.map_schema import MapFieldInstance


class FieldGenerationTests(unittest.TestCase):
    @staticmethod
    def _definition(**updates):
        value = {
            "id": "asteroid_belt",
            "name": "Asteroid Belt",
            "asset_type": "field",
            "schema_version": 1,
            "max_count": 500,
            "functions": {
                "objects": {
                    "spacing": 5.0,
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

    @classmethod
    def _field(cls, asset_updates=None, instance_updates=None):
        asset_data = cls._definition(**(asset_updates or {}))
        asset = parse_field_asset(asset_data, "asteroid_belt")
        instance = MapFieldInstance(
            "asteroid_belt",
            "asteroid_belt",
            (12.0, -8.0, 3.0),
            (25.0, -10.0, 5.0),
            (30.0, 20.0, 12.0),
            982451653,
        )
        return instantiate_field(asset, replace(instance, **(instance_updates or {})))

    @staticmethod
    def _object_assets():
        return {
            "asteroid_mk1": SimpleNamespace(
                configs={"collision_radius": 2.0, "scale": 1.0}
            )
        }

    def test_fixed_seed_reproduces_all_generated_properties(self):
        field = self._field()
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
                (15.292, -4.749, -1.514),
                (48.553, -10.0, 5.0),
                0.973007,
                "c5335aa37ca0f8f255af4800b0795013615ae0460e30cdfb9107f35758ab06af",
            ),
        )

    def test_position_distribution_respects_rotated_ellipsoid(self):
        for rotation in ((0.0, 0.0, 0.0), (25.0, -10.0, 5.0), (-65.0, 30.0, -40.0)):
            with self.subTest(rotation=rotation):
                field = self._field(instance_updates={"rotation_degrees": rotation})
                objects = generate_field_objects(field, self._object_assets())
                orientation = LQuaternionf()
                orientation.setHpr(Vec3(*rotation))
                inverse = orientation.conjugate()

                self.assertGreater(len(objects), 0)
                for item in objects:
                    local = inverse.xform(Vec3(*(
                        item.position[axis] - field.position[axis] for axis in range(3)
                    )))
                    normalized_radius_squared = sum(
                        (local[axis] / field.size[axis]) ** 2 for axis in range(3)
                    )
                    self.assertLessEqual(normalized_radius_squared, 0.75 ** 2)
                    self.assertEqual(item.rotation_degrees[1:], field.rotation_degrees[1:])
                    self.assertNotEqual(item.position, field.position)

    def test_optional_areas_default_and_validate(self):
        asset = parse_field_asset(self._definition(), "asteroid_belt")
        field = self._field()
        self.assertEqual(asset.object_area, Decimal("0.75"))
        self.assertEqual(asset.nebula_intensity_area, Decimal("0.7"))
        self.assertEqual(field.object_area, Decimal("0.75"))
        self.assertEqual(field.nebula_intensity_area, Decimal("0.7"))

        for key, value in (
            ("object_area", 0),
            ("object_area", 1),
            ("object_area", 0.0000001),
            ("nebula_intensity_area", -0.1),
            ("nebula_intensity_area", 1),
            ("nebula_intensity_area", 0.9999999),
        ):
            with self.subTest(key=key, value=value):
                raw = self._definition()
                raw[key] = value
                with self.assertRaises(FieldDefinitionError):
                    parse_field_asset(raw, "asteroid_belt")

        raw = self._definition()
        raw["functions"].pop("nebula")
        raw["nebula_intensity_area"] = 0.7
        with self.assertRaisesRegex(FieldDefinitionError, "nebula"):
            parse_field_asset(raw, "asteroid_belt")

    def test_complete_object_bodies_fit_within_anisotropic_object_area(self):
        field = self._field(instance_updates={
            "rotation_degrees": (25.0, -10.0, 5.0),
            "size": (30.0, 20.0, 12.0),
        })
        objects = generate_field_objects(field, self._object_assets())
        orientation = LQuaternionf()
        orientation.setHpr(Vec3(*field.rotation_degrees))
        inverse = orientation.conjugate()
        minimum_axis = min(field.size)
        self.assertGreater(len(objects), 0)
        for item in objects:
            local = inverse.xform(Vec3(*(
                item.position[axis] - field.position[axis] for axis in range(3)
            )))
            normalized_radius = sum(
                (local[axis] / field.size[axis]) ** 2 for axis in range(3)
            ) ** 0.5
            body_radius = 2.0 * item.scale_multiplier
            self.assertLessEqual(
                normalized_radius + body_radius / minimum_axis,
                float(field.object_area) + 0.0001,
            )

    def test_zero_rotation_preserves_coordinates(self):
        for point in ((1000, 0, 0), (0, 1000, 0), (0, 0, 1000), (1234, -5678, 9012)):
            with self.subTest(point=point):
                self.assertEqual(_rotate_fixed(point, (0, 0, 0)), point)

    def test_fixed_rotation_matches_panda_nebula_orientation(self):
        for rotation in (
            (90, 0, 0), (0, 90, 0), (0, 0, 90),
            (25, -10, 5), (-65, 30, -40), (180, -90, 270),
        ):
            orientation = LQuaternionf()
            orientation.setHpr(Vec3(*rotation))
            for point in ((1000, 0, 0), (0, 2000, 0), (0, 0, 3000), (1234, -5678, 9012)):
                with self.subTest(rotation=rotation, point=point):
                    actual = _rotate_fixed(point, tuple(angle * 1000 for angle in rotation))
                    expected = orientation.xform(Vec3(*point))
                    for axis in range(3):
                        self.assertAlmostEqual(actual[axis], expected[axis], delta=0.51)

    def test_count_respects_field_maximum(self):
        field = self._field(
            asset_updates={"max_count": 2},
            instance_updates={"size": (1000.0, 1000.0, 1000.0)},
        )

        self.assertEqual(len(generate_field_objects(field, self._object_assets())), 2)

    def test_highway_passage_clearance_suppresses_generated_objects(self):
        field = self._field(instance_updates={
            "position": (0.0, 0.0, 0.0),
            "rotation_degrees": (0.0, 0.0, 0.0),
            "size": (30.0, 30.0, 30.0),
        })
        samples = tuple((value, 0, 0) for value in range(-40_000, 40_001, 1000))
        objects = generate_field_objects(
            field, self._object_assets(), ((samples, 5_000),)
        )

        self.assertGreater(len(objects), 0)
        for item in objects:
            x, y, z = (round(value * 1000) for value in item.position)
            self.assertGreaterEqual(y * y + z * z, 7_000 * 7_000)

    def test_highway_spatial_index_matches_full_corridor_scan(self):
        highways = (
            (
                tuple((value * 1000, value * 500, value * -250) for value in range(-40, 41)),
                5000,
            ),
        )
        index = _build_highway_segment_index(highways, 3000)
        points = (
            (0, 0, 0),
            (9000, 4500, -2250),
            (12_000, 0, 0),
            (0, 9_000, 0),
            (110_000, 110_000, 110_000),
            (-39_000, -19_500, 9750),
        )
        for point in points:
            for radius in (0, 1000, 3000):
                with self.subTest(point=point, radius=radius):
                    self.assertEqual(
                        _inside_highway_corridor(point, radius, highways),
                        _inside_highway_corridor(point, radius, highways, index),
                    )

    def test_invalid_field_contract_is_rejected(self):
        instance = MapFieldInstance(
            "asteroid_belt", "asteroid_belt", (0, 0, 0), (0, 0, 0),
            (1, 1, 1), -1,
        )
        with self.assertRaisesRegex(FieldDefinitionError, "seed"):
            instantiate_field(
                parse_field_asset(self._definition(), "asteroid_belt"), instance
            )

        raw = self._definition()
        raw["functions"]["objects"]["assets"][0]["asset_id"] = "../object"
        with self.assertRaisesRegex(FieldDefinitionError, "asset_id"):
            parse_field_asset(raw, "asteroid_belt")

        raw = self._definition()
        raw["functions"]["objects"]["density"] = raw["functions"]["objects"].pop(
            "spacing"
        )
        with self.assertRaisesRegex(FieldDefinitionError, "spacing"):
            parse_field_asset(raw, "asteroid_belt")

        raw = self._definition()
        raw["position"] = {"x": 0, "y": 0, "z": 0}
        with self.assertRaisesRegex(FieldDefinitionError, "unerwartete oder fehlende"):
            parse_field_asset(raw, "asteroid_belt")

    def test_raymarch_shaders_and_noise_texture_are_created(self):
        from panda3d.core import Shader, Texture

        raymarch = create_nebula_volume_shader()
        noise = create_nebula_noise_texture(8)

        self.assertIsInstance(raymarch, Shader)
        self.assertIsInstance(noise, Texture)
        self.assertEqual(noise.getXSize(), 8)
        self.assertEqual(noise.getYSize(), 8)
        self.assertEqual(noise.getZSize(), 8)

    def test_raymarched_nebula_proxy_uses_map_placement_transform(self):
        field = self._field()
        scene = NodePath("scene")
        proxy = create_nebula_volume_node(
            scene,
            field,
            create_nebula_noise_texture(),
            create_nebula_volume_shader(),
        )
        self.assertEqual(proxy.getName(), "field-nebula-asteroid_belt")
        self.assertEqual(tuple(proxy.getPos(scene)), field.position)
        self.assertEqual(tuple(proxy.getHpr(scene)), field.rotation_degrees)
        self.assertEqual(tuple(proxy.getScale()), field.size)
        self.assertIsNotNone(proxy.getShaderInput("nebulaIntensityArea"))
        proxy.removeNode()
        scene.removeNode()


if __name__ == "__main__":
    unittest.main()
