import json
import tempfile
import unittest
from pathlib import Path

from game.asset_loader import AssetLoadError, load_asset_definition


class AssetLoaderTests(unittest.TestCase):
    def test_existing_ship_and_module_definitions_load_by_id(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        ship = load_asset_definition(project_root, "interceptor_mk1", "ship")
        blaster = load_asset_definition(project_root, "blaster_mk1", "module")

        self.assertEqual(ship.name, "Interceptor-Mk1")
        self.assertEqual(len(ship.modules), 5)
        self.assertEqual(ship.modules[0].module_id, blaster.id)
        self.assertEqual(ship.model_path.name, "Interceptor-Mk1.obj")
        self.assertEqual(blaster.model_path.name, "Blaster-Mk1.obj")
        self.assertEqual(blaster.textures["diffuse"].name, "Blaster-Mk1.png")
        with self.assertRaises(TypeError):
            ship.configs["flight"] = {}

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
