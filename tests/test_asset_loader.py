import json
import tempfile
import unittest
from pathlib import Path

from game.asset_loader import AssetLoadError, load_asset_definition


class AssetLoaderTests(unittest.TestCase):
    @staticmethod
    def _write_weapon_asset(root: Path, configs: dict) -> None:
        definition_path = root / "assets/ships/modules/test_weapon/module.json"
        definition_path.parent.mkdir(parents=True)
        resources = {
            "models/test.obj": "",
            "textures/test.png": "",
            "materials/test.mtl": "",
            "models/test.module.json": "{}",
        }
        for resource, contents in resources.items():
            resource_path = root / resource
            resource_path.parent.mkdir(parents=True, exist_ok=True)
            resource_path.write_text(contents, encoding="utf-8")
        definition_path.write_text(
            json.dumps(
                {
                    "id": "test_weapon",
                    "name": "Test Weapon",
                    "asset_type": "module",
                    "schema_version": 1,
                    "model": "models/test.obj",
                    "textures": {"diffuse": "textures/test.png"},
                    "materials": {"mtl": "materials/test.mtl"},
                    "module_type": "weapon_forward",
                    "mount_metadata": "models/test.module.json",
                    "configs": configs,
                }
            ),
            encoding="utf-8",
        )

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
        with self.assertRaises(TypeError):
            ship.configs["flight"] = {}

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
            "effect": {"type": "energy_projectile"},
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
                        "model": "models/example.obj",
                        "anchors": "models/example.anchors.json",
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
                        "model": "models/missing.obj",
                        "textures": {"diffuse": "textures/missing.png"},
                        "materials": {"mtl": "materials/missing.mtl"},
                        "anchors": "models/example.anchors.json",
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
