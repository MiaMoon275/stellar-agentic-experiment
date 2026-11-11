import json
import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from tkinter import ttk
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "map-editor"))

from vfx_asset_editor import (
    _EMITTER,
    _VISUAL_SPEC,
    VFXAssetEditor,
    default_emitter_visual,
)
from vfx_asset_state import (
    delete_emitter_effect_asset,
    discover_emitter_effect_assets,
    emitter_effect_references,
    save_emitter_effect_asset_atomic,
    validate_emitter_effect_asset_data,
)

from game.asset_loader import AssetLoadError, load_emitter_effect_definition


def _visual() -> dict:
    path = ROOT / "assets" / "emitter_effects" / "blaster_pulse" / "effect.json"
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


class EmitterEffectAuthoringTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.project_root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def test_new_default_visual_is_valid_and_discoverable_after_save(self):
        visual = default_emitter_visual()
        value = validate_emitter_effect_asset_data(
            self.project_root, "new_projectile", "New Projectile", visual
        )
        self.assertEqual(value["schema_version"], 1)
        path = save_emitter_effect_asset_atomic(
            self.project_root, "new_projectile", "New Projectile", visual
        )
        loaded = load_emitter_effect_definition(self.project_root, "new_projectile")
        self.assertEqual(loaded.id, "new_projectile")
        self.assertEqual(loaded.visual["emitters"][0]["id"], "core")
        self.assertEqual(
            discover_emitter_effect_assets(self.project_root),
            (("new_projectile",), ()),
        )
        self.assertEqual(path.name, "effect.json")

    def test_generic_visual_without_weapon_profiles_round_trips(self):
        visual = default_emitter_visual()
        visual.pop("header")
        visual.pop("events")

        save_emitter_effect_asset_atomic(
            self.project_root, "thruster_only", "Thruster Only", visual
        )
        loaded = load_emitter_effect_definition(self.project_root, "thruster_only")

        self.assertNotIn("header", loaded.visual)
        self.assertNotIn("events", loaded.visual)
        self.assertEqual(loaded.visual["emitters"][0]["id"], visual["emitters"][0]["id"])

    def test_validation_rejects_invalid_metadata_and_effect_fields(self):
        with self.assertRaisesRegex(ValueError, "Effect-ID"):
            validate_emitter_effect_asset_data(
                self.project_root, "../bad", "Bad", default_emitter_visual()
            )
        visual = default_emitter_visual()
        visual["events"]["muzzle_flash"]["fade_power"] = 10
        with self.assertRaises(AssetLoadError):
            validate_emitter_effect_asset_data(
                self.project_root, "bad_effect", "Bad", visual
            )

    def test_failed_atomic_save_preserves_previous_asset_and_cleans_temp(self):
        path = save_emitter_effect_asset_atomic(
            self.project_root, "pulse", "Pulse", _visual()
        )
        original = path.read_bytes()
        with (
            patch("vfx_asset_state.os.replace", side_effect=OSError("disk error")),
            self.assertRaisesRegex(OSError, "atomically"),
        ):
            save_emitter_effect_asset_atomic(
                self.project_root, "pulse", "Changed", _visual(),
                previous_id="pulse",
            )
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(tuple(path.parent.glob(".effect-*.tmp")), ())

    def test_referenced_emitter_effect_cannot_be_renamed_or_deleted(self):
        save_emitter_effect_asset_atomic(
            self.project_root, "pulse", "Pulse", _visual()
        )
        _write_module(self.project_root, "blaster_test", "weapon_forward", "pulse")
        self.assertEqual(
            emitter_effect_references(self.project_root, "pulse"), ("blaster_test",)
        )
        with self.assertRaisesRegex(ValueError, "blaster_test"):
            save_emitter_effect_asset_atomic(
                self.project_root, "renamed_pulse", "Pulse", _visual(),
                previous_id="pulse",
            )
        with self.assertRaisesRegex(ValueError, "blaster_test"):
            delete_emitter_effect_asset(self.project_root, "pulse")
        self.assertTrue(
            (self.project_root / "assets" / "emitter_effects" / "pulse" / "effect.json").is_file()
        )

    def test_unreferenced_effect_can_be_renamed_and_deleted(self):
        save_emitter_effect_asset_atomic(
            self.project_root, "pulse", "Pulse", _visual()
        )
        renamed = save_emitter_effect_asset_atomic(
            self.project_root, "renamed_pulse", "Pulse", _visual(),
            previous_id="pulse",
        )
        self.assertTrue(renamed.is_file())
        self.assertFalse(
            (self.project_root / "assets" / "emitter_effects" / "pulse" / "effect.json").exists()
        )
        delete_emitter_effect_asset(self.project_root, "renamed_pulse")
        self.assertFalse(renamed.exists())

    def test_engine_module_reference_prevents_effect_deletion(self):
        save_emitter_effect_asset_atomic(
            self.project_root, "shared_id", "Shared ID", _visual()
        )
        _write_module(self.project_root, "booster_test", "engine", "shared_id")
        self.assertEqual(emitter_effect_references(self.project_root, "shared_id"), ("booster_test",))
        with self.assertRaisesRegex(ValueError, "booster_test"):
            delete_emitter_effect_asset(self.project_root, "shared_id")

    def test_discovery_reports_invalid_effect_assets(self):
        asset_path = (
            self.project_root
            / "assets"
            / "emitter_effects"
            / "broken"
            / "effect.json"
        )
        asset_path.parent.mkdir(parents=True)
        asset_path.write_text(json.dumps({"id": "broken"}), encoding="utf-8")
        self.assertEqual(discover_emitter_effect_assets(self.project_root)[0], ())
        self.assertIn("Ungültige Emitter-Effekt-Definition", discover_emitter_effect_assets(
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

    def test_existing_emitter_effects_are_listed_when_editor_opens(self):
        save_emitter_effect_asset_atomic(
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


class VFXConfigurationLayoutTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display is unavailable: {error}")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.editor = object.__new__(VFXAssetEditor)
        self.editor.visual = default_emitter_visual()
        self.editor._expanded_sections = {}
        self.editor._visual_changed = Mock()
        self.editor.form_scroll = SimpleNamespace(content=ttk.Frame(self.root))
        self.editor._rebuild_form()

    def widgets(self, parent=None):
        if parent is None:
            parent = self.editor.form_scroll.content
        for child in parent.winfo_children():
            yield child
            yield from self.widgets(child)

    def button(self, text):
        return next(
            widget for widget in self.widgets()
            if isinstance(widget, ttk.Button) and widget.cget("text") == text
        )

    def test_sections_are_lazy_and_expansion_preserves_asset_data(self):
        before = json.dumps(self.editor.visual, sort_keys=True)
        initial_count = len(list(self.widgets()))
        self.assertEqual([
            widget.cget("text") for widget in self.widgets()
            if isinstance(widget, ttk.Checkbutton)
        ], ["Random range", "Random range", "Bind to source"])
        while True:
            closed = [
                widget for widget in self.widgets()
                if isinstance(widget, ttk.Button)
                and str(widget.cget("text")).startswith("[+]")
            ]
            if not closed:
                break
            for button in closed:
                button.invoke()
        self.assertGreater(len(list(self.widgets())), initial_count * 2)
        self.assertEqual(json.dumps(self.editor.visual, sort_keys=True), before)
        self.editor._visual_changed.assert_not_called()
        self.button("[-] Events").invoke()
        self.editor._rebuild_form()
        self.button("[+] Events")
        self.assertEqual(json.dumps(self.editor.visual, sort_keys=True), before)

    def test_add_remove_optional_setting_is_separate_from_collapsing(self):
        self.button("[+] Motion").invoke()
        motion = self.button("[-] Motion").master
        choice = next(
            widget for widget in self.widgets(motion)
            if isinstance(widget, ttk.Combobox)
        )
        choice.set(_EMITTER["fields"]["offset"]["label"])
        add = next(
            widget for widget in self.widgets(motion)
            if isinstance(widget, ttk.Button)
            and widget.cget("text") == "Add setting"
        )
        add.invoke()
        emitter = self.editor.visual["emitters"][0]
        self.assertEqual(emitter["offset"], [0.0, 0.0, 0.0])
        self.button("[-] Motion").invoke()
        self.assertIn("offset", emitter)
        self.button("[+] Motion").invoke()
        motion = self.button("[-] Motion").master
        remove = next(
            widget for widget in self.widgets(motion)
            if isinstance(widget, ttk.Button) and widget.cget("text") == "Remove"
        )
        remove.invoke()
        self.assertNotIn("offset", emitter)
        self.assertEqual(self.editor._visual_changed.call_count, 2)

    def test_emitter_controls_cover_schema_and_new_emitters_open(self):
        emitter_path = ("emitters", 0)
        captured = []
        self.editor._build_section = lambda parent, title, key, build, **kwargs: (
            build(parent)
        )
        self.editor._build_fields = lambda parent, data, spec, path: (
            captured.extend(spec["fields"])
        )
        self.editor._build_object_fields(
            self.editor.form_scroll.content,
            self.editor.visual["emitters"][0], _EMITTER, emitter_path,
        )
        visible = {
            key for key in _EMITTER["fields"]
            if self.editor._field_visible(
                self.editor.visual["emitters"][0], key, emitter_path
            )
        }
        self.assertEqual(set(captured), visible)
        self.assertEqual(len(captured), len(visible))
        self.editor._rebuild_form = Mock()
        self.editor._add_array_item(
            ("emitters",), _VISUAL_SPEC["fields"]["emitters"]
        )
        self.assertEqual(len(self.editor.visual["emitters"]), 2)
        self.assertTrue(self.editor._expanded_sections[("emitters", 1)])

    def test_basic_tab_is_small_and_advanced_form_is_lazy(self):
        self.editor.basic_scroll = SimpleNamespace(content=ttk.Frame(self.root))
        self.editor._advanced_built = False
        for child in self.editor.form_scroll.content.winfo_children():
            child.destroy()
        self.editor._rebuild_form()
        basic_widgets = list(self.widgets(self.editor.basic_scroll.content))
        advanced_widgets = list(self.widgets(self.editor.form_scroll.content))
        self.assertTrue(basic_widgets)
        self.assertFalse(advanced_widgets)
        labels = [
            widget.cget("text") for widget in basic_widgets
            if isinstance(widget, ttk.Label)
        ]
        self.assertIn(
            "Start with the main emitter's shape, size, lifetime and color. "
            "Additional emitters and detailed controls are in Advanced.",
            labels,
        )
        self.assertTrue(any(
            isinstance(widget, ttk.Combobox)
            and tuple(widget.cget("values")) == tuple(_EMITTER["fields"]["shape"]["values"])
            for widget in basic_widgets
        ))
        self.editor._advanced_built = True
        self.editor._rebuild_form()
        self.assertTrue(list(self.widgets(self.editor.form_scroll.content)))


if __name__ == "__main__":
    unittest.main()
