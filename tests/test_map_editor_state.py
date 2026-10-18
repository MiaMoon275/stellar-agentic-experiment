import tempfile
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "map-editor"))
from editor_state import EditorState, rename_map
from game.map_repository import MapRepositoryError
from game.map_schema import parse_map_document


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
