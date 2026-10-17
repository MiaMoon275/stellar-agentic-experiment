import json
import tempfile
import unittest
from pathlib import Path

from game.asset_loader import (
    AssetLoadError,
    load_asset_definition,
    load_asteroid_definition,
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
                    "schema_version": 2,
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

    def test_asteroid_asset_and_map_instances_load_with_real_resources(self) -> None:
        project_root = Path(__file__).resolve().parents[1]

        asteroid = load_asteroid_definition(project_root, "asteroid_mk1")
        map_definition = load_map_definition(project_root, "sol")

        self.assertEqual(asteroid.model_path.name, "Asteroid-Mk1.obj")
        self.assertEqual(asteroid.textures["diffuse"].name, "Asteroid-Mk1.png")
        self.assertEqual(asteroid.materials["mtl"].name, "Asteroid-Mk1.mtl")
        self.assertEqual(asteroid.configs["damage"]["maximum_shield"], 0.0)
        self.assertEqual(asteroid.configs["damage"]["maximum_hull"], 100.0)
        self.assertEqual(asteroid.configs["collision_radius"], 5.0)
        self.assertNotIn("maximum_energy_units", asteroid.configs)
        self.assertEqual(len(map_definition.asteroids), 10)
        self.assertEqual(len({item.instance_id for item in map_definition.asteroids}), 10)
        self.assertEqual({item.asset_id for item in map_definition.asteroids}, {"asteroid_mk1"})
        self.assertEqual(
            map_definition.asteroids[0].position,
            (18, 20, 0),
        )

    def test_map_v1_remains_compatible_and_invalid_asteroid_instances_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            map_path = root / "assets/sols/test_map/map.json"
            map_path.parent.mkdir(parents=True)
            definition = {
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
            }
            map_path.write_text(json.dumps(definition), encoding="utf-8")
            self.assertEqual(load_map_definition(root, "test_map").asteroids, ())

            definition["schema_version"] = 2
            definition["asteroids"] = [
                {"instance_id": "asteroid_001", "asset_id": "missing_asteroid", "position": {"x": 0, "y": 0, "z": 0}},
                {"instance_id": "asteroid_001", "asset_id": "missing_asteroid", "position": {"x": 1, "y": 0, "z": 0}},
            ]
            map_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "nicht gefunden"):
                load_map_definition(root, "test_map")

            definition["asteroids"] = [
                {"instance_id": "asteroid_001", "asset_id": "missing_asteroid", "position": {"x": 0, "y": 0, "z": 0}},
                {"instance_id": "asteroid_001", "asset_id": "missing_asteroid", "position": {"x": 1, "y": 0, "z": 0}},
            ]
            asteroid_path = root / "assets/asteroids/missing_asteroid/asteroid.json"
            asteroid_path.parent.mkdir(parents=True)
            for resource in (
                "content/models/test.obj",
                "content/textures/test.png",
                "content/materials/test.mtl",
            ):
                resource_path = root / resource
                resource_path.parent.mkdir(parents=True, exist_ok=True)
                resource_path.write_text("", encoding="utf-8")
            asteroid_path.write_text(
                json.dumps(
                    {
                        "id": "missing_asteroid",
                        "name": "Test Asteroid",
                        "asset_type": "asteroid",
                        "schema_version": 1,
                        "model": "content/models/test.obj",
                        "textures": {"diffuse": "content/textures/test.png"},
                        "materials": {"mtl": "content/materials/test.mtl"},
                        "configs": {
                            "collision_radius": 2.0,
                            "damage": {"maximum_shield": 0.0, "maximum_hull": 10.0},
                        },
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(AssetLoadError, "Doppelte Asteroiden-instance_id"):
                load_map_definition(root, "test_map")

            definition["asteroids"] = [
                {"instance_id": "asteroid_001", "asset_id": "missing_asteroid", "position": {"x": "0", "y": 0, "z": 0}}
            ]
            map_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "Asteroidenposition"):
                load_map_definition(root, "test_map")

    def test_asteroid_asset_rejects_invalid_damage_and_missing_resources(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            asset_path = root / "assets/asteroids/test_asteroid/asteroid.json"
            asset_path.parent.mkdir(parents=True)
            for resource in (
                "content/models/test.obj",
                "content/textures/test.png",
                "content/materials/test.mtl",
            ):
                resource_path = root / resource
                resource_path.parent.mkdir(parents=True, exist_ok=True)
                resource_path.write_text("", encoding="utf-8")
            definition = {
                "id": "test_asteroid",
                "name": "Test Asteroid",
                "asset_type": "asteroid",
                "schema_version": 1,
                "model": "content/models/test.obj",
                "textures": {"diffuse": "content/textures/test.png"},
                "materials": {"mtl": "content/materials/test.mtl"},
                "configs": {
                    "collision_radius": 2.0,
                    "damage": {"maximum_shield": 0.0, "maximum_hull": 10.0},
                },
            }
            asset_path.write_text(json.dumps(definition), encoding="utf-8")
            self.assertEqual(load_asteroid_definition(root, "test_asteroid").id, "test_asteroid")

            definition["configs"]["maximum_energy_units"] = 12.0
            asset_path.write_text(json.dumps(definition), encoding="utf-8")
            self.assertEqual(
                load_asteroid_definition(root, "test_asteroid").configs["maximum_energy_units"],
                12.0,
            )
            definition["configs"]["maximum_energy_units"] = -1.0
            asset_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "maximum_energy_units"):
                load_asteroid_definition(root, "test_asteroid")
            definition["configs"].pop("maximum_energy_units")

            definition["configs"]["damage"]["maximum_shield"] = 1.0
            asset_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "maximum_shield"):
                load_asteroid_definition(root, "test_asteroid")

            definition["configs"]["damage"]["maximum_shield"] = 0.0
            definition["configs"]["damage"]["maximum_hull"] = 0.0
            asset_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "maximum_hull"):
                load_asteroid_definition(root, "test_asteroid")

            definition["configs"]["damage"]["maximum_hull"] = 10.0
            definition["model"] = "content/models/missing.obj"
            asset_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "Modell fehlt"):
                load_asteroid_definition(root, "test_asteroid")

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
        self.assertEqual(ship.schema_version, 2)
        self.assertEqual(len(ship.modules), 5)
        self.assertEqual(ship.modules[0].module_id, blaster.id)
        self.assertEqual(ship.model_path.name, "Interceptor-Mk1.obj")
        self.assertEqual(ship.materials["mtl"].name, "Interceptor-Mk1.mtl")
        self.assertEqual(blaster.model_path.name, "Blaster-Mk1.obj")
        self.assertEqual(blaster.textures["diffuse"].name, "Blaster-Mk1.png")
        self.assertEqual(blaster.materials["mtl"].name, "Blaster-Mk1.mtl")
        self.assertEqual(blaster.configs["effect_id"], "blaster_pulse")
        self.assertEqual(blaster.schema_version, 2)
        self.assertEqual(blaster.configs["level"], 1)
        self.assertEqual(blaster.configs["shield_damage"], 12.0)
        self.assertEqual(blaster.configs["hull_damage"], 12.0)
        self.assertEqual(blaster.configs["energy_per_shot"], 5.0)
        self.assertEqual(blaster.sounds["fire"].name, "laserSmall_000.ogg")
        booster = load_asset_definition(project_root, "booster_mk1", "module")
        self.assertEqual(booster.schema_version, 1)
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
            "level": 1,
            "shield_damage": 12.0,
            "hull_damage": 12.0,
            "projectile_speed": 220.0,
            "range": 900.0,
            "projectile_lifetime": 4.5,
            "firing_cone_angle": 30.0,
            "energy_per_shot": 0.0,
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
            "level": 1,
            "shield_damage": 12.0,
            "hull_damage": 12.0,
            "projectile_speed": 220.0,
            "range": 900.0,
            "projectile_lifetime": 4.5,
            "firing_cone_angle": 30.0,
            "energy_per_shot": 0.0,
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

    def test_weapon_schema_rejects_legacy_damage_fields_and_invalid_level(self) -> None:
        valid_configs = {
            "effect_id": "test_effect",
            "level": 1,
            "fire_rate": 3.0,
            "shield_damage": 12.0,
            "hull_damage": 12.0,
            "projectile_speed": 220.0,
            "range": 900.0,
            "projectile_lifetime": 4.5,
            "firing_cone_angle": 30.0,
            "energy_per_shot": 0.0,
        }
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            self._write_weapon_asset(root, valid_configs)
            definition_path = root / "assets/ships/modules/test_weapon/module.json"
            definition = json.loads(definition_path.read_text(encoding="utf-8"))
            definition["schema_version"] = 1
            definition_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "schema_version 2"):
                load_asset_definition(root, "test_weapon", "module")

            definition["schema_version"] = 2
            definition["configs"]["level"] = 1.5
            definition_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "level"):
                load_asset_definition(root, "test_weapon", "module")

            definition["configs"]["damage"] = 12.0
            definition_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "damage"):
                load_asset_definition(root, "test_weapon", "module")

    def test_invalid_weapon_values_are_rejected(self) -> None:
        valid_configs = {
            "effect_id": "test_effect",
            "fire_rate": 3.0,
            "level": 1,
            "shield_damage": 12.0,
            "hull_damage": 12.0,
            "projectile_speed": 220.0,
            "range": 900.0,
            "projectile_lifetime": 4.5,
            "firing_cone_angle": 30.0,
            "energy_per_shot": 0.0,
        }
        for field, value in (("fire_rate", 0), ("firing_cone_angle", 181), ("shield_damage", 10**500)):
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
                        "schema_version": 2,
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

    def test_optional_ship_recovery_is_validated_and_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            for resource in (
                "content/models/example.obj",
                "content/textures/example.png",
                "content/materials/example.mtl",
                "content/models/example.anchors.json",
            ):
                resource_path = root / resource
                resource_path.parent.mkdir(parents=True, exist_ok=True)
                resource_path.write_text("{}", encoding="utf-8")
            definition = {
                "id": "example_ship",
                "name": "Example Ship",
                "asset_type": "ship",
                "schema_version": 2,
                "model": "content/models/example.obj",
                "textures": {"diffuse": "content/textures/example.png"},
                "materials": {"mtl": "content/materials/example.mtl"},
                "anchors": "content/models/example.anchors.json",
                "modules": [{"anchor_id": "slot_01", "module_id": "example_module"}],
                "configs": {
                    "capacities": {"maximum_energy_units": 10.0, "maximum_cargo_units": 0.0}
                },
            }
            definition_path = root / "assets/ships/example_ship/ship.json"
            definition_path.parent.mkdir(parents=True)
            definition_path.write_text(json.dumps(definition), encoding="utf-8")
            loaded = load_asset_definition(root, "example_ship", "ship")
            self.assertNotIn("recovery", loaded.configs)

            definition["configs"]["recovery"] = {
                "energy_regeneration_rate": 2.0,
                "shield_regeneration_rate": 0.5,
            }
            definition_path.write_text(json.dumps(definition), encoding="utf-8")
            loaded = load_asset_definition(root, "example_ship", "ship")
            self.assertEqual(loaded.configs["recovery"]["energy_regeneration_rate"], 2.0)

            definition["configs"]["recovery"]["shield_regeneration_rate"] = -1.0
            definition_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "shield_regeneration_rate"):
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
                        "schema_version": 2,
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
