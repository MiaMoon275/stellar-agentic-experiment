import math
import sys
import tempfile
import tkinter as tk
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from panda3d.core import (
    ButtonThrower,
    KeyboardButton,
    ModifierButtons,
    MouseButton,
    Vec3,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "map-editor"))

from editor import MapEditor
from editor_state import (
    DUPLICATE_DRAG_THRESHOLD,
    EditorState,
    delete_map_objects,
    discover_object_assets,
    discover_skyboxes,
    insert_gate_after,
    is_text_input_focus,
    menu_command_enabled,
    move_map_objects,
    rotate_hpr,
)

from game.map_repository import load_map_catalog
from game.map_schema import MapAsteroid, MapHighway, MapHighwayGate, parse_map_document


class MapEditorWorkflowTests(unittest.TestCase):
    @staticmethod
    def _new_editor():
        editor = object.__new__(MapEditor)
        editor._log = lambda *_args, **_kwargs: None
        editor._log_error = lambda *_args, **_kwargs: None
        editor._viewport_drag = None
        editor._gizmo_drag = None
        editor._rotation_drag = None
        editor._pending_rotation_mode = None
        editor._gizmo_segments = ()
        editor._gizmo_center = None
        editor._gizmo_hover = None
        editor._gizmo_world_geometry = {}
        editor._map_pan_drag = None
        return editor

    @staticmethod
    def _document():
        return parse_map_document({
            "id": "sol",
            "name": "Sol",
            "asset_type": "map",
            "schema_version": 3,
            "faction_id": None,
            "visible_by_default": True,
            "galaxy_position": {"x": 0, "y": 0, "z": 0},
            "fields": [],
            "stargates": [],
            "stations": [],
            "objects": [],
            "highways": [],
        })

    def test_skybox_discovery_refreshes_and_ignores_unsupported_files(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            skybox_dir = root / "content" / "textures" / "skyboxes"
            skybox_dir.mkdir(parents=True)
            (skybox_dir / "one.png").touch()
            (skybox_dir / "ignored.exr").touch()
            self.assertEqual(discover_skyboxes(root), ("content/textures/skyboxes/one.png",))
            (skybox_dir / "two.jpg").touch()
            self.assertEqual(
                discover_skyboxes(root),
                ("content/textures/skyboxes/one.png", "content/textures/skyboxes/two.jpg"),
            )

    def test_f2_uses_only_the_session_last_opened_map(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            editor = self._new_editor()
            editor.state = EditorState(temporary_directory, (self._document(),))
            editor._last_opened_map_id = "sol"
            editor.mode = "map"
            editor._commit_inspector_before_selection = lambda: True
            refreshed = []
            editor._refresh_all = lambda: refreshed.append(True)

            editor._open_last_map()

            self.assertEqual(editor.state.selected_map_id, "sol")
            self.assertEqual(refreshed, [True])

    def test_shortcuts_are_suppressed_for_text_entry_focus(self):
        editor = self._new_editor()
        editor._held_modifier_keys = set()
        editor._last_mouse_modifiers = (False, False)
        called = []
        editor.root = SimpleNamespace(focus_get=lambda: SimpleNamespace(winfo_class=lambda: "TEntry"))
        editor._new_map = lambda: called.append("new")
        event = SimpleNamespace(state=0x4, keysym="n")

        self.assertIsNone(editor._dispatch_shortcut(event))
        self.assertEqual(called, [])
        self.assertTrue(is_text_input_focus(SimpleNamespace(winfo_class=lambda: "Text")))

    def test_pointer_event_logger_handles_widget_path_strings(self):
        editor = self._new_editor()
        logged = []
        editor._log = lambda event, **details: logged.append((event, details))
        event = SimpleNamespace(
            type=tk.EventType.ButtonPress,
            num=1,
            widget=".",
            x_root=20,
            y_root=30,
            state=0,
        )

        editor._log_tk_pointer_event(event)

        self.assertEqual(len(logged), 1)
        self.assertEqual(logged[0][0], "tk_pointer_event")
        self.assertEqual(logged[0][1]["widget_class"], None)
        self.assertEqual(logged[0][1]["widget"], ".")
        self.assertEqual(logged[0][1]["phase"], "press")

    def test_shift_modifier_is_cleared_on_release_and_tracks_both_shift_keys(self):
        editor = self._new_editor()
        editor._held_modifier_keys = set()
        editor._last_mouse_modifiers = (False, False)

        editor._update_keyboard_modifiers("Shift_L", True, 0x1)
        self.assertEqual(editor._last_mouse_modifiers, (False, True))
        editor._update_keyboard_modifiers("Shift_R", True, 0x1)
        editor._update_keyboard_modifiers("Shift_L", False, 0x1)
        self.assertEqual(editor._last_mouse_modifiers, (False, True))
        editor._update_keyboard_modifiers("Shift_R", False, 0x1)
        self.assertEqual(editor._last_mouse_modifiers, (False, False))

    def test_button_thrower_does_not_prefix_events_with_modifiers(self):
        editor = self._new_editor()
        button_thrower = ButtonThrower("test-buttons")
        modifiers = ModifierButtons()
        modifiers.addButton(KeyboardButton.shift())
        modifiers.addButton(KeyboardButton.control())
        button_thrower.setModifierButtons(modifiers)
        editor.buttonThrowers = [SimpleNamespace(node=lambda: button_thrower)]

        editor._disable_button_modifier_prefixes()

        current_modifiers = button_thrower.getModifierButtons()
        self.assertEqual(current_modifiers.getNumButtons(), 0)
        self.assertFalse(current_modifiers.hasButton(KeyboardButton.shift()))
        self.assertFalse(current_modifiers.hasButton(KeyboardButton.control()))

    def test_toplevel_deactivation_clears_keyboard_state(self):
        editor = self._new_editor()
        editor._held_modifier_keys = {"Shift_L"}
        editor._last_mouse_modifiers = (False, True)
        editor._held_camera_keys = {"w"}
        editor._orbit_last = (1.0, 2.0)
        editor._alt_down_sources = {"tk"}
        logged = []
        editor._log = lambda name, **_details: logged.append(name)

        editor._on_toplevel_deactivate(SimpleNamespace())

        self.assertEqual(editor._held_modifier_keys, set())
        self.assertEqual(editor._last_mouse_modifiers, (False, False))
        self.assertEqual(editor._held_camera_keys, set())
        self.assertIsNone(editor._orbit_last)
        self.assertEqual(editor._alt_down_sources, set())
        self.assertEqual(logged, ["window_focus_lost"])

    def test_alt_tap_toggles_rotation_mode_once_without_holding(self):
        editor = self._new_editor()
        editor._alt_down_sources = set()
        editor._rotation_mode = False
        editor._update_gizmo = lambda: None
        editor._update_status = lambda: None

        editor._set_alt_key_state(True, "tk")
        self.assertTrue(editor._rotation_mode)
        editor._set_alt_key_state(True, "panda")
        self.assertTrue(editor._rotation_mode)
        editor._set_alt_key_state(False, "tk")
        self.assertTrue(editor._rotation_mode)
        editor._set_alt_key_state(False, "panda")
        self.assertTrue(editor._rotation_mode)
        editor._set_alt_key_state(True, "panda")
        self.assertFalse(editor._rotation_mode)

    def test_shift_pressed_during_existing_object_drag_arms_copy(self):
        editor = self._new_editor()
        editor._held_modifier_keys = set()
        editor._last_mouse_modifiers = (False, False)
        editor.mouseWatcherNode = SimpleNamespace(
            hasMouse=lambda: True, isButtonDown=lambda _key: True
        )
        editor._mouse_pixel_position = lambda: (12.0, 10.0)
        editor._viewport_drag = {
            "kind": "move",
            "start": (0.0, 10.0),
            "current": (0.0, 10.0),
            "shift": False,
            "selected_ids": ("object_a",),
            "start_positions": {"object_a": Vec3(0, 0, 0)},
        }
        previews = []
        editor._show_object_duplicate_previews = lambda drag: previews.append(drag["selected_ids"])

        editor._update_keyboard_modifiers("Shift_L", True, 0x1)

        self.assertTrue(editor._viewport_drag["shift"])
        self.assertEqual(previews, [("object_a",)])

    def test_shift_drag_from_empty_viewport_arms_copy_of_existing_selection(self):
        class VisualNode:
            def getPos(self, _relative_to):
                return Vec3(1, 2, 3)

        editor = self._new_editor()
        editor.state = SimpleNamespace(
            selected_object_ids=("object_a",),
            selected_object_id="object_a",
        )
        editor.mouseWatcherNode = SimpleNamespace(
            hasMouse=lambda: True, isButtonDown=lambda _key: True
        )
        editor._mouse_pixel_position = lambda: (12.0, 0.0)
        editor._viewport_drag = {
            "kind": "box",
            "start": (0.0, 0.0),
            "current": (0.0, 0.0),
        }
        editor._selected_transform_ids = lambda: ("object_a",)
        editor._visual_nodes = {"object_a": VisualNode()}
        editor._scene_root = object()
        editor.render = object()
        editor._viewport_selection_box = None
        previews = []
        editor._show_object_duplicate_previews = lambda drag: previews.append(drag["selected_ids"])

        editor._arm_shift_copy_drag()

        self.assertEqual(editor._viewport_drag["kind"], "move")
        self.assertTrue(editor._viewport_drag["shift"])
        self.assertEqual(editor._viewport_drag["selected_ids"], ("object_a",))
        self.assertEqual(previews, [("object_a",)])

    def test_holding_shift_without_mouse_drag_does_not_arm_copy(self):
        editor = self._new_editor()
        editor._held_modifier_keys = set()
        editor._last_mouse_modifiers = (False, False)
        editor.mouseWatcherNode = SimpleNamespace(
            hasMouse=lambda: True, isButtonDown=lambda _key: False
        )
        editor._mouse_pixel_position = lambda: (20.0, 10.0)
        editor._viewport_drag = {
            "kind": "move",
            "start": (0.0, 10.0),
            "current": (0.0, 10.0),
            "shift": False,
            "selected_ids": ("object_a",),
            "start_positions": {"object_a": Vec3(0, 0, 0)},
        }
        previews = []
        editor._show_object_duplicate_previews = lambda drag: previews.append(True)

        editor._update_keyboard_modifiers("Shift_L", True, 0x1)

        self.assertFalse(editor._viewport_drag["shift"])
        self.assertEqual(previews, [])

    def test_refresh_all_keeps_unchanged_map_scene_instead_of_rebuilding_it(self):
        document = self._document()
        current = {"document": document}
        editor = self._new_editor()
        editor.mode = "map"
        editor.state = SimpleNamespace(
            selected_map_id="sol",
            get_map=lambda _map_id: current["document"],
        )
        editor._rendered_document = document
        rendered = []
        highlighted = []
        for method in (
            "_refresh_tree", "_draw_galaxy", "_refresh_inspector",
            "_refresh_selection_heading", "_refresh_menu_context", "_update_status",
            "_refresh_grid_for_view",
        ):
            setattr(editor, method, lambda: None)
        editor._render_map = lambda value: rendered.append(value)
        editor._highlight_selected = lambda: highlighted.append(True)

        editor._refresh_all()
        self.assertEqual(rendered, [])
        self.assertEqual(highlighted, [True])

        current["document"] = replace(document, name="Updated")
        editor._refresh_all()
        self.assertEqual(rendered, [current["document"]])

    def test_control_creation_shortcuts_dispatch_to_generic_actions(self):
        editor = self._new_editor()
        editor._held_modifier_keys = set()
        editor._last_mouse_modifiers = (False, False)
        editor.root = SimpleNamespace(focus_get=lambda: None)
        called = []
        editor._add_object = lambda: called.append("object")
        editor._add_highway = lambda: called.append("highway")
        editor._add_gate = lambda: called.append("gate")

        for key, expected in (("A", "object"), ("H", "highway"), ("G", "gate")):
            event = SimpleNamespace(state=0x4, keysym=key)
            self.assertEqual(editor._dispatch_shortcut(event), "break")
            self.assertEqual(called[-1], expected)

    def test_object_menu_action_is_deferred_until_tk_is_idle(self):
        editor = self._new_editor()
        queued = []
        called = []
        editor.root = SimpleNamespace(after_idle=queued.append)
        editor._add_object = lambda: called.append("object")

        editor._add_object_from_menu()

        self.assertEqual(called, [])
        self.assertEqual(len(queued), 1)
        queued[0]()
        self.assertEqual(called, ["object"])

    def test_main_menu_uses_controls_and_keeps_command_and_view_state_wiring(self):
        class FakeWidget:
            def __init__(self, master=None, **options):
                self.master = master
                self.options = options
                self.children = []
                if hasattr(master, "children"):
                    master.children.append(self)

            def pack(self, **_options):
                pass

            def pack_forget(self):
                pass

            def bind(self, *_args, **_kwargs):
                pass

        class FakeRoot(FakeWidget):
            def winfo_children(self):
                return self.children

            def bind_all(self, *_args, **_kwargs):
                pass

        editor = self._new_editor()
        editor.root = FakeRoot()
        editor._active_menu = None
        editor.show_grid = object()
        editor.snap_enabled = object()
        editor.snap_step = object()
        editor.selected_visible = object()
        editor.show_field_preview = object()
        editor.show_field_collisions = object()
        editor.show_field_nebula = object()
        editor.show_field_area_boundaries = object()
        editor.show_highway_path_lines = object()
        editor._build_context_menus = lambda: None
        editor._new_map = Mock()
        editor._reload_all = Mock()
        editor._save_all = Mock()
        editor._undo = Mock()
        editor._redo = Mock()
        editor._delete_selection = Mock()
        editor._show_galaxy = Mock()
        editor._open_last_map = Mock()
        editor._set_camera_mode = Mock()
        editor._focus_selection = Mock()
        editor._toggle_grid = Mock()
        editor._toggle_snap = Mock()
        editor._grid_spacing_changed = Mock()
        editor._toggle_selected_visibility = Mock()
        editor._toggle_field_preview = Mock()
        editor._toggle_field_collisions = Mock()
        editor._toggle_field_nebula = Mock()
        editor._toggle_field_area_boundaries = Mock()
        editor._toggle_highway_path_lines = Mock()
        editor._open_field_asset_editor = Mock()
        editor._open_vfx_asset_editor = Mock()
        editor._add_object_from_menu = Mock()
        editor._add_highway = Mock()
        editor._add_gate = Mock()
        editor._show_help = Mock()
        editor._show_log_location = Mock()

        with patch("editor.tk.Frame", FakeWidget), \
                patch("editor.ttk.Button", FakeWidget), \
                patch("editor.ttk.Checkbutton", FakeWidget), \
                patch("editor.ttk.Radiobutton", FakeWidget), \
                patch("editor.ttk.Label", FakeWidget), \
                patch("editor.ttk.Separator", FakeWidget), \
                patch("editor.tk.Menu", side_effect=AssertionError("native menu created")):
            editor._build_menus()

        save = editor._menu_controls["file"]["save"]
        save.options["command"]()
        editor._new_map.assert_not_called()
        editor._save_all.assert_called_once_with()
        editor._menu_controls["view"]["snap"].options["command"]()
        editor._toggle_snap.assert_called_once_with()
        editor._menu_controls["view"]["spacing_1"].options["command"]()
        editor._grid_spacing_changed.assert_called_once_with()
        editor._menu_controls["tools"]["vfx_asset_editor"].options["command"]()
        editor._open_vfx_asset_editor.assert_called_once_with()
        self.assertEqual(editor._menu_controls["view"]["show_grid"].options["variable"],
                         editor.show_grid)
        self.assertIn("field_preview", editor._menu_controls["view"])
        self.assertIn("field_nebula", editor._menu_controls["view"])
        self.assertIn("field_area_boundaries", editor._menu_controls["view"])
        self.assertIn("highway_path_lines", editor._menu_controls["view"])
        self.assertIn("spacing_50", editor._menu_controls["view"])
        self.assertEqual(editor._menu_buttons["objects"].master, editor.menu_bar)

    def test_vfx_asset_editor_opens_once_and_reuses_existing_window(self):
        editor = self._new_editor()
        editor._commit_inspector_before_selection = Mock(return_value=True)
        editor.root = object()
        editor.project_root = Path("project")
        editor._vfx_asset_editor = None
        window = Mock()
        window.winfo_exists.return_value = True
        asset_editor = SimpleNamespace(window=window)

        with patch("editor.VFXAssetEditor", return_value=asset_editor) as create:
            editor._open_vfx_asset_editor()
            editor._open_vfx_asset_editor()

        create.assert_called_once_with(
            editor.root,
            editor.project_root,
            editor,
            on_close=editor._vfx_asset_editor_closed,
        )
        window.lift.assert_called_once_with()
        window.focus_force.assert_called_once_with()

    def test_alt_menu_mnemonics_open_the_matching_control_menu(self):
        editor = self._new_editor()
        editor._held_modifier_keys = set()
        editor._last_mouse_modifiers = (False, False)
        opened = []
        editor._open_menu = opened.append

        result = editor._dispatch_shortcut(SimpleNamespace(state=0x8, keysym="v"))

        self.assertEqual(result, "break")
        self.assertEqual(opened, ["view"])

    def test_menu_command_availability_tracks_galaxy_and_map_modes(self):
        class FakeControl:
            def __init__(self):
                self.state = None
                self.packed = False

            def configure(self, **options):
                self.state = options["state"]

            def pack(self, **_options):
                self.packed = True

            def pack_forget(self):
                self.packed = False

        editor = self._new_editor()
        editor.mode = "galaxy"
        editor.state = SimpleNamespace(selected_map_ids=(), selected_object_ids=())
        editor._selected_kind = "gate"
        view_keys = (
            "top", "front", "side", "free", "focus", "show_grid", "snap",
            "grid_spacing_label", "spacing_0.1", "spacing_1", "spacing_10",
            "spacing_50", "selected_visible", "field_preview", "field_collisions",
            "field_nebula", "field_area_boundaries", "highway_path_lines",
        )
        editor._menu_controls = {
            "view": {key: FakeControl() for key in view_keys},
            "objects": {key: FakeControl() for key in ("new_object", "new_highway", "new_gate")},
            "edit": {"delete": FakeControl()},
        }
        editor._menu_buttons = {
            "objects": FakeControl(), "help": FakeControl(),
        }
        editor._objects_menu_attached = False
        editor._active_menu = None
        editor._menu_refs = {}
        editor.open_map_button = FakeControl()

        editor._refresh_menu_context()

        self.assertEqual(editor._menu_controls["view"]["show_grid"].state, "disabled")
        self.assertEqual(editor._menu_controls["objects"]["new_gate"].state, "disabled")
        self.assertEqual(editor._menu_controls["edit"]["delete"].state, "disabled")
        self.assertFalse(editor._menu_buttons["objects"].packed)

        editor.mode = "map"
        editor.state.selected_object_ids = ("gate-1",)
        editor._refresh_menu_context()

        self.assertEqual(editor._menu_controls["view"]["show_grid"].state, "normal")
        self.assertEqual(editor._menu_controls["objects"]["new_gate"].state, "normal")
        self.assertEqual(editor._menu_controls["edit"]["delete"].state, "normal")
        self.assertTrue(editor._menu_buttons["objects"].packed)

    def test_shortcuts_dispatch_when_the_panda_viewport_has_pointer_focus(self):
        editor = self._new_editor()
        editor.mode = "map"
        editor.mouseWatcherNode = SimpleNamespace(
            hasMouse=lambda: True, isButtonDown=lambda _key: False
        )
        editor._mouse_pixel_position = lambda: (10.0, 20.0)
        called = []
        editor._add_object = lambda: called.append("object")
        editor._add_highway = lambda: called.append("highway")
        editor._add_gate = lambda: called.append("gate")
        editor._last_mouse_modifiers = (True, False)

        editor._dispatch_viewport_key("a")
        editor._dispatch_viewport_key("h")
        editor._dispatch_viewport_key("g")

        self.assertEqual(called, ["object", "highway", "gate"])
        editor.mode = "galaxy"
        editor._dispatch_viewport_key("a")
        self.assertEqual(called, ["object", "highway", "gate"])

    def test_global_shortcuts_dispatch_from_panda_in_galaxy_without_pointer(self):
        editor = self._new_editor()
        editor.mode = "galaxy"
        editor.mouseWatcherNode = SimpleNamespace(
            hasMouse=lambda: False, isButtonDown=lambda _key: False
        )
        editor._last_mouse_modifiers = (True, False)
        called = []
        editor._save_all = lambda: called.append("save")
        editor._mouse_pixel_position = lambda: self.fail("pointer should not be required")

        editor._dispatch_viewport_key("s")

        self.assertEqual(called, ["save"])

    def test_panda_keypad_aliases_dispatch_view_commands(self):
        editor = self._new_editor()
        editor.mode = "map"
        editor.mouseWatcherNode = SimpleNamespace(
            hasMouse=lambda: False, isButtonDown=lambda _key: False
        )
        editor._last_mouse_modifiers = (False, False)
        camera_modes = []
        focused = []
        editor._set_camera_mode = camera_modes.append
        editor._focus_selection = lambda: focused.append(True)

        for key, expected_mode in (
            ("arrow_up", "front"),
            ("8", "front"),
            ("arrow_right", "side"),
            ("6", "side"),
            ("5", "top"),
            ("-", "free"),
        ):
            editor._dispatch_viewport_key(key)
            self.assertEqual(camera_modes[-1], expected_mode)
        editor._dispatch_viewport_key("+")

        self.assertEqual(camera_modes, ["front", "front", "side", "side", "top", "free"])
        self.assertEqual(focused, [True])

    def test_viewport_key_handler_routes_modifiers_before_camera_motion(self):
        editor = self._new_editor()
        editor.mode = "map"
        editor.mouseWatcherNode = SimpleNamespace(
            hasMouse=lambda: True,
            isButtonDown=lambda _key: False,
        )
        editor._mouse_pixel_position = lambda: (10.0, 20.0)
        editor._last_mouse_modifiers = (True, False)
        editor._held_camera_keys = set()
        called = []
        editor._add_object = lambda: called.append("object")
        editor._save_all = lambda: called.append("save")

        editor._handle_viewport_key("a")
        self.assertEqual(called, ["object"])
        self.assertEqual(editor._held_camera_keys, set())

        editor._last_mouse_modifiers = (True, False)
        editor._handle_viewport_key("s")
        self.assertEqual(called, ["object", "save"])
        self.assertEqual(editor._held_camera_keys, set())

    def test_red_axis_gizmo_drag_captures_and_changes_only_the_x_axis(self):
        class SceneNode:
            def __init__(self):
                self.position = Vec3(0, 0, 0)

            def getPos(self, _relative_to):
                return Vec3(self.position)

            def isEmpty(self):
                return False

            def setPos(self, *_args):
                self.position = Vec3(_args[-1])

        class SceneRoot:
            def getRelativePoint(self, _other, point):
                return Vec3(point)

        class GizmoRoot:
            def __init__(self):
                self.position = Vec3(0, 0, 0)

            def isEmpty(self):
                return False

            def setPos(self, *_args):
                self.position = Vec3(_args[-1])

        editor = self._new_editor()
        editor.state = SimpleNamespace(
            selected_object_id="object_a",
            selected_object_ids=("object_a",),
        )
        editor._scene_root = SceneRoot()
        editor._gizmo_root = GizmoRoot()
        editor.mouseWatcherNode = SimpleNamespace(hasMouse=lambda: True)
        editor._selected_kind = "object"
        editor._camera_mode = "top"
        editor._rotation_mode = False
        editor._selected_gizmo_pivot = lambda: Vec3(0, 0, 0)
        editor._selected_transform_ids = lambda: ("object_a",)
        node = SceneNode()
        editor._visual_nodes = {"object_a": node}
        editor.render = SimpleNamespace(
            getRelativePoint=lambda _other, point: Vec3(point)
        )
        pointer = [100.0, 100.0]
        editor._mouse_pixel_position = lambda: tuple(pointer)
        editor._viewport_ray = lambda _pointer: (
            Vec3(pointer[0], 0, 10),
            Vec3(0, 0, -1),
        )
        editor._held_camera_keys = set()

        self.assertTrue(editor._begin_gizmo_drag("x"))
        self.assertEqual(tuple(editor._gizmo_drag["axis"]), (1.0, 0.0, 0.0))
        pointer[0] += 7.0
        editor._update_gizmo_drag()
        self.assertAlmostEqual(node.position.x, 7.0)
        self.assertAlmostEqual(node.position.y, 0.0)
        self.assertAlmostEqual(node.position.z, 0.0)
        self.assertEqual(editor._gizmo_root.position, Vec3(7, 0, 0))

    def test_near_end_on_axis_uses_frozen_upward_screen_fallback(self):
        class SceneNode:
            def __init__(self):
                self.position = Vec3(0, 0, 0)

            def getPos(self, _relative_to):
                return Vec3(self.position)

            def isEmpty(self):
                return False

            def setPos(self, *_args):
                self.position = Vec3(_args[-1])

        editor = self._new_editor()
        editor.state = SimpleNamespace(
            selected_object_id="object_a",
            selected_object_ids=("object_a",),
        )
        editor._scene_root = object()
        editor._selected_kind = "object"
        editor._camera_mode = "free"
        editor._rotation_mode = False
        editor._selected_gizmo_pivot = lambda: Vec3(0, 0, 0)
        editor._selected_transform_ids = lambda: ("object_a",)
        node = SceneNode()
        editor._visual_nodes = {"object_a": node}
        editor.render = SimpleNamespace(
            getRelativePoint=lambda _other, point: Vec3(point)
        )
        editor.mouseWatcherNode = SimpleNamespace(hasMouse=lambda: True)
        editor._held_camera_keys = set()
        pointer = [100.0, 100.0]
        editor._mouse_pixel_position = lambda: tuple(pointer)
        editor._viewport_ray = lambda _pointer: (
            Vec3(0, 0, 10),
            Vec3(0, 0, -1),
        )
        editor._world_units_per_pixel = lambda _pivot: 0.5

        self.assertTrue(editor._begin_gizmo_drag("z"))
        self.assertTrue(editor._gizmo_drag["fallback"])
        pointer[1] -= 4.0
        editor._update_gizmo_drag()
        self.assertAlmostEqual(node.position.z, 2.0)
        self.assertAlmostEqual(node.position.x, 0.0)
        self.assertAlmostEqual(node.position.y, 0.0)

    def test_rotation_drag_accumulates_through_angle_wrap_about_captured_world_axis(self):
        class SceneNode:
            def __init__(self):
                self.position = Vec3(0, 0, 0)
                self.hpr = (35.0, 10.0, -5.0)

            def isEmpty(self):
                return False

            def setPos(self, *values):
                self.position = Vec3(*values)

            def setHpr(self, *values):
                self.hpr = tuple(values)

        editor = self._new_editor()
        editor.state = SimpleNamespace(
            selected_object_id="object_a",
            selected_object_ids=("object_a",),
            get_map=lambda _map_id: SimpleNamespace(
                objects=(SimpleNamespace(
                    instance_id="object_a",
                    position=(0.0, 0.0, 0.0),
                    rotation_degrees=(35.0, 10.0, -5.0),
                ),),
                fields=(),
                highways=(),
            ),
            selected_map_id="map_a",
        )
        editor._scene_root = object()
        editor._selected_kind = "object"
        editor._camera_mode = "top"
        editor._rotation_mode = True
        editor._selected_gizmo_pivot = lambda: Vec3(0, 0, 0)
        editor._selected_transform_ids = lambda: ("object_a",)
        editor._visual_nodes = {"object_a": SceneNode()}
        editor.render = SimpleNamespace(
            getRelativePoint=lambda _other, point: Vec3(point)
        )
        editor.mouseWatcherNode = SimpleNamespace(hasMouse=lambda: True)
        editor._held_camera_keys = set()
        editor._update_gizmo = lambda: None
        editor._project_to_viewport = lambda point: (
            100.0 + point.x * 5.0,
            100.0 - point.y * 5.0,
        )
        angle = [math.radians(170.0)]
        editor._mouse_pixel_position = lambda: (100.0, 100.0)
        editor._viewport_ray = lambda _pointer: (
            Vec3(10 * math.cos(angle[0]), 10 * math.sin(angle[0]), 10),
            Vec3(0, 0, -1),
        )
        editor._gizmo_world_geometry = {
            "rotate:z": {
                "axis": Vec3(0, 0, 1),
                "first": Vec3(1, 0, 0),
                "second": Vec3(0, 1, 0),
                "length": 10.0,
            }
        }

        self.assertTrue(editor._begin_rotation_drag("z"))
        for degrees in (175.0, 179.0, -179.0, -175.0):
            angle[0] = math.radians(degrees)
            editor._update_rotation_drag()

        self.assertAlmostEqual(
            math.degrees(editor._rotation_drag["total_angle"]), 15.0, places=5
        )
        expected = rotate_hpr((35.0, 10.0, -5.0), "z", 15.0)
        for actual, expected_value in zip(
            editor._visual_nodes["object_a"].hpr, expected
        ):
            self.assertAlmostEqual(actual, expected_value, places=4)

    def test_cancel_restores_preview_and_defers_alt_mode_until_gesture_end(self):
        class SceneNode:
            def __init__(self):
                self.position = Vec3(9, 8, 7)

            def isEmpty(self):
                return False

            def setPos(self, *_args):
                self.position = Vec3(_args[-1])

        editor = self._new_editor()
        editor.render = object()
        node = SceneNode()
        editor._visual_nodes = {"object_a": node}
        editor._rotation_mode = False
        editor._gizmo_drag = {
            "start_positions": {"object_a": Vec3(1, 2, 3)},
        }
        editor._pending_rotation_mode = True
        editor._update_gizmo = lambda: None
        editor._update_status = lambda: None

        editor._cancel_transform_gesture()

        self.assertEqual(node.position, Vec3(1, 2, 3))
        self.assertIsNone(editor._gizmo_drag)
        self.assertTrue(editor._rotation_mode)
        self.assertIsNone(editor._pending_rotation_mode)

    def test_galaxy_middle_pan_moves_view_opposite_to_pointer(self):
        editor = self._new_editor()
        editor._pan_start = (20, 30)
        editor.galaxy_pan = [0.0, 0.0]
        editor._draw_galaxy = lambda: None

        editor._drag_pan(SimpleNamespace(x=27, y=24))

        self.assertEqual(editor.galaxy_pan, [-7.0, 6.0])
        self.assertEqual(editor._pan_start, (27, 24))

    def test_map_middle_pan_uses_camera_up_for_mouse_down_and_minus_right_for_right(self):
        editor = self._new_editor()
        right = Vec3(0.6, 0.8, 0.0)
        up = Vec3(-0.8, 0.6, 0.0)
        editor.camera = SimpleNamespace(
            getQuat=lambda _relative_to: SimpleNamespace(
                getRight=lambda: right,
                getUp=lambda: up,
            )
        )
        editor.render = object()
        editor._camera_target = Vec3(0, 0, 0)
        editor._camera_distance = 20.0
        editor._camera_mode = "free"
        editor._world_units_per_pixel = lambda _pivot: 2.0
        editor._position_free_camera = lambda: None
        editor._refresh_grid_for_view = lambda: None
        editor._map_pan_drag = {"start": (10.0, 10.0), "last": (10.0, 10.0)}

        editor._mouse_pixel_position = lambda: (10.0, 20.0)
        editor._update_map_pan()
        self.assertEqual(editor._camera_target, up * 20.0)

        editor._map_pan_drag["last"] = (10.0, 20.0)
        editor._mouse_pixel_position = lambda: (20.0, 20.0)
        editor._update_map_pan()
        self.assertEqual(editor._camera_target, up * 20.0 - right * 20.0)

        editor._camera_target = Vec3(0, 0, 0)
        editor._map_pan_drag["last"] = (10.0, 10.0)
        editor._mouse_pixel_position = lambda: (10.0, 0.0)
        editor._update_map_pan()
        self.assertEqual(editor._camera_target, -up * 20.0)

        editor._camera_target = Vec3(0, 0, 0)
        editor._map_pan_drag["last"] = (10.0, 10.0)
        editor._mouse_pixel_position = lambda: (0.0, 10.0)
        editor._update_map_pan()
        self.assertEqual(editor._camera_target, right * 20.0)

    def test_debug_visibility_toggles_only_their_editor_nodes(self):
        class VisibilityNode:
            def __init__(self):
                self.visible = True
                self.empty = False

            def isEmpty(self):
                return self.empty

            def show(self):
                self.visible = True

            def hide(self):
                self.visible = False

        editor = self._new_editor()
        outer, area, route, nebula = (
            VisibilityNode(), VisibilityNode(), VisibilityNode(), VisibilityNode()
        )
        editor._field_boundary_roots = {("map", "field"): outer}
        editor._field_area_boundary_roots = {("map", "field"): area}
        editor.state = SimpleNamespace(selected_map_id="map")
        editor._selected_kind = "object"
        editor._selected_id = None
        editor._highway_route_nodes = {"highway": route}
        editor._field_nebula_nodes = {("map", "field"): nebula}
        editor.show_field_area_boundaries = SimpleNamespace(get=lambda: False)
        editor.show_highway_path_lines = SimpleNamespace(get=lambda: False)
        editor.show_field_nebula = SimpleNamespace(get=lambda: False)
        editor._log = Mock()

        editor._toggle_field_nebula()

        self.assertFalse(nebula.visible)
        self.assertTrue(outer.visible)
        self.assertTrue(area.visible)
        self.assertTrue(route.visible)
        editor.show_field_nebula = SimpleNamespace(get=lambda: True)
        editor._toggle_field_nebula()
        self.assertTrue(nebula.visible)
        self.assertTrue(outer.visible)
        self.assertTrue(area.visible)
        self.assertTrue(route.visible)

        editor.show_field_area_boundaries = SimpleNamespace(get=lambda: False)
        editor.show_highway_path_lines = SimpleNamespace(get=lambda: False)
        editor.show_field_nebula = SimpleNamespace(get=lambda: False)
        editor._toggle_field_area_boundaries()
        editor._toggle_highway_path_lines()
        editor._toggle_field_nebula()
        self.assertFalse(outer.visible)
        self.assertFalse(area.visible)
        self.assertFalse(route.visible)
        self.assertFalse(nebula.visible)
        editor.show_field_area_boundaries = SimpleNamespace(get=lambda: True)
        editor.show_highway_path_lines = SimpleNamespace(get=lambda: True)
        editor.show_field_nebula = SimpleNamespace(get=lambda: True)
        editor._toggle_field_area_boundaries()
        editor._toggle_highway_path_lines()
        editor._toggle_field_nebula()
        self.assertTrue(outer.visible)
        self.assertTrue(area.visible)
        self.assertTrue(route.visible)
        self.assertTrue(nebula.visible)

    def test_free_camera_orbit_follows_vertical_mouse_drag_direction(self):
        editor = self._new_editor()
        editor.root = SimpleNamespace(winfo_exists=lambda: True, after=lambda *_args: None)
        editor.taskMgr = SimpleNamespace(step=lambda: None)
        editor.mode = "map"
        editor._skybox = None
        editor.mouseWatcherNode = SimpleNamespace(
            hasMouse=lambda: True,
            getMouse=lambda: SimpleNamespace(x=0.0, y=0.25),
            isButtonDown=lambda button: button == MouseButton.three(),
        )
        editor._camera_mode = "free"
        editor._gizmo_drag = None
        editor._rotation_drag = None
        editor._map_pan_drag = None
        editor._viewport_drag = None
        editor._orbit_last = (0.0, 0.0)
        editor._free_pitch = 0.45
        editor._free_heading = 0.65
        editor._move_camera_from_keys = lambda: None
        editor._position_free_camera = lambda: None
        editor._refresh_grid_for_view = lambda: None

        editor._step_panda()

        self.assertLess(editor._free_pitch, 0.45)

    def test_free_camera_movement_uses_forward_and_local_vertical_directions(self):
        class Orientation:
            @staticmethod
            def getForward():
                return Vec3(0, 1, 1)

            @staticmethod
            def getRight():
                return Vec3(1, 0, 0)

            @staticmethod
            def getUp():
                return Vec3(0, -1, 1)

        class Camera:
            def __init__(self):
                self.position = Vec3(0, 0, 0)

            def getQuat(self, _relative_to):
                return Orientation()

            def getPos(self, _relative_to):
                return self.position

            def setPos(self, _relative_to, position):
                self.position = Vec3(position)

        editor = self._new_editor()
        editor.root = SimpleNamespace(focus_get=lambda: None)
        editor.mode = "map"
        editor._camera_mode = "free"
        editor._gizmo_drag = None
        editor._held_camera_keys = set()
        editor._last_mouse_modifiers = (False, False)
        editor.mouseWatcherNode = SimpleNamespace(hasMouse=lambda: False)
        editor._camera_distance = 50.0
        editor._camera_target = Vec3(0, 0, 0)
        editor.camera = Camera()
        editor.render = object()
        editor._update_gizmo = lambda: None
        editor._refresh_grid_for_view = lambda: None
        expected_direction = {
            "w": (1, 1),
            "s": (-1, -1),
            "space": (-1, 1),
            "c": (1, -1),
        }
        clock = SimpleNamespace(getDt=lambda: 0.1)

        with patch("editor.ClockObject", SimpleNamespace(getGlobalClock=lambda: clock)):
            for key, (expected_y, expected_z) in expected_direction.items():
                editor._camera_target = Vec3(0, 0, 0)
                editor.camera.position = Vec3(0, 0, 0)
                editor._held_camera_keys = {key}

                editor._move_camera_from_keys()

                self.assertEqual(editor._camera_target.x, 0.0)
                self.assertEqual((editor._camera_target.y > 0) - (editor._camera_target.y < 0), expected_y)
                self.assertEqual((editor._camera_target.z > 0) - (editor._camera_target.z < 0), expected_z)

    def test_shift_speed_boost_is_live_and_shift_can_precede_movement(self):
        class Orientation:
            @staticmethod
            def getForward():
                return Vec3(0, 1, 0)

            @staticmethod
            def getRight():
                return Vec3(1, 0, 0)

            @staticmethod
            def getUp():
                return Vec3(0, 0, 1)

        class Camera:
            def __init__(self):
                self.position = Vec3(0, 0, 0)

            def getQuat(self, _relative_to):
                return Orientation()

            def getPos(self, _relative_to):
                return self.position

            def setPos(self, _relative_to, position):
                self.position = Vec3(position)

        editor = self._new_editor()
        editor.root = SimpleNamespace(focus_get=lambda: None)
        editor.mode = "map"
        editor._camera_mode = "free"
        editor._gizmo_drag = None
        editor._held_camera_keys = set()
        editor._last_mouse_modifiers = (False, False)
        editor.mouseWatcherNode = SimpleNamespace(
            hasMouse=lambda: True, isButtonDown=lambda _button: False
        )
        editor._camera_distance = 50.0
        editor._camera_target = Vec3(0, 0, 0)
        editor.camera = Camera()
        editor.render = object()
        editor._update_gizmo = lambda: None
        editor._refresh_grid_for_view = lambda: None
        clock = SimpleNamespace(getDt=lambda: 0.1)

        with patch("editor.ClockObject", SimpleNamespace(getGlobalClock=lambda: clock)):
            editor._set_camera_key("w", True)
            editor._move_camera_from_keys()
            normal_distance = editor._camera_target.length()

            editor._last_mouse_modifiers = (False, True)
            editor._camera_target = Vec3(0, 0, 0)
            editor.camera.position = Vec3(0, 0, 0)
            editor._move_camera_from_keys()
            fast_distance = editor._camera_target.length()
            self.assertAlmostEqual(fast_distance, normal_distance * 5.0)

            editor._last_mouse_modifiers = (False, False)
            editor._camera_target = Vec3(0, 0, 0)
            editor.camera.position = Vec3(0, 0, 0)
            editor._move_camera_from_keys()
            self.assertAlmostEqual(editor._camera_target.length(), normal_distance)

            editor._set_camera_key("w", False)
            editor._camera_target = Vec3(0, 0, 0)
            editor._move_camera_from_keys()
            self.assertEqual(editor._camera_target.length(), 0.0)

            editor._last_mouse_modifiers = (False, True)
            editor._set_camera_key("w", True)
            self.assertIn("w", editor._held_camera_keys)
            editor._camera_target = Vec3(0, 0, 0)
            editor.camera.position = Vec3(0, 0, 0)
            editor._move_camera_from_keys()
            self.assertAlmostEqual(
                editor._camera_target.length(), normal_distance * 5.0
            )

    def test_shift_drag_threshold_is_documented_click_boundary(self):
        self.assertEqual(DUPLICATE_DRAG_THRESHOLD, 5.0)

    def test_object_asset_discovery_returns_only_validated_generic_assets(self):
        editor = self._new_editor()
        editor.project_root = Path(__file__).resolve().parents[1]

        self.assertEqual(editor._asset_ids("object"), ("asteroid_mk1",))

    def test_object_asset_discovery_reports_invalid_definitions(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            definition = Path(temporary_directory) / "assets" / "objects" / "broken" / "object.json"
            definition.parent.mkdir(parents=True)
            definition.write_text("{}", encoding="utf-8")

            valid_ids, errors = discover_object_assets(temporary_directory)

            self.assertEqual(valid_ids, ())
            self.assertEqual(len(errors), 1)
            self.assertIn("Ungültige Objekt-Definition", errors[0])

    def test_new_object_creates_a_generic_map_instance_with_validated_asset(self):
        project_root = Path(__file__).resolve().parents[1]
        document = next(item for item in load_map_catalog(project_root) if item.objects)
        editor = self._new_editor()
        editor.project_root = project_root
        editor.state = EditorState(project_root, (document,))
        editor.mode = "map"
        editor._commit_inspector_before_selection = lambda: True
        editor._refresh_all = lambda: None
        errors = []
        editor._show_error = errors.append

        editor._add_object()

        changed = editor.state.get_map(document.id)
        self.assertEqual(len(changed.objects), len(document.objects) + 1)
        self.assertEqual(changed.objects[-1].asset_id, "asteroid_mk1")
        self.assertEqual(editor.state.selected_object_id, changed.objects[-1].instance_id)
        self.assertEqual(errors, [])

    def test_add_gate_inserts_a_distinct_gate_between_existing_route_gates(self):
        project_root = Path(__file__).resolve().parents[1]
        document = next(
            item for item in load_map_catalog(project_root) if item.id == "sol"
        )
        highway = next(
            item for item in document.highways
            if item.instance_id == "highway_001"
        )
        editor = self._new_editor()
        editor.project_root = project_root
        editor.state = EditorState(project_root, (document,))
        editor.state.select_map(document.id)
        editor.state.select_object(highway.gates[0].instance_id)
        editor.mode = "map"
        editor._selected_kind = "gate"
        editor._selected_id = highway.gates[0].instance_id
        editor._commit_inspector_before_selection = lambda: True
        editor._refresh_all = lambda: None
        errors = []
        editor._show_error = errors.append

        editor._add_gate()

        updated = editor.state.get_map(document.id)
        updated_highway = next(
            item for item in updated.highways
            if item.instance_id == highway.instance_id
        )
        self.assertEqual(len(updated_highway.gates), len(highway.gates) + 1)
        self.assertEqual(updated_highway.gates[0].instance_id, highway.gates[0].instance_id)
        self.assertEqual(updated_highway.gates[2].instance_id, highway.gates[1].instance_id)
        self.assertNotEqual(
            updated_highway.gates[1].position,
            updated_highway.gates[0].position,
        )
        self.assertEqual(errors, [])

    def test_context_clone_copies_selected_map_object_as_one_undoable_action(self):
        project_root = Path(__file__).resolve().parents[1]
        document = next(item for item in load_map_catalog(project_root) if item.objects)
        source = document.objects[0]
        editor = self._new_editor()
        editor.project_root = project_root
        editor.state = EditorState(project_root, (document,))
        editor.state.select_object(source.instance_id)
        editor.mode = "map"
        editor._selected_kind = "object"
        editor._selected_id = source.instance_id
        editor._commit_inspector_before_selection = lambda: True
        editor._refresh_all = lambda: None
        editor._show_error = self.fail

        editor._clone_selected_objects()

        updated = editor.state.get_map(document.id)
        self.assertEqual(len(updated.objects), len(document.objects) + 1)
        cloned = next(
            item for item in updated.objects
            if item.instance_id not in {value.instance_id for value in document.objects}
        )
        self.assertEqual(cloned.asset_id, source.asset_id)
        self.assertEqual(cloned.position, source.position)
        self.assertEqual(editor.state.selected_object_ids, (cloned.instance_id,))
        self.assertEqual(editor.state.undo(), "Clone selected instances")
        self.assertEqual(editor.state.get_map(document.id), document)

    def test_shift_drag_object_copy_moves_original_and_keeps_copy_at_source(self):
        project_root = Path(__file__).resolve().parents[1]
        document = next(item for item in load_map_catalog(project_root) if item.objects)
        item = document.objects[0]
        editor = self._new_editor()
        editor.state = EditorState(project_root, (document,))
        editor.state.select_object(item.instance_id)
        editor.mode = "map"
        editor._scene_root = object()
        editor.mouseWatcherNode = SimpleNamespace(hasMouse=lambda: False)
        editor.snap_enabled = SimpleNamespace(get=lambda: False)
        editor.snap_step = SimpleNamespace(get=lambda: "50")
        editor._viewport_selection_box = None
        editor._preview_duplicate_nodes = []
        editor._selected_kind = "object"
        editor._show_error = self.fail
        editor._refresh_all = lambda: None

        class VisualNode:
            def __init__(self, position):
                self.position = Vec3(*position)

            def getPos(self, _relative_to):
                return self.position

        moved_position = (item.position[0] + 50.0, item.position[1], item.position[2])
        editor._visual_nodes = {
            item.instance_id: VisualNode(moved_position),
        }
        editor._viewport_drag = {
            "kind": "move",
            "start": (10.0, 10.0),
            "current": (20.0, 10.0),
            "start_positions": {item.instance_id: Vec3(*item.position)},
            "selected_ids": (item.instance_id,),
            "target_id": item.instance_id,
            "shift": True,
            "pending_shift_click": False,
        }

        editor._end_viewport_drag()

        updated = editor.state.get_map(document.id)
        self.assertEqual(len(updated.objects), len(document.objects) + 1)
        moved = next(value for value in updated.objects if value.instance_id == item.instance_id)
        new_objects = [
            value for value in updated.objects
            if value.instance_id not in {source.instance_id for source in document.objects}
        ]
        self.assertEqual(len(new_objects), 1)
        copied = new_objects[0]
        self.assertEqual(moved.position, moved_position)
        self.assertEqual(copied.position, item.position)
        self.assertNotEqual(copied.instance_id, item.instance_id)
        self.assertEqual(editor.state.undo(), "Duplicate and move instances")
        self.assertEqual(editor.state.get_map(document.id), document)

    def test_object_inspector_commits_asset_reference_transform_and_rotation(self):
        class Variable:
            def __init__(self, value):
                self.value = value

            def get(self):
                return self.value

            def set(self, value):
                self.value = value

        project_root = Path(__file__).resolve().parents[1]
        document = next(item for item in load_map_catalog(project_root) if item.objects)
        world_object = document.objects[0]
        editor = self._new_editor()
        editor.project_root = project_root
        editor.state = EditorState(project_root, (document,))
        editor.mode = "map"
        editor._camera_mode = "top"
        editor._rotation_mode = False
        editor.snap_enabled = Variable(False)
        editor.snap_step = Variable("50")
        editor._selected_kind = "object"
        editor._selected_id = world_object.instance_id
        editor._form = {
            "asset_id": Variable("asteroid_mk1"),
            "x": Variable("12.0"),
            "y": Variable("34.0"),
            "z": Variable("56.0"),
            "heading": Variable("45.0"),
            "pitch": Variable("10.0"),
            "roll": Variable("-5.0"),
        }
        editor.inspector_error_var = Variable("")
        editor.status_var = Variable("")
        editor.editor_mode_var = Variable("")
        editor.root = SimpleNamespace(title=lambda _text: None)
        editor._refresh_tree = lambda: None
        editor._draw_galaxy = lambda: None
        editor._refresh_selection_heading = lambda: None

        self.assertTrue(editor._apply_inspector(refresh=False))
        updated = editor.state.get_map(document.id).objects[0]
        self.assertEqual(updated.asset_id, "asteroid_mk1")
        self.assertEqual(updated.position, (12.0, 34.0, 56.0))
        self.assertEqual(updated.rotation_degrees, (45.0, 10.0, -5.0))

    def test_inspector_failure_keeps_typed_value_and_reports_error(self):
        class Variable:
            def __init__(self, value):
                self.value = value

            def get(self):
                return self.value

            def set(self, value):
                self.value = value

        with tempfile.TemporaryDirectory() as temporary_directory:
            editor = self._new_editor()
            editor.state = EditorState(temporary_directory, (self._document(),))
            editor.mode = "galaxy"
            editor._selected_kind = "map"
            editor._selected_id = "sol"
            editor._form = {
                "name": Variable("Sol"),
                "x": Variable("not-an-integer"),
                "y": Variable("0"),
                "z": Variable("0"),
                "skybox": Variable("None"),
            }
            editor.inspector_error_var = Variable("")
            editor.status_var = Variable("")

            self.assertFalse(editor._apply_inspector(refresh=False))
            self.assertEqual(editor._form["x"].get(), "not-an-integer")
            self.assertIn("invalid literal", editor.inspector_error_var.get())

    def test_gate_insertion_is_immediately_after_selected_gate(self):
        first = MapHighwayGate("gate_a", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        second = MapHighwayGate("gate_b", (1.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        third = MapHighwayGate("gate_c", (2.0, 0.0, 0.0), (0.0, 0.0, 0.0))

        result = insert_gate_after((first, third), "gate_a", second)

        self.assertEqual(tuple(gate.instance_id for gate in result), ("gate_a", "gate_b", "gate_c"))

    def test_group_object_move_changes_all_positions_without_touching_other_data(self):
        document = self._document()
        first = MapAsteroid("asteroid_a", "asteroid_mk1", (1.0, 2.0, 3.0))
        second = MapAsteroid("asteroid_b", "asteroid_mk1", (4.0, 5.0, 6.0))
        gate = MapHighwayGate("gate_a", (7.0, 8.0, 9.0), (10.0, 20.0, 30.0))
        highway = MapHighway("highway_a", "gate_asset", 800.0, 20.0, (gate, MapHighwayGate(
            "gate_b", (8.0, 9.0, 10.0), (0.0, 0.0, 0.0),
        )), 30.0, 1.0, 0)
        document = replace(document, asteroids=(first, second), highways=(highway,))

        changed = move_map_objects(document, {
            "asteroid_a": (2.0, 4.0, 3.0),
            "asteroid_b": (5.0, 7.0, 6.0),
            "gate_a": (8.0, 10.0, 9.0),
        })

        self.assertEqual(tuple(item.position for item in changed.asteroids), ((2.0, 4.0, 3.0), (5.0, 7.0, 6.0)))
        self.assertEqual(changed.highways[0].gates[0].position, (8.0, 10.0, 9.0))
        self.assertEqual(changed.highways[0].gates[0].rotation_degrees, gate.rotation_degrees)
        self.assertEqual(changed.highways[0].gates[1].position, (8.0, 9.0, 10.0))

    def test_group_object_delete_is_atomic_and_preserves_two_gate_minimum(self):
        first = MapHighwayGate("gate_a", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        second = MapHighwayGate("gate_b", (1.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        third = MapHighwayGate("gate_c", (2.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        highway = MapHighway("highway_a", "gate_asset", 800.0, 20.0, (first, second, third), 30.0, 1.0, 0)
        asteroid = MapAsteroid("asteroid_a", "asteroid_mk1", (0.0, 0.0, 0.0))
        document = replace(self._document(), asteroids=(asteroid,), highways=(highway,))

        changed = delete_map_objects(document, ("asteroid_a", "gate_b"))
        self.assertEqual(changed.asteroids, ())
        self.assertEqual(tuple(gate.instance_id for gate in changed.highways[0].gates), ("gate_a", "gate_c"))
        with self.assertRaisesRegex(ValueError, "requires at least two gates"):
            delete_map_objects(document, ("gate_a", "gate_b"))
        self.assertEqual(len(document.highways[0].gates), 3)

    def test_delete_availability_follows_view_and_selection(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            editor = self._new_editor()
            editor.state = EditorState(temporary_directory, (self._document(),))
            editor.mode = "galaxy"
            self.assertTrue(editor._has_deletable_selection())
            editor.mode = "map"
            self.assertFalse(editor._has_deletable_selection())

    def test_object_selection_has_independent_anchor_and_range(self):
        project_root = Path(__file__).resolve().parents[1]
        from game.map_repository import load_map_catalog

        document = next(item for item in load_map_catalog(project_root) if len(item.asteroids) >= 3)
        state = EditorState(project_root, (document,))
        order = tuple(item.instance_id for item in document.asteroids)
        state.select_object(order[0], order=order)
        state.select_object(order[2], shift=True, order=order)

        self.assertEqual(state.selected_object_ids, order[:3])
        self.assertEqual(state.object_selection_anchor_id, order[0])
        self.assertEqual(state.last_selected_object_id, order[2])
        state.select_object(order[1], control=True, order=order)
        self.assertEqual(state.selected_object_ids, (order[0], order[2]))

    def test_menu_commands_follow_view_and_selection_context(self):
        self.assertTrue(menu_command_enabled("open_map", "galaxy", selected_map_count=1))
        self.assertFalse(menu_command_enabled("open_map", "galaxy", selected_map_count=2))
        self.assertFalse(menu_command_enabled("open_map", "map", selected_map_count=1))
        self.assertTrue(menu_command_enabled("delete", "map", selected_object_count=2))
        self.assertFalse(menu_command_enabled("delete", "map", selected_object_count=0))
        self.assertFalse(menu_command_enabled("new_gate", "map", selected_kind="asteroid"))
        self.assertTrue(menu_command_enabled("new_gate", "map", selected_kind="gate"))
        self.assertFalse(menu_command_enabled("objects_menu", "galaxy"))
        self.assertTrue(menu_command_enabled("new_object", "map"))
        self.assertFalse(menu_command_enabled("new_object", "galaxy"))

    def test_viewport_resize_requests_zero_origin_and_exact_frame_size(self):
        class Viewport:
            def __init__(self, width, height):
                self.width = width
                self.height = height

            def winfo_width(self):
                return self.width

            def winfo_height(self):
                return self.height

            def winfo_id(self):
                return 1234

        class Window:
            def __init__(self):
                self.requests = []

            def requestProperties(self, properties):
                self.requests.append(properties)

        editor = self._new_editor()
        editor.win = Window()
        editor._resize_job = "queued"
        editor._camera_mode = "free"
        editor.viewport = Viewport(640, 480)
        for width, height in ((640, 480), (1024, 600), (1280, 720)):
            editor.viewport.width, editor.viewport.height = width, height
            editor._apply_viewport_geometry()

        self.assertEqual(
            [(properties.getXSize(), properties.getYSize()) for properties in editor.win.requests],
            [(640, 480), (1024, 600), (1280, 720)],
        )
        self.assertTrue(all(
            tuple(properties.getOrigin()) == (0, 0)
            for properties in editor.win.requests
        ))


if __name__ == "__main__":
    unittest.main()
