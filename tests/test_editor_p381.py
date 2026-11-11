"""P38.1 focused Panda collision, cache lifetime and raw-form regressions."""
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "map-editor"))

from editor import MapEditor
from editor_picking import MapPickQueue
from editor_state import EditorState, delete_map_objects
from field_asset_editor import FieldAssetEditor
from field_preview_cache import CachedFieldPreview, FieldPreviewCache
from panda3d.core import (
    CollisionNode,
    CollisionRay,
    CollisionSphere,
    CollisionTraverser,
    NodePath,
    Vec3,
)

from game.asset_loader import generate_map_field_preview, load_field_definition
from game.field_generation import instantiate_field
from game.map_repository import load_map_catalog


class PickingTests(unittest.TestCase):
    def setUp(self):
        self.world = NodePath("world")
        ray = CollisionNode("ray")
        ray.setFromCollideMask(2)
        ray.setIntoCollideMask(0)
        ray.addSolid(CollisionRay(0, -100, 0, 0, 1, 0))
        self.ray = self.world.attachNewNode(ray)
        self.queue = MapPickQueue(self.ray)
        self.traverser = CollisionTraverser()
        self.traverser.addCollider(self.ray, self.queue.handler)

    def target(self, parent, name, y=0, size=None):
        node = CollisionNode(name)
        node.setFromCollideMask(0)
        node.setIntoCollideMask(2)
        node.addSolid(CollisionSphere(0, 0, 0, max(size) if size else 1))
        path = parent.attachNewNode(node)
        path.setY(y)
        if size:
            path.setPythonTag("field-pick-size", size)
        return path

    def test_multiple_roots_preserve_objects_gates_gizmos_and_visible_content(self):
        scene = self.world.attachNewNode("scene")
        for i, name in enumerate(("object", "gate", "gizmo")):
            self.target(scene, name, i * 4)
        fields = {}
        for i in range(2):
            fields[str(i)] = self.world.attachNewNode(f"field{i}")
            self.target(fields[str(i)], f"field-boundary{i}", 20 + i * 10, (2, 2, 2))
            self.target(fields[str(i)], f"visible-content{i}", 25 + i * 10)
        editor = SimpleNamespace(
            _scene_root=scene, _field_scene_roots={"map": fields},
            state=SimpleNamespace(selected_map_id="map"),
            _pick_queue=self.queue, _pick_traverser=self.traverser,
        )
        for _ in range(4):
            MapEditor._traverse_map_pickers(editor)
            self.queue.sortEntries()
            names = [self.queue.getEntry(i).getIntoNodePath().getName()
                     for i in range(self.queue.getNumEntries())]
            self.assertEqual(names[:3], ["object", "gate", "gizmo"])
            self.assertEqual(len(names), 7)
        fields["0"].hide()
        MapEditor._traverse_map_pickers(editor)
        self.assertEqual(self.queue.getNumEntries(), 5)
        fields["1"].removeNode()
        MapEditor._traverse_map_pickers(editor)
        self.assertEqual(self.queue.getNumEntries(), 3)

    def test_rotated_elongated_ellipsoid_rejects_old_sphere_empty_space(self):
        root = self.world.attachNewNode("field")
        picker = self.target(root, "ellipsoid", size=(20, 2, 1))
        root.setH(35)
        for x, z, expected in ((0, 0, 1), (0, 3, 0), (18, 0, 0)):
            self.ray.node().modifySolid(0).setOrigin(x, -100, z)
            self.queue.clearEntries()
            self.traverser.traverse(root)
            self.queue.collect()
            self.assertEqual(self.queue.getNumEntries(), expected)
        picker.clearPythonTag("field-pick-size")
        self.queue.clearEntries()
        self.traverser.traverse(root)
        self.queue.collect()
        self.assertEqual(self.queue.getNumEntries(), 1)

    def test_preview_copy_does_not_mutate_source_masks(self):
        original = self.world.attachNewNode("original")
        picker = self.target(original, "picker")
        editor = SimpleNamespace(
            _preview_duplicate_nodes=[], _visual_nodes={"object": original},
            _scene_root=self.world,
        )
        MapEditor._show_object_duplicate_previews(editor, {"start_positions": {"object": (0, 0, 0)}})
        self.assertEqual(picker.node().getIntoCollideMask().getWord(), 2)
        copied = editor._preview_duplicate_nodes[0].find("**/+CollisionNode")
        self.assertEqual(copied.node().getIntoCollideMask().getWord(), 0)
        MapEditor._clear_duplicate_previews(editor)
        self.assertFalse(picker.isEmpty())


