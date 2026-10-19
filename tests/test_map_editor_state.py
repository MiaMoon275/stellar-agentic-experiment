import tempfile
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "map-editor"))
from editor_state import EditorState, rename_map
from game.map_repository import MapRepositoryError, load_map_catalog
from game.map_schema import parse_map_document
from editor_state import delete_map_objects, move_map_objects


class MapEditorStateTests(unittest.TestCase):
    @staticmethod
    def _document(map_id: str, x: int = 0) -> object:
        return parse_map_document({
            "id": map_id,
            "name": map_id.title(),
            "asset_type": "map",
            "schema_version": 1,
            "faction_id": None,
            "visible_by_default": True,
            "galaxy_position": {"x": x, "y": 0, "z": 0},
            "fields": [],
            "stargates": [],
            "stations": [],
            "asteroids": [],
            "highways": [],
        })

    def test_undo_redo_and_saved_state_track_dirty_map_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            original = self._document("sol")
            state = EditorState(temporary_directory, (original,))

            state.update_map(rename_map(original, "Home System"), "Map umbenennen")
            self.assertTrue(state.is_dirty)
            self.assertEqual(state.dirty_map_ids, frozenset({"sol"}))
            self.assertEqual(state.undo(), "Map umbenennen")
            self.assertFalse(state.is_dirty)
            self.assertEqual(state.redo(), "Map umbenennen")
            state.mark_saved("sol")
            self.assertFalse(state.is_dirty)

    def test_map_creation_deletion_and_selection_are_undoable(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            sol = self._document("sol")
            state = EditorState(temporary_directory, (sol,))
            luna = self._document("luna", x=1)

            state.create_map(luna)
            state.select_map("luna")
            self.assertEqual(state.selected_map_id, "luna")
            state.delete_map("luna")
            self.assertNotIn("luna", {document.id for document in state.maps})
            state.undo()
            self.assertIn("luna", {document.id for document in state.maps})
            state.undo()
            self.assertNotIn("luna", {document.id for document in state.maps})

    def test_update_rejects_conflicting_galaxy_cell_without_mutating_state(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            state = EditorState(
                temporary_directory,
                (self._document("sol"), self._document("luna", x=1)),
            )

            with self.assertRaisesRegex(MapRepositoryError, "Galaxy-Zelle"):
                state.update_map(replace(state.get_map("luna"), galaxy_position=(0, 0, 99)))

            self.assertEqual(state.get_map("luna").galaxy_position, (1, 0, 0))
            self.assertFalse(state.is_dirty)

    def test_map_selection_anchor_supports_control_toggle_and_shift_range(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            state = EditorState(
                temporary_directory,
                (self._document("sol"), self._document("luna", 1), self._document("terra", 2)),
            )
            order = ("sol", "luna", "terra")

            state.select_map("sol")
            state.select_map("terra", shift=True, order=order)
            self.assertEqual(state.selected_map_ids, order)
            self.assertEqual(state.map_selection_anchor_id, "sol")
            self.assertEqual(state.last_selected_map_id, "terra")
            state.select_map("luna", control=True, order=order)
            self.assertEqual(state.selected_map_ids, ("sol", "terra"))
            self.assertEqual(state.map_selection_anchor_id, "luna")

    def test_group_map_update_validates_final_positions_and_is_one_history_action(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            sol = self._document("sol", 0)
            luna = self._document("luna", 1)
            state = EditorState(temporary_directory, (sol, luna))
            state.select_maps(("sol", "luna"))

            state.update_maps((
                replace(sol, galaxy_position=(1, 0, 17)),
                replace(luna, galaxy_position=(0, 0, -4)),
            ), "Maps verschieben")
            self.assertEqual(state.get_map("sol").galaxy_position, (1, 0, 17))
            self.assertEqual(state.get_map("luna").galaxy_position, (0, 0, -4))
            self.assertEqual(state.undo(), "Maps verschieben")
            self.assertEqual(state.get_map("sol").galaxy_position, (0, 0, 0))
            self.assertEqual(state.get_map("luna").galaxy_position, (1, 0, 0))
            self.assertEqual(state.redo(), "Maps verschieben")
            self.assertEqual(state.get_map("sol").galaxy_position, (1, 0, 17))

    def test_group_map_update_rejects_conflicting_final_xy_without_partial_change(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            sol = self._document("sol", 0)
            luna = self._document("luna", 1)
            state = EditorState(temporary_directory, (sol, luna))

            with self.assertRaisesRegex(MapRepositoryError, "Galaxy-Zelle"):
                state.update_maps((
                    replace(sol, galaxy_position=(2, 0, 17)),
                    replace(luna, galaxy_position=(2, 0, -4)),
                ))

            self.assertEqual(state.get_map("sol"), sol)
            self.assertEqual(state.get_map("luna"), luna)
            self.assertFalse(state.can_undo)

    def test_group_map_delete_is_one_undoable_action(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            state = EditorState(
                temporary_directory,
                (self._document("sol"), self._document("luna", 1), self._document("terra", 2)),
            )
            state.select_maps(("sol", "luna"))

            state.delete_maps(state.selected_map_ids)

            self.assertEqual(tuple(document.id for document in state.maps), ("terra",))
            self.assertEqual(state.undo(), "Maps löschen")
            self.assertEqual({document.id for document in state.maps}, {"sol", "luna", "terra"})
            self.assertEqual(state.redo(), "Maps löschen")
            self.assertEqual(tuple(document.id for document in state.maps), ("terra",))

    def test_group_object_move_is_one_undoable_action(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        document = next(item for item in load_map_catalog(project_root) if item.asteroids)
        state = EditorState(project_root, (document,))
        selected = document.asteroids[:2]
        positions = {
            item.instance_id: (item.position[0] + 3.0, item.position[1] + 4.0, item.position[2])
            for item in selected
        }
        changed = move_map_objects(document, positions)

        state.update_map(changed, "Instanzen verschieben")

        self.assertEqual(state.undo(), "Instanzen verschieben")
        self.assertEqual(state.get_map(document.id), document)
        self.assertEqual(state.redo(), "Instanzen verschieben")
        self.assertEqual(state.get_map(document.id), changed)

    def test_group_object_delete_is_one_undoable_action(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        document = next(item for item in load_map_catalog(project_root) if len(item.asteroids) >= 2)
        state = EditorState(project_root, (document,))
        deleting = tuple(item.instance_id for item in document.asteroids[:2])
        changed = delete_map_objects(document, deleting)

        state.update_map(changed, "Objekte löschen")

        self.assertEqual(state.undo(), "Objekte löschen")
        self.assertEqual(state.get_map(document.id), document)
        self.assertEqual(state.redo(), "Objekte löschen")
        self.assertEqual(state.get_map(document.id), changed)
