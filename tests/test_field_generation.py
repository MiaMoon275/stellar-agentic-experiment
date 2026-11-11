import unittest
from dataclasses import replace
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from panda3d.core import LQuaternionf, NodePath, Vec3

from game.field_generation import (
    _CANDIDATE_ATTEMPTS_PER_SLOT,
    _CONSECUTIVE_FAILED_SLOT_LIMIT,
    _RANDOM_SCALE,
    FieldDefinitionError,
    _build_highway_segment_index,
    _inside_highway_corridor,
    _rotate_fixed,
    _stream,
    _weighted_choice,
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
            "schema_version": 2,
            "functions": {
                "objects": {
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
    def _field(cls, instance_updates=None):
        asset = parse_field_asset(cls._definition(), "asteroid_belt")
        instance = MapFieldInstance(
            "asteroid_belt",
            "asteroid_belt",
            (12.0, -8.0, 3.0),
            (25.0, -10.0, 5.0),
            (30.0, 20.0, 12.0),
            982451653,
            object_spacing=5.0,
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
            tuple(
                f"field_asteroid_belt_slot_{slot:04d}"
                for slot in (0, 1, 2, 3, 4, 6, 8, 13, 23, 27, 92, 184)
            ),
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
                (25.843, -5.353, 1.071),
                (48.553, -10.0, 5.0),
                0.973007,
                "99d44eb130435f699f20f7bfdeb1c890062247dbeda0d2560f3ce94d1727f9c3",
            ),
        )

    def test_field_outputs_are_independent_of_generation_order(self):
        base = self._field(instance_updates={"object_max_count": 12})
        first_field = replace(base, id="belt_one")
        second_field = replace(base, id="belt_two", seed=base.seed + 1)
        assets = self._object_assets()

        first_then_second = {
            first_field.id: generate_field_objects(first_field, assets),
            second_field.id: generate_field_objects(second_field, assets),
        }
        second_then_first = {
            second_field.id: generate_field_objects(second_field, assets),
            first_field.id: generate_field_objects(first_field, assets),
        }

        self.assertEqual(first_then_second, second_then_first)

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

    def test_map_field_configuration_defaults_and_validation(self):
        asset = parse_field_asset(self._definition(), "asteroid_belt")
        field = self._field()
        self.assertFalse(hasattr(asset, "object_max_count"))
        self.assertFalse(hasattr(asset, "object_spacing_mm"))
        self.assertEqual(field.object_area, Decimal("0.75"))
        self.assertEqual(field.nebula_intensity_area, Decimal("0.7"))
        self.assertEqual(field.object_max_count, 500)
        self.assertEqual(field.object_spacing_mm, 5000)
        with self.assertRaisesRegex(FieldDefinitionError, "object_spacing"):
            self._field(instance_updates={"object_spacing": None})
        millimeter_spacing = self._field(
            instance_updates={"object_spacing": 0.0001}
        )
        self.assertEqual(millimeter_spacing.object_spacing_mm, 1)
        high_falloff_start = self._field(
            instance_updates={"nebula_intensity_area": 0.9999999}
        )
        self.assertEqual(
            high_falloff_start.nebula_intensity_area, Decimal("0.999999")
        )

        for value in (0.1, 1.0):
            with self.subTest(object_area=value):
                endpoint_field = self._field(instance_updates={
                    "object_area": value,
                    "object_max_count": 8,
                    "size": (120.0, 80.0, 60.0),
                })
                self.assertEqual(
                    endpoint_field.object_area, Decimal(str(value))
                )

        for key, value in (
            ("object_max_count", 0),
            ("object_max_count", True),
            ("object_spacing", -1),
            ("object_area", 0),
            ("object_area", 0.099999),
            ("object_area", 1.000001),
            ("object_area", float("nan")),
            ("object_area", float("inf")),
            ("object_area", float("-inf")),
            ("object_area", True),
            ("nebula_intensity_area", -0.1),
            ("nebula_intensity_area", 1),
        ):
            with self.subTest(key=key, value=value), self.assertRaises(
                FieldDefinitionError
            ):
                self._field(instance_updates={key: value})

        raw = self._definition()
        for legacy_setting in ("max_count", "object_max_count"):
            raw = self._definition()
            raw[legacy_setting] = 500
            with (
                self.subTest(legacy_setting=legacy_setting),
                self.assertRaisesRegex(
                    FieldDefinitionError, "unerwartete oder fehlende"
                ),
            ):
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

    def test_object_area_endpoints_generate_deterministic_contained_bodies(self):
        for object_area in (0.1, 1.0):
            for rotation, size in (
                ((0.0, 0.0, 0.0), (80.0, 80.0, 80.0)),
                ((0.0, 0.0, 0.0), (120.0, 80.0, 60.0)),
                ((25.0, -10.0, 5.0), (120.0, 80.0, 60.0)),
            ):
                with self.subTest(object_area=object_area, rotation=rotation):
                    field = self._field(instance_updates={
                        "object_area": object_area,
                        "object_max_count": 8,
                        "object_spacing": 0.0,
                        "rotation_degrees": rotation,
                        "size": size,
                    })
                    generated = generate_field_objects(
                        field, self._object_assets()
                    )
                    self.assertGreater(len(generated), 0)
                    self.assertEqual(
                        generated,
                        generate_field_objects(field, self._object_assets()),
                    )

                    orientation = LQuaternionf()
                    orientation.setHpr(Vec3(*rotation))
                    inverse = orientation.conjugate()
                    minimum_axis = min(field.size)
                    for item in generated:
                        local = inverse.xform(Vec3(*(
                            item.position[axis] - field.position[axis]
                            for axis in range(3)
                        )))
                        normalized_radius = sum(
                            (local[axis] / field.size[axis]) ** 2
                            for axis in range(3)
                        ) ** 0.5
                        body_radius = 2.0 * item.scale_multiplier + 0.002
                        self.assertLessEqual(
                            normalized_radius + body_radius / minimum_axis,
                            object_area + 0.0001,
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
            instance_updates={
                "object_max_count": 2,
                "size": (1000.0, 1000.0, 1000.0),
            },
        )

        self.assertEqual(len(generate_field_objects(field, self._object_assets())), 2)

    def test_requested_count_fills_feasible_low_target_and_spreads_candidates(self):
        field = self._field(instance_updates={
            "object_max_count": 8,
            "size": (120.0, 80.0, 60.0),
            "object_spacing": 2.0,
        })
        generated = generate_field_objects(field, self._object_assets())
        orientation = LQuaternionf()
        orientation.setHpr(Vec3(*field.rotation_degrees))
        inverse = orientation.conjugate()
        normalized_radii = []
        for item in generated:
            local = inverse.xform(Vec3(*(
                item.position[axis] - field.position[axis] for axis in range(3)
            )))
            normalized_radii.append(sum(
                (local[axis] / field.size[axis]) ** 2 for axis in range(3)
            ) ** 0.5)

        self.assertEqual(len(generated), 8)
        self.assertGreater(max(normalized_radii), 0.5)

    def test_high_target_fills_beyond_the_old_volume_estimate(self):
        field = self._field(instance_updates={
            "object_max_count": 100,
            "size": (30.0, 20.0, 12.0),
        })

        generated = generate_field_objects(field, self._object_assets())

        self.assertGreater(len(generated), 4)
        self.assertLessEqual(len(generated), field.object_max_count)

    def test_rejected_slots_do_not_bias_asset_or_scale_choice(self):
        definition = self._definition()
        definition["functions"]["objects"]["assets"] = [
            {
                "asset_id": "small",
                "weight": 1,
                "minimum_scale": 0.5,
                "maximum_scale": 1.5,
            },
            {
                "asset_id": "too_large",
                "weight": 1,
                "minimum_scale": 1.0,
                "maximum_scale": 1.0,
            },
        ]
        asset = parse_field_asset(definition, "asteroid_belt")
        instance = MapFieldInstance(
            "asteroid_belt", "asteroid_belt", (0, 0, 0), (0, 0, 0),
            (20, 20, 20), 12345, object_max_count=100, object_spacing=0,
        )
        field = instantiate_field(asset, instance)
        object_assets = {
            "small": SimpleNamespace(configs={"collision_radius": 0.25, "scale": 1}),
            "too_large": SimpleNamespace(configs={"collision_radius": 100, "scale": 1}),
        }
        generated = generate_field_objects(field, object_assets)
        generated_by_slot = {
            int(item.instance_id.rsplit("_", 1)[1]): item for item in generated
        }
        expected_later_small_slot = None
        for slot in range(_CONSECUTIVE_FAILED_SLOT_LIMIT):
            choice = _weighted_choice(
                _stream(field.seed, field.id, f"slot:{slot}:asset"),
                field.object_choices,
            )
            if choice.asset_id == "small":
                expected_later_small_slot = slot
                if slot > 0:
                    break

        self.assertIsNotNone(expected_later_small_slot)
        self.assertIn(expected_later_small_slot, generated_by_slot)
        for slot, item in generated_by_slot.items():
            expected_choice = _weighted_choice(
                _stream(field.seed, field.id, f"slot:{slot}:asset"),
                field.object_choices,
            )
            scale_low = int(expected_choice.minimum_scale * _RANDOM_SCALE)
            scale_high = int(expected_choice.maximum_scale * _RANDOM_SCALE)
            expected_scale = (
                scale_low + _stream(
                    field.seed, field.id, f"slot:{slot}:scale"
                ).below(scale_high - scale_low + 1)
            ) / _RANDOM_SCALE
            self.assertEqual(item.asset_id, expected_choice.asset_id)
            self.assertEqual(item.scale_multiplier, expected_scale)
        self.assertTrue(any(slot > 0 for slot in generated_by_slot))

    def test_saturation_uses_a_deterministic_failed_slot_budget(self):
        field = self._field(instance_updates={"object_max_count": 50_000})
        with patch(
            "game.field_generation._inside_highway_corridor",
            return_value=True,
        ) as corridor_check:
            first = generate_field_objects(field, self._object_assets())
            first_work = corridor_check.call_count
        with patch(
            "game.field_generation._inside_highway_corridor",
            return_value=True,
        ) as corridor_check:
            second = generate_field_objects(field, self._object_assets())
            second_work = corridor_check.call_count

        expected_work = (
            _CONSECUTIVE_FAILED_SLOT_LIMIT * _CANDIDATE_ATTEMPTS_PER_SLOT
        )
        self.assertEqual(first, ())
        self.assertEqual(first, second)
        self.assertEqual(first_work, expected_work)
        self.assertEqual(second_work, expected_work)

    def test_spacing_enforces_minimum_gap_between_collision_surfaces(self):
        field = self._field(instance_updates={
            "size": (120.0, 100.0, 80.0),
            "object_spacing": 25.0,
            "rotation_degrees": (25.0, -10.0, 5.0),
        })
        generated = generate_field_objects(field, self._object_assets())

        self.assertGreater(len(generated), 1)
        for index, first in enumerate(generated):
            for second in generated[index + 1:]:
                center_distance = sum(
                    (first.position[axis] - second.position[axis]) ** 2
                    for axis in range(3)
                ) ** 0.5
                clearance = (
                    2.0 * first.scale_multiplier
                    + 2.0 * second.scale_multiplier
                    + 25.0
                )
                self.assertGreaterEqual(center_distance + 0.001, clearance)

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
            _x, y, z = (round(value * 1000) for value in item.position)
            radius_mm = round(2_000 * item.scale_multiplier)
            self.assertGreaterEqual(
                y * y + z * z, (5_000 + radius_mm) ** 2
            )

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
        raw["functions"]["objects"]["spacing"] = 5.0
        with self.assertRaisesRegex(FieldDefinitionError, "objects"):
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
