import json
import tempfile
import unittest
from pathlib import Path

from game.asset_loader import (
    AssetLoadError,
    load_asset_definition,
    load_map_definition,
    load_weapon_effect_definition,
)


class AssetLoaderTests(unittest.TestCase):
    @staticmethod
    def _write_weapon_asset(root: Path, configs: dict) -> None:
        definition_path = root / "assets/ships/modules/test_weapon/module.json"
        definition_path.parent.mkdir(parents=True)
        resources = {
            "content/models/test.obj": "",
            "content/textures/test.png": "",
            "content/materials/test.mtl": "",
            "content/models/test.module.json": "{}",
            "content/sounds/test.ogg": "test sound",
        }
        for resource, contents in resources.items():
            resource_path = root / resource
            resource_path.parent.mkdir(parents=True, exist_ok=True)
            resource_path.write_text(contents, encoding="utf-8")
        effect_path = root / "assets/weapon_effects/test_effect/effect.json"
        effect_path.parent.mkdir(parents=True)
        effect_path.write_text(
            json.dumps(
                {
                    "id": "test_effect",
                    "name": "Test Effect",
                    "asset_type": "weapon_effect",
                    "schema_version": 1,
                    "effect_type": "energy_projectile",
                    "visual": {
                        "shape": "orb",
                        "color": [0.2, 0.8, 1.0, 1.0],
                        "size": 0.4,
                        "glow_intensity": 1.5,
                        "trail": {
                            "enabled": True,
                            "duration_seconds": 0.02,
                            "width_pixels": 2.0,
                            "color": [0.2, 0.8, 1.0, 1.0],
                        },
                    },
                }
            ),
            encoding="utf-8",
        )
        definition_path.write_text(
            json.dumps(
                {
                    "id": "test_weapon",
                    "name": "Test Weapon",
                    "asset_type": "module",
                    "schema_version": 1,
                    "model": "content/models/test.obj",
                    "textures": {"diffuse": "content/textures/test.png"},
                    "materials": {"mtl": "content/materials/test.mtl"},
                    "module_type": "weapon_forward",
                    "mount_metadata": "content/models/test.module.json",
                    "sounds": {"fire": "content/sounds/test.ogg"},
                    "configs": configs,
                }
            ),
            encoding="utf-8",
        )

    def test_start_map_loads_empty_contents_and_skybox(self) -> None:
        project_root = Path(__file__).resolve().parents[1]

        map_definition = load_map_definition(project_root, "sol")

        self.assertEqual(map_definition.galaxy_position, (0, 0))
        self.assertIsNone(map_definition.faction_id)
        self.assertEqual(
            (map_definition.fields, map_definition.stargates, map_definition.stations, map_definition.highways),
            ((), (), (), ()),
        )
        self.assertEqual(
            map_definition.skybox_path,
            project_root / "content/textures/skyboxes/purple-glow.png",
        )

    def test_map_rejects_missing_skybox_resource(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            map_path = root / "assets/sols/test_map/map.json"
            map_path.parent.mkdir(parents=True)
            map_path.write_text(
                json.dumps(
                    {
                        "id": "test_map",
                        "name": "Test Map",
                        "asset_type": "map",
                        "schema_version": 1,
                        "faction_id": None,
                        "visible_by_default": True,
                        "galaxy_position": {"x": 0, "y": 0},
                        "fields": [],
                        "stargates": [],
                        "stations": [],
                        "highways": [],
                        "skybox": "content/textures/missing.png",
                    }
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(AssetLoadError, "Skybox fehlt"):
                load_map_definition(root, "test_map")

    def test_existing_ship_and_module_definitions_load_by_id(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        ship = load_asset_definition(project_root, "interceptor_mk1", "ship")
        blaster = load_asset_definition(project_root, "blaster_mk1", "module")

        self.assertEqual(ship.name, "Interceptor-Mk1")
        self.assertEqual(len(ship.modules), 5)
        self.assertEqual(ship.modules[0].module_id, blaster.id)
        self.assertEqual(ship.model_path.name, "Interceptor-Mk1.obj")
        self.assertEqual(ship.materials["mtl"].name, "Interceptor-Mk1.mtl")
        self.assertEqual(blaster.model_path.name, "Blaster-Mk1.obj")
        self.assertEqual(blaster.textures["diffuse"].name, "Blaster-Mk1.png")
        self.assertEqual(blaster.materials["mtl"].name, "Blaster-Mk1.mtl")
        self.assertEqual(blaster.configs["effect_id"], "blaster_pulse")
        self.assertEqual(blaster.sounds["fire"].name, "laserSmall_000.ogg")
        booster = load_asset_definition(project_root, "booster_mk1", "module")
        self.assertEqual(booster.sounds["engine_loop"].name, "thrusterFire_000.ogg")
        with self.assertRaises(TypeError):
            ship.configs["flight"] = {}

    def test_weapon_effect_assets_have_distinct_valid_visual_definitions(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        blaster = load_weapon_effect_definition(project_root, "blaster_pulse")
        sentinel = load_weapon_effect_definition(project_root, "sentinel_burst")

        self.assertEqual(blaster.effect_type, "energy_projectile")
        self.assertEqual(blaster.visual["shape"], "orb")
        self.assertEqual(blaster.visual["muzzle_flash"]["lifetime_seconds"], 0.055)
        self.assertEqual(blaster.visual["impacts"]["shield"]["shape"], "ring")
        self.assertGreater(blaster.visual["impacts"]["destruction"]["growth_scale"], 1.0)
        self.assertEqual(sentinel.visual["shape"], "diamond")
        self.assertEqual(sentinel.visual["trail"]["segments"], 12)
        self.assertNotEqual(blaster.visual["color"], sentinel.visual["color"])

    def test_missing_weapon_effect_reference_is_rejected(self) -> None:
        valid_configs = {
            "effect_id": "missing_effect",
            "fire_rate": 3.0,
            "damage": 12.0,
            "damage_type": "energy",
            "projectile_speed": 220.0,
            "range": 900.0,
            "projectile_lifetime": 4.5,
            "firing_cone_angle": 30.0,
        }
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            self._write_weapon_asset(root, valid_configs)

            with self.assertRaisesRegex(AssetLoadError, "Schusseffekt 'missing_effect' nicht gefunden"):
                load_asset_definition(root, "test_weapon", "module")

    def test_module_without_optional_sound_block_remains_compatible(self) -> None:
        valid_configs = {
            "effect_id": "test_effect",
            "fire_rate": 3.0,
            "damage": 12.0,
            "damage_type": "energy",
            "projectile_speed": 220.0,
            "range": 900.0,
            "projectile_lifetime": 4.5,
            "firing_cone_angle": 30.0,
        }
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            self._write_weapon_asset(root, valid_configs)
            definition_path = root / "assets/ships/modules/test_weapon/module.json"
            definition = json.loads(definition_path.read_text(encoding="utf-8"))
            definition.pop("sounds")
            definition_path.write_text(json.dumps(definition), encoding="utf-8")

            module = load_asset_definition(root, "test_weapon", "module")

            self.assertEqual(dict(module.sounds), {})

    def test_weapon_fire_rate_and_firing_cone_are_separate_config_values(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        expected_cones = {"blaster_mk1": 30.0, "sentinel_mk1": 120.0}
        for asset_id, expected_cone in expected_cones.items():
            weapon = load_asset_definition(project_root, asset_id, "module")
            self.assertEqual(weapon.configs["fire_rate"], 3.0)
            self.assertEqual(weapon.configs["firing_cone_angle"], expected_cone)
            self.assertNotEqual(weapon.configs["fire_rate"], weapon.configs["firing_cone_angle"])

    def test_invalid_weapon_values_are_rejected(self) -> None:
        valid_configs = {
            "effect_id": "test_effect",
            "fire_rate": 3.0,
            "damage": 12.0,
            "damage_type": "energy",
            "projectile_speed": 220.0,
            "range": 900.0,
            "projectile_lifetime": 4.5,
            "firing_cone_angle": 30.0,
        }
        for field, value in (("fire_rate", 0), ("firing_cone_angle", 181), ("damage", 10**500)):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as temporary_directory:
                configs = dict(valid_configs)
                configs[field] = value
                root = Path(temporary_directory)
                self._write_weapon_asset(root, configs)
                with self.assertRaisesRegex(AssetLoadError, field):
                    load_asset_definition(root, "test_weapon", "module")

    def test_missing_required_field_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            definition_path = root / "assets/ships/example_ship/ship.json"
            definition_path.parent.mkdir(parents=True)
            definition_path.write_text(
                json.dumps(
                    {
                        "id": "example_ship",
                        "name": "Example Ship",
                        "asset_type": "ship",
                        "schema_version": 1,
                        "model": "content/models/example.obj",
                        "anchors": "content/models/example.anchors.json",
                        "modules": [{"anchor_id": "slot_01", "module_id": "example_module"}],
                        "configs": {},
                    }
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(AssetLoadError, "textures"):
                load_asset_definition(root, "example_ship", "ship")

    def test_missing_model_reference_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            definition_path = root / "assets/ships/example_ship/ship.json"
            definition_path.parent.mkdir(parents=True)
            definition_path.write_text(
                json.dumps(
                    {
                        "id": "example_ship",
                        "name": "Example Ship",
                        "asset_type": "ship",
                        "schema_version": 1,
                        "model": "content/models/missing.obj",
                        "textures": {"diffuse": "content/textures/missing.png"},
                        "materials": {"mtl": "content/materials/missing.mtl"},
                        "anchors": "content/models/example.anchors.json",
                        "modules": [{"anchor_id": "slot_01", "module_id": "example_module"}],
                        "configs": {},
                    }
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(AssetLoadError, "Modell fehlt"):
                load_asset_definition(root, "example_ship", "ship")

    def test_unknown_asset_id_is_reported(self) -> None:
        with self.assertRaisesRegex(AssetLoadError, "nicht gefunden"):
            load_asset_definition(Path(__file__).resolve().parents[1], "missing_ship", "ship")


if __name__ == "__main__":
    unittest.main()
