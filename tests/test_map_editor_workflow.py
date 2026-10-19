import tempfile
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "map-editor"))

from game.map_schema import MapAsteroid, MapHighway, MapHighwayGate, parse_map_document
from editor_state import (
    EditorState,
    delete_map_objects,
    discover_skyboxes,
    insert_gate_after,
    is_text_input_focus,
    menu_command_enabled,
    move_map_objects,
)
from editor import MapEditor


class MapEditorWorkflowTests(unittest.TestCase):
    @staticmethod
    def _document():
        return parse_map_document({
            "id": "sol",
            "name": "Sol",
            "asset_type": "map",
            "schema_version": 1,
            "faction_id": None,
            "visible_by_default": True,
            "galaxy_position": {"x": 0, "y": 0, "z": 0},
            "fields": [],
            "stargates": [],
            "stations": [],
            "asteroids": [],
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
            editor = object.__new__(MapEditor)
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
        editor = object.__new__(MapEditor)
        called = []
        editor.root = SimpleNamespace(focus_get=lambda: SimpleNamespace(winfo_class=lambda: "TEntry"))
        editor._new_map = lambda: called.append("new")
        event = SimpleNamespace(state=0x4, keysym="n")

        self.assertIsNone(editor._dispatch_shortcut(event))
        self.assertEqual(called, [])
        self.assertTrue(is_text_input_focus(SimpleNamespace(winfo_class=lambda: "Text")))

    def test_inspector_failure_keeps_typed_value_and_reports_error(self):
        class Variable:
            def __init__(self, value):
                self.value = value

            def get(self):
                return self.value

            def set(self, value):
                self.value = value

        with tempfile.TemporaryDirectory() as temporary_directory:
            editor = object.__new__(MapEditor)
            editor.state = EditorState(temporary_directory, (self._document(),))
            editor.mode = "galaxy"
            editor._selected_kind = "map"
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
        with self.assertRaisesRegex(ValueError, "mindestens zwei Gates"):
            delete_map_objects(document, ("gate_a", "gate_b"))
        self.assertEqual(len(document.highways[0].gates), 3)

    def test_delete_availability_follows_view_and_selection(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            editor = object.__new__(MapEditor)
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

        editor = object.__new__(MapEditor)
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