class CacheTests(unittest.TestCase):
    def document(self):
        document = next(d for d in load_map_catalog(ROOT) if d.fields)
        return replace(document, fields=(replace(document.fields[0], object_max_count=2),))

    def test_field_area_toggle_hides_outer_and_internal_unless_field_selected(self):
        document = self.document()
        field = document.fields[0]
        asset = load_field_definition(ROOT, field.asset_id)
        root = NodePath("field")
        editor = SimpleNamespace(
            show_field_area_boundaries=SimpleNamespace(get=lambda: False),
            _log=lambda *_args, **_kwargs: None,
            _field_boundary_signatures={},
            _field_boundary_roots={},
            _field_area_boundary_roots={},
            _field_root_picker_nodes={},
            _draw_field_ellipsoid=MapEditor._draw_field_ellipsoid,
            _update_field_boundary_visibility=lambda: MapEditor._update_field_boundary_visibility(editor),
            state=SimpleNamespace(selected_map_id=document.id),
            _selected_kind="object",
            _selected_id=None,
        )

        MapEditor._update_field_boundary(editor, root, field, asset, (document.id, field.instance_id))

        outer = editor._field_boundary_roots[(document.id, field.instance_id)]
        internal = editor._field_area_boundary_roots[(document.id, field.instance_id)]
        self.assertTrue(outer.isHidden())
        self.assertTrue(internal.isHidden())
        editor.show_field_area_boundaries = SimpleNamespace(get=lambda: True)
        MapEditor._toggle_field_area_boundaries(editor)
        self.assertFalse(outer.isHidden())
        self.assertFalse(internal.isHidden())
        editor.show_field_area_boundaries = SimpleNamespace(get=lambda: False)
        MapEditor._toggle_field_area_boundaries(editor)
        self.assertTrue(outer.isHidden())
        self.assertTrue(internal.isHidden())
        editor._selected_kind = "field"
        editor._selected_id = field.instance_id
        MapEditor._update_field_boundary_visibility(editor)
        self.assertFalse(outer.isHidden())
        self.assertTrue(internal.isHidden())
        root.removeNode()

    def test_field_nebula_preview_uses_shared_volume_presentation(self):
        document = next(
            item for item in load_map_catalog(ROOT)
            if any(
                load_field_definition(ROOT, field.asset_id).nebula is not None
                for field in item.fields
            )
        )
        field = next(
            item for item in document.fields
            if load_field_definition(ROOT, item.asset_id).nebula is not None
        )
        definition = instantiate_field(
            load_field_definition(ROOT, field.asset_id), field
        )
        root = NodePath("field")
        editor = SimpleNamespace(
            _field_nebula_nodes={},
            _field_nebula_camera_inside={},
            _field_nebula_noise_texture=None,
            _field_nebula_shader=None,
            show_field_nebula=SimpleNamespace(get=lambda: True),
        )

        MapEditor._create_field_nebula_preview(
            editor, (document.id, field.instance_id), root, definition
        )

        node = editor._field_nebula_nodes[(document.id, field.instance_id)]
        self.assertIsNotNone(node.getShaderInput("nebulaIntensityArea"))
        self.assertEqual(tuple(node.getPos(root)), (0.0, 0.0, 0.0))
        self.assertEqual(tuple(node.getScale()), definition.size)
        self.assertFalse(node.isHidden())
        root.removeNode()

    def test_delete_recreate_and_undo_redo_restore_distinct_lifetimes(self):
        document = self.document()
        state = EditorState(ROOT, (document,))
        cache = FieldPreviewCache()
        field_id = document.fields[0].instance_id
        initial_tokens = state.field_lifetimes(document)
        cache.reconcile(document.id, initial_tokens)
        old = cache.load_map(ROOT, document)[field_id]
        state._commit({document.id: delete_map_objects(document, (field_id,))}, "delete")
        cache.reconcile(document.id, state.field_lifetimes(state.get_map(document.id)))
        state._commit({document.id: document}, "recreate")
        new_tokens = state.field_lifetimes(state.get_map(document.id))
        self.assertIsNot(initial_tokens[field_id], new_tokens[field_id])
        cache.reconcile(document.id, new_tokens)
        self.assertNotIn(field_id, cache.load_map(ROOT, state.get_map(document.id)))
        fresh = cache.renew(ROOT, state.get_map(document.id), field_id)
        state.undo()
        cache.reconcile(document.id, state.field_lifetimes(state.get_map(document.id)))
        state.undo()
        cache.reconcile(document.id, state.field_lifetimes(state.get_map(document.id)))
        self.assertIs(cache.get_map(document.id)[field_id], old)
        state.redo()
        cache.reconcile(document.id, state.field_lifetimes(state.get_map(document.id)))
        state.redo()
        cache.reconcile(document.id, state.field_lifetimes(state.get_map(document.id)))
        self.assertIs(cache.get_map(document.id)[field_id], fresh)

    def test_field_inspector_renders_the_canonical_document_after_commit(self):
        document = next(d for d in load_map_catalog(ROOT) if d.fields)
        state = EditorState(ROOT, (document,))
        field = document.fields[0]
        values = {
            "asset_id": field.asset_id,
            "instance_id": field.instance_id,
            "seed": str(field.seed),
            "object_max_count": str(field.object_max_count),
            "object_spacing": str(field.object_spacing),
            "object_area": str(field.object_area),
            "nebula_intensity_area": str(field.nebula_intensity_area),
            "x": str(field.position[0]),
            "y": str(field.position[1]),
            "z": str(field.position[2]),
            "heading": str(field.rotation_degrees[0]),
            "pitch": str(field.rotation_degrees[1]),
            "roll": str(field.rotation_degrees[2]),
            "size_x": str(field.size[0]),
            "size_y": str(field.size[1]),
            "size_z": str(field.size[2]),
        }
        editor = MapEditor.__new__(MapEditor)
        editor.state = state
        editor.mode = "map"
        editor._selected_kind = "field"
        editor._selected_id = field.instance_id
        editor._form = {key: SimpleNamespace(get=lambda value=value: value)
                        for key, value in values.items()}
        editor.project_root = ROOT
        editor.snap_enabled = SimpleNamespace(get=lambda: False)
        editor.snap_step = SimpleNamespace(get=lambda: "50")
        editor._log = Mock()
        editor.status_var = Mock()
        editor._inspector_error = ""
        rendered = []

        def render_map(candidate):
            state.field_lifetimes(candidate)
            rendered.append(candidate)

        editor._render_map = render_map
        editor._refresh_tree = Mock()
        editor._draw_galaxy = Mock()
        editor._refresh_selection_heading = Mock()
        editor._update_status = Mock()

        self.assertTrue(MapEditor._apply_inspector(editor, refresh=False))
        self.assertIs(rendered[0], state.get_map(document.id))

    def test_focus_selection_uses_field_transform_without_render_node(self):
        document = next(d for d in load_map_catalog(ROOT) if d.fields)
        field = document.fields[0]
        editor = SimpleNamespace(
            mode="map",
            state=SimpleNamespace(
                selected_map_id=document.id,
                selected_object_id=field.instance_id,
                get_map=lambda _map_id: document,
            ),
            _visual_nodes={},
            _scene_root=NodePath("scene"),
            _camera_mode="top",
            _camera_target=Vec3(0),
            _set_camera_mode=Mock(),
            _log=Mock(),
            status_var=Mock(),
        )

        MapEditor._focus_selection(editor)

        self.assertEqual(editor._camera_target, Vec3(*field.position))
        editor._set_camera_mode.assert_called_once_with("top")

    def test_rebuild_uses_generation_frame_not_current_world_frame(self):
        document = self.document()
        definitions, objects = generate_map_field_preview(ROOT, document)
        cached = CachedFieldPreview(definitions[0], tuple(objects))
        world = NodePath("world")
        root = world.attachNewNode("field")
        root.setPos(*definitions[0].position)
        root.setHpr(*definitions[0].rotation_degrees)
        content = root.attachNewNode("content")
        key = (document.id, definitions[0].id)
        editor = SimpleNamespace(
            _field_content_roots={key: content}, _field_generated_nodes={key: []},
            _field_preview_nodes={key: []}, _field_collision_nodes={key: []},
            show_field_preview=SimpleNamespace(get=lambda: True),
            show_field_collisions=SimpleNamespace(get=lambda: False),
            project_root=ROOT, loader=None,
        )
        def model(*args):
            from panda3d.core import Vec3
            return NodePath("model"), Vec3(0), None
        with patch("editor.load_obj_model", side_effect=model), patch(
            "field_preview_cache.generate_map_field_preview", side_effect=AssertionError("unexpected generation")
        ):
            MapEditor._build_field_preview_content(editor, key, cached)
            self.assertGreater(len(editor._field_generated_nodes[key]), 0)
            before = [node.getMat() for node in editor._field_generated_nodes[key]]
            for node, item in zip(editor._field_generated_nodes[key], objects):
                self.assertLess((node.getPos(world) - item.position).length(), 0.1)
            root.setPos(123, 456, 789)
            root.setHpr(67, 21, 15)
            content.getChildren().detach()
            editor._field_generated_nodes[key] = []
            MapEditor._build_field_preview_content(editor, key, cached)
            for matrix, node in zip(before, editor._field_generated_nodes[key]):
                self.assertTrue(matrix.almostEqual(node.getMat(), 0.0001))

    def test_field_shift_drag_is_one_undoable_duplicate_and_move(self):
        document = self.document()
        field = document.fields[0]
        editor = MapEditor.__new__(MapEditor)
        editor.state = EditorState(ROOT, (document,))
        editor.state.select_object(field.instance_id)
        editor.mode = "map"
        editor._scene_root = NodePath("scene")
        editor.render = NodePath("world")
        editor.mouseWatcherNode = SimpleNamespace(hasMouse=lambda: False)
        editor.snap_enabled = SimpleNamespace(get=lambda: False)
        editor.snap_step = SimpleNamespace(get=lambda: "50")
        editor._viewport_selection_box = None
        editor._preview_duplicate_nodes = []
        editor._selected_kind = "field"
        editor._show_error = self.fail
        editor._refresh_all = lambda: None
        editor._log = lambda *_args, **_kwargs: None
        moved = Vec3(*field.position) + Vec3(50, 0, 0)
        visual = NodePath("visual")
        visual.setPos(moved)
        editor._visual_nodes = {field.instance_id: visual}
        editor._viewport_drag = {
            "kind": "move", "start": (10, 10), "current": (20, 10),
            "start_positions": {field.instance_id: Vec3(*field.position)},
            "selected_ids": (field.instance_id,), "target_id": field.instance_id,
            "shift": True, "pending_shift_click": False,
        }
        editor._end_viewport_drag()
        updated = editor.state.get_map(document.id)
        self.assertEqual(len(updated.fields), 2)
        self.assertEqual(updated.fields[0].position, tuple(moved))
        self.assertEqual(updated.fields[1].position, field.position)
        self.assertEqual(editor.state.undo(), "Duplicate and move instances")
        self.assertEqual(editor.state.get_map(document.id), document)
        editor.state.redo()
        self.assertEqual(editor.state.get_map(document.id), updated)


