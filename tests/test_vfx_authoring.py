import json
import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "map-editor"))

from game.asset_loader import AssetLoadError, load_weapon_effect_definition
from vfx_asset_editor import VFXAssetEditor, default_weapon_visual
from vfx_asset_state import (
    delete_weapon_effect_asset,
    discover_weapon_effect_assets,
    save_weapon_effect_asset_atomic,
    validate_weapon_effect_asset_data,
    weapon_effect_references,
)


def _visual() -> dict:
    path = ROOT / "assets" / "weapon_effects" / "blaster_pulse" / "effect.json"
    return json.loads(path.read_text(encoding="utf-8"))["visual"]


def _write_module(root: Path, module_id: str, module_type: str, effect_id: str) -> None:
    path = root / "assets" / "ships" / "modules" / module_id / "module.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "id": module_id,
        "asset_type": "module",
        "module_type": module_type,
        "configs": {"effect_id": effect_id},
    }), encoding="utf-8")


class WeaponEffectAuthoringTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.project_root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def test_new_default_visual_is_valid_and_discoverable_after_save(self):
        visual = default_weapon_visual()
        value = validate_weapon_effect_asset_data(
            self.project_root, "new_projectile", "New Projectile", visual
        )
        self.assertEqual(value["schema_version"], 1)
        path = save_weapon_effect_asset_atomic(
            self.project_root, "new_projectile", "New Projectile", visual
        )
        loaded = load_weapon_effect_definition(self.project_root, "new_projectile")
        self.assertEqual(loaded.id, "new_projectile")
        self.assertEqual(loaded.visual["emitters"][0]["id"], "core")
        self.assertEqual(
            discover_weapon_effect_assets(self.project_root),
            (("new_projectile",), ()),
        )
        self.assertEqual(path.name, "effect.json")

    def test_validation_rejects_invalid_metadata_and_effect_fields(self):
        with self.assertRaisesRegex(ValueError, "Effect-ID"):
            validate_weapon_effect_asset_data(
                self.project_root, "../bad", "Bad", default_weapon_visual()
            )
        visual = default_weapon_visual()
        visual["events"]["muzzle_flash"]["fade_power"] = 10
        with self.assertRaises(AssetLoadError):
            validate_weapon_effect_asset_data(
                self.project_root, "bad_effect", "Bad", visual
            )

    def test_failed_atomic_save_preserves_previous_asset_and_cleans_temp(self):
        path = save_weapon_effect_asset_atomic(
            self.project_root, "pulse", "Pulse", _visual()
        )
        original = path.read_bytes()
        with patch("vfx_asset_state.os.replace", side_effect=OSError("disk error")):
            with self.assertRaisesRegex(OSError, "atomically"):
                save_weapon_effect_asset_atomic(
                    self.project_root, "pulse", "Changed", _visual(),
                    previous_id="pulse",
                )
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(tuple(path.parent.glob(".effect-*.tmp")), ())

    def test_referenced_weapon_effect_cannot_be_renamed_or_deleted(self):
        save_weapon_effect_asset_atomic(
            self.project_root, "pulse", "Pulse", _visual()
        )
        _write_module(self.project_root, "blaster_test", "weapon_forward", "pulse")
        self.assertEqual(
            weapon_effect_references(self.project_root, "pulse"), ("blaster_test",)
        )
        with self.assertRaisesRegex(ValueError, "blaster_test"):
            save_weapon_effect_asset_atomic(
                self.project_root, "renamed_pulse", "Pulse", _visual(),
                previous_id="pulse",
            )
        with self.assertRaisesRegex(ValueError, "blaster_test"):
            delete_weapon_effect_asset(self.project_root, "pulse")
        self.assertTrue(
            (self.project_root / "assets" / "weapon_effects" / "pulse" / "effect.json").is_file()
        )

    def test_unreferenced_effect_can_be_renamed_and_deleted(self):
        save_weapon_effect_asset_atomic(
            self.project_root, "pulse", "Pulse", _visual()
        )
        renamed = save_weapon_effect_asset_atomic(
            self.project_root, "renamed_pulse", "Pulse", _visual(),
            previous_id="pulse",
        )
        self.assertTrue(renamed.is_file())
        self.assertFalse(
            (self.project_root / "assets" / "weapon_effects" / "pulse" / "effect.json").exists()
        )
        delete_weapon_effect_asset(self.project_root, "renamed_pulse")
        self.assertFalse(renamed.exists())

    def test_engine_module_does_not_count_as_weapon_effect_reference(self):
        save_weapon_effect_asset_atomic(
            self.project_root, "shared_id", "Shared ID", _visual()
        )
        _write_module(self.project_root, "booster_test", "engine", "shared_id")
        self.assertEqual(weapon_effect_references(self.project_root, "shared_id"), ())
        delete_weapon_effect_asset(self.project_root, "shared_id")

    def test_discovery_reports_invalid_effect_assets(self):
        asset_path = (
            self.project_root
            / "assets"
            / "weapon_effects"
            / "broken"
            / "effect.json"
        )
        asset_path.parent.mkdir(parents=True)
        asset_path.write_text(json.dumps({"id": "broken"}), encoding="utf-8")
        self.assertEqual(discover_weapon_effect_assets(self.project_root)[0], ())
        self.assertIn("Ungültige Schusseffekt-Definition", discover_weapon_effect_assets(
            self.project_root
        )[1][0])

    def test_preview_shots_use_latest_visual_and_preview_speed_only(self):
        editor = object.__new__(VFXAssetEditor)
        lens = SimpleNamespace(getFilmSize=lambda: SimpleNamespace(x=24.0))
        editor.preview_camera = SimpleNamespace(
            node=lambda: SimpleNamespace(getLens=lambda: lens)
        )
        editor.shooting_renderer = Mock()
        editor.shooting_renderer.start.side_effect = [object(), object()]
        editor.flash_manager = Mock()
        editor._preview_visual = {
            "revision": 1,
            "events": {"muzzle_flash": {"enabled": False}},
        }
        editor._preview_speed = 125.0
        editor._preview_rate = 4.0
        editor._preview_sequence = 0
        editor._preview_time = 2.0
        editor._preview_shots = []
        editor._spawn_muzzle_flash = Mock()

        editor._spawn_preview_shot()
        editor._preview_visual["revision"] = 2
        editor._preview_speed = 300.0
        editor._spawn_preview_shot()

        first, second = editor.shooting_renderer.start.call_args_list
        self.assertEqual(first.args[0]["revision"], 1)
        self.assertEqual(first.args[4], 125.0)
        self.assertLess(first.args[2].x, 0.0)
        self.assertEqual(tuple(first.args[3]), (1.0, 0.0, 0.0))
        self.assertEqual(second.args[0]["revision"], 2)
        self.assertEqual(second.args[4], 300.0)
        self.assertIsNot(first.args[0], editor._preview_visual)
        self.assertEqual(
            [record["speed"] for record in editor._preview_shots],
            [125.0, 300.0],
        )
        self.assertEqual(editor._preview_rate, 4.0)
        self.assertAlmostEqual(
            editor._preview_shots[0]["flight_seconds"], 24.0 * 0.92 / 125.0
        )

    def test_existing_shooting_effects_are_listed_when_editor_opens(self):
        save_weapon_effect_asset_atomic(
            self.project_root, "blaster_test", "Blaster Test", _visual()
        )
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display is unavailable: {error}")
        root.withdraw()
        try:
            with patch.object(VFXAssetEditor, "_create_preview"), patch.object(
                VFXAssetEditor, "_dispose_preview"
            ):
                editor = VFXAssetEditor(root, self.project_root, Mock())
                self.assertEqual(editor.asset_ids, ("blaster_test",))
                self.assertEqual(editor.asset_list.size(), 1)
                self.assertEqual(editor.asset_list.get(0), "blaster_test")
                editor.projectile_speed_var.set("bad")
                editor.shot_rate_var.set("4")
                self.assertIn("Projectile speed", editor._preview_error)
                editor.projectile_speed_var.set("20")
                self.assertEqual(editor._preview_error, "")
                self.assertEqual(editor._preview_height, 6.0)
                editor.preview_height_var.set("3")
                self.assertEqual(editor._preview_height, 3.0)
                self.assertFalse(editor._is_dirty())
                editor._close(confirm=False)
        finally:
            root.destroy()

    def test_invalid_visual_stops_new_preview_shots_without_stopping_rendering(self):
        editor = object.__new__(VFXAssetEditor)
        editor._closed = False
        editor._preview_time = 0.0
        editor._preview_rate = 3.0
        editor._next_shot_time = 0.0
        editor._preview_error = ""
        editor._validation_error = "Invalid emitter size"
        editor._input_errors = {}
        editor._preview_shots = []
        editor._spawn_preview_shot = Mock()
        editor.flash_manager = Mock()
        editor.shooting_renderer = Mock()
        editor.preview_camera = None
        task = SimpleNamespace(cont="continue")

        self.assertEqual(editor._step_preview(task), "continue")

        editor._spawn_preview_shot.assert_not_called()
        editor.shooting_renderer.render.assert_called_once_with(None)
        self.assertGreater(editor._next_shot_time, editor._preview_time)

    def test_preview_cleanup_releases_panda_resources_once(self):
        editor = object.__new__(VFXAssetEditor)
        camera = Mock()
        renderer = Mock()
        flash_manager = Mock()
        scene = Mock()
        editor.window = Mock()
        editor.panda_base = SimpleNamespace(
            taskMgr=Mock(),
            graphicsEngine=Mock(),
            camList=[camera],
        )
        editor._closed = False
        editor._preview_task_name = "preview"
        editor._resize_job = "resize"
        editor.shooting_renderer = renderer
        editor.flash_manager = flash_manager
        editor.preview_window = object()
        editor.preview_camera = camera
        editor.preview_scene = scene

        editor._dispose_preview()
        editor._dispose_preview()

        editor.panda_base.taskMgr.remove.assert_called_once_with(
            "preview"
        )
        renderer.cleanup.assert_called_once_with()
        flash_manager.cleanup.assert_called_once_with()
        editor.panda_base.graphicsEngine.removeWindow.assert_called_once()
        camera.removeNode.assert_called_once_with()
        scene.removeNode.assert_called_once_with()
        self.assertEqual(editor.panda_base.camList, [])
        self.assertTrue(editor._closed)


if __name__ == "__main__":
    unittest.main()
