import tempfile
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "map-editor"))
from editor_state import EditorState, rename_map
from game.map_repository import MapRepositoryError, load_map_catalog
from game.map_schema import MapAsteroid, MapHighway, MapHighwayGate, parse_map_document
from editor_state import (
    delete_map_objects,
    duplicate_map_document,
    duplicate_map_objects,
    gate_position_after,
    grid_line_coordinates,
    highway_rotation_pivot,
    move_map_objects,
    pixels_to_world_translation,
    rotate_hpr,
    rotate_map_objects,
    rotate_position,
)


def allocate_instance_id(prefix, existing):
    index = 1
    while f"{prefix}_{index:03d}" in existing:
        index += 1
    return f"{prefix}_{index:03d}"


class MapEditorStateTests(unittest.TestCase):
    @staticmethod
    def _document(map_id: str, x: int = 0) -> object:
        return parse_map_document({
            "id": map_id,
            "name": map_id.title(),
            "asset_type": "map",
            "schema_version": 3,
            "faction_id": None,
            "visible_by_default": True,
            "galaxy_position": {"x": x, "y": 0, "z": 0},
            "fields": [],
            "stargates": [],
            "stations": [],
            "objects": [],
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
            self.assertEqual(state.undo(), "Delete maps")
            self.assertEqual({document.id for document in state.maps}, {"sol", "luna", "terra"})
            self.assertEqual(state.redo(), "Delete maps")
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

    def test_grid_lines_cover_view_bounds_with_spacing_padding(self) -> None:
        coordinates_x, coordinates_y = grid_line_coordinates(
            (-75.0, -20.0, 120.0, 60.0), 50.0
        )
        self.assertEqual(
            coordinates_x,
            (-150.0, -100.0, -50.0, 0.0, 50.0, 100.0, 150.0, 200.0),
        )
        self.assertEqual(coordinates_y, (-100.0, -50.0, 0.0, 50.0, 100.0, 150.0))
        with self.assertRaises(ValueError):
            grid_line_coordinates((0.0, 0.0, 1.0, 1.0), 0.0)

    def test_new_gate_placement_uses_midpoint_or_route_extrapolation(self) -> None:
        centers = ((0.0, 0.0, 0.0), (0.0, 100.0, 0.0))
        offset = (0.0, 0.0, 5.0)

        inserted_between = gate_position_after(centers, 0, offset)
        appended = gate_position_after(centers, 1, offset)

        self.assertEqual(inserted_between, (0.0, 50.0, -5.0))
        self.assertEqual(appended, (0.0, 200.0, -5.0))
        with self.assertRaises(ValueError):
            gate_position_after(centers, 2, offset)

    def test_dense_grid_uses_bounded_viewport_geometry_and_preserves_grid_alignment(self) -> None:
        lines_x, lines_y = grid_line_coordinates(
            (-100_000.0, -100_000.0, 100_000.0, 100_000.0), 0.1
        )
        self.assertLessEqual(len(lines_x), 513)
        self.assertLessEqual(len(lines_y), 513)
        self.assertIn(0.0, lines_x)
        self.assertIn(0.0, lines_y)
        self.assertTrue(all(abs(value / 0.1 - round(value / 0.1)) < 1e-7 for value in lines_x))

    def test_viewport_drag_maps_pixels_to_visible_camera_axes(self) -> None:
        translation = pixels_to_world_translation(
            10.0, -20.0, (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), 0.5
        )
        self.assertEqual(translation, (5.0, 10.0, 0.0))
        front_view = pixels_to_world_translation(
            0.0, -10.0, (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), 2.0
        )
        self.assertEqual(front_view, (0.0, 0.0, 20.0))

    def test_rotation_helpers_apply_world_axis_delta_and_preserve_instance_data(self) -> None:
        position = rotate_position((1.0, 0.0, 0.0), (0.0, 0.0, 0.0), "z", 90.0)
        rotation = rotate_hpr((0.0, 0.0, 0.0), "z", 90.0)
        self.assertAlmostEqual(position[0], 0.0, places=5)
        self.assertAlmostEqual(position[1], 1.0, places=5)
        self.assertAlmostEqual(rotation[0], 90.0, places=4)

        document = self._document("sol")
        item = MapAsteroid("object_a", "asset_a", (1.0, 0.0, 0.0))
        document = replace(document, asteroids=(item,))
        changed = rotate_map_objects(document, {
            "object_a": (position, rotation),
        })
        self.assertEqual(changed.objects[0].position, position)
        self.assertEqual(changed.objects[0].rotation_degrees, rotation)

    def test_highway_rotation_uses_mean_gate_origin_as_composite_pivot(self) -> None:
        first = MapHighwayGate("gate_a", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        second = MapHighwayGate("gate_b", (2.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        pivot = highway_rotation_pivot((first.position, second.position))
        self.assertEqual(pivot, (1.0, 0.0, 0.0))
        changed = rotate_map_objects(
            replace(
                self._document("sol"),
                highways=(MapHighway(
                    "highway_a", "gate_asset", 800.0, 20.0, (first, second), 30.0, 1.0, 0
                ),),
            ),
            {
                gate.instance_id: (
                    rotate_position(gate.position, pivot, "z", 90.0),
                    rotate_hpr(gate.rotation_degrees, "z", 90.0),
                )
                for gate in (first, second)
            },
        )
        rotated = changed.highways[0].gates
        self.assertAlmostEqual(rotated[0].position[0], 1.0, places=5)
        self.assertAlmostEqual(rotated[0].position[1], -1.0, places=5)
        self.assertAlmostEqual(rotated[1].position[0], 1.0, places=5)
        self.assertAlmostEqual(rotated[1].position[1], 1.0, places=5)

    def test_object_and_gate_duplication_has_fresh_ids_and_gate_copy_precedes_source(self) -> None:
        first = MapHighwayGate("gate_a", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        second = MapHighwayGate("gate_b", (1.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        highway = MapHighway("highway_a", "gate_asset", 800.0, 20.0, (first, second), 30.0, 1.0, 0)
        item = MapAsteroid("object_a", "asset_a", (2.0, 3.0, 4.0))
        document = replace(self._document("sol"), asteroids=(item,), highways=(highway,))

        copied = duplicate_map_objects(
            document, ("object_a", "gate_a"), allocate_instance_id
        )
        self.assertEqual(copied.objects[0], item)
        self.assertEqual(copied.objects[1].asset_id, item.asset_id)
        self.assertEqual(copied.objects[1].position, item.position)
        gates = copied.highways[0].gates
        self.assertEqual(gates[0].instance_id, "gate_a_copy_001")
        self.assertEqual(gates[1].instance_id, "gate_a")
        self.assertEqual(gates[2].instance_id, "gate_b")

    def test_selected_highway_duplicates_descendant_gates_once(self) -> None:
        first = MapHighwayGate("gate_a", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        second = MapHighwayGate("gate_b", (1.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        highway = MapHighway("highway_a", "gate_asset", 800.0, 20.0, (first, second), 30.0, 1.0, 0)
        document = replace(self._document("sol"), highways=(highway,))
        copied = duplicate_map_objects(
            document, ("highway_a", "gate_a"), allocate_instance_id
        )
        self.assertEqual(len(copied.highways), 2)
        self.assertEqual(len(copied.highways[1].gates), 2)
        self.assertEqual(len({gate.instance_id for route in copied.highways for gate in route.gates}), 4)

    def test_map_duplication_assigns_fresh_local_instance_ids(self) -> None:
        first = MapHighwayGate("gate_a", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        second = MapHighwayGate("gate_b", (1.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        highway = MapHighway("highway_a", "gate_asset", 800.0, 20.0, (first, second), 30.0, 1.0, 0)
        item = MapAsteroid("object_a", "asset_a", (2.0, 3.0, 4.0))
        document = replace(self._document("sol"), asteroids=(item,), highways=(highway,))
        copied = duplicate_map_document(document, "sol_copy", allocate_instance_id)

        self.assertEqual(copied.id, "sol_copy")
        self.assertEqual(copied.galaxy_position, document.galaxy_position)
        self.assertNotEqual(copied.objects[0].instance_id, item.instance_id)
        self.assertNotEqual(copied.highways[0].instance_id, highway.instance_id)
        self.assertTrue(
            set(gate.instance_id for gate in copied.highways[0].gates).isdisjoint(
                gate.instance_id for gate in highway.gates
            )
        )

    def test_catalog_copy_and_move_is_one_atomic_history_action(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            sol = self._document("sol", 0)
            luna = self._document("luna", 1)
            state = EditorState(temporary_directory, (sol, luna))
            copy = duplicate_map_document(sol, "sol_copy", allocate_instance_id)
            moved_sol = replace(sol, galaxy_position=(3, 0, 9))

            state.update_catalog((moved_sol, luna, copy), "Maps duplizieren und verschieben")

            self.assertEqual(
                {item.id: item.galaxy_position for item in state.maps},
                {"sol": (3, 0, 9), "luna": (1, 0, 0), "sol_copy": (0, 0, 0)},
            )
            self.assertEqual(state.undo(), "Maps duplizieren und verschieben")
            self.assertEqual(state.maps, (sol, luna))
            self.assertEqual(state.redo(), "Maps duplizieren und verschieben")

            conflicting_copy = replace(copy, galaxy_position=(1, 0, 50))
            before = state.maps
            with self.assertRaises(MapRepositoryError):
                state.update_catalog((moved_sol, luna, conflicting_copy))
            self.assertEqual(state.maps, before)