class AssetNavigationTests(unittest.TestCase):
    def editor(self):
        editor = FieldAssetEditor.__new__(FieldAssetEditor)
        editor._baseline = ("saved",)
        editor._snapshot = lambda: ("invalid unsaved raw input",)
        editor.window = Mock()
        editor._save = Mock(return_value=True)
        return editor

    def test_confirmation_all_choices_and_failed_save(self):
        for choice, save_result, expected in (
            (None, True, False), (False, True, True),
            (True, True, True), (True, False, False),
        ):
            with self.subTest(choice=choice, save_result=save_result):
                editor = self.editor()
                editor._save.return_value = save_result
                with patch("field_asset_editor.messagebox.askyesnocancel", return_value=choice):
                    self.assertEqual(editor.confirm_navigation(), expected)
                self.assertEqual(editor._save.call_count, int(choice is True))

    def test_new_close_and_selection_cancel_keep_form(self):
        editor = self.editor()
        editor.asset_ids = ("old", "other")
        editor._loaded_id = "old"
        editor.asset_list = Mock()
        editor.asset_list.curselection.return_value = (1,)
        editor._load_asset = Mock()
        editor._reset_new = Mock()
        with patch("field_asset_editor.messagebox.askyesnocancel", return_value=None):
            editor._select_asset()
            editor._new()
            self.assertFalse(editor._close())
        editor._load_asset.assert_not_called()
        editor._reset_new.assert_not_called()
        editor.window.destroy.assert_not_called()
        editor.asset_list.selection_set.assert_called_with(0)

    def test_real_form_raw_input_dirty_save_failure_and_all_navigation_paths(self):
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        try:
            editor = FieldAssetEditor(root, ROOT, Mock())
            editor.window.withdraw()
            editor._load_asset(editor.asset_ids[0])
            self.assertEqual(editor._snapshot(), editor._baseline)
            editor.name_var.set("Unsaved name")
            # Preserve even invalid disabled numeric controls, without parsing.
            numeric = next(control for key, control in editor.function_controls.items()
                           if key not in editor.object_rows and not isinstance(control, dict))
            numeric.set("invalid")
            dirty = editor._snapshot()
            with patch("field_asset_editor.messagebox.askyesnocancel", return_value=None):
                editor._new()
                editor.refresh()
                self.assertFalse(editor._close())
            self.assertEqual(editor._snapshot(), dirty)
            with patch("field_asset_editor.messagebox.askyesnocancel", return_value=True), patch(
                "field_asset_editor.save_field_asset_atomic", side_effect=ValueError("validation failure")
            ):
                self.assertFalse(editor.confirm_navigation())
            self.assertEqual(editor._snapshot(), dirty)
            with patch("field_asset_editor.messagebox.askyesnocancel", return_value=False):
                editor._new()
            self.assertIsNone(editor._loaded_id)
            self.assertEqual(editor._snapshot(), editor._baseline)
            editor.name_var.set("Dirty new name")
            with patch("field_asset_editor.messagebox.askyesnocancel", return_value=False):
                self.assertTrue(editor._close())
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
