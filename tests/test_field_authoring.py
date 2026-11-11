import json
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "map-editor"))

from editor import MapEditor
from editor_state import (
    EditorState,
    delete_map_objects,
    duplicate_map_objects,
    move_map_objects,
    rotate_map_objects,
)
from field_asset_state import (
    delete_field_asset,
    discover_field_assets,
    save_field_asset_atomic,
)
from field_preview_cache import FieldPreviewCache

from game.asset_loader import generate_map_field_preview
from game.field_functions import FIELD_FUNCTION_TYPES
from game.field_generation import instantiate_field, parse_field_asset
from game.map_repository import load_map_catalog, save_map_document
from game.map_schema import MapFieldInstance, parse_map_document, serialize_map_document


def _field_asset(asset_id="test_nebula"):
    return {
        "id": asset_id,
        "name": "Test Nebula",
        "asset_type": "field",
        "schema_version": 2,
        "functions": {
            "nebula": {
                "density": 0.5,
                "color": {"r": 0.3, "g": 0.4, "b": 0.8},
            }
        },
    }


def _document(fields=()):
    return parse_map_document({
        "id": "test_map",
        "name": "Test Map",
        "asset_type": "map",
        "schema_version": 3,
        "faction_id": None,
        "visible_by_default": True,
        "galaxy_position": {"x": 0, "y": 0, "z": 0},
        "fields": [
            {
                "instance_id": item.instance_id,
                "asset_id": item.asset_id,
                "position": dict(zip(("x", "y", "z"), item.position)),
                "rotation_degrees": dict(zip(
                    ("heading", "pitch", "roll"), item.rotation_degrees
                )),
                "size": dict(zip(("x", "y", "z"), item.size)),
                "seed": item.seed,
                "object_max_count": item.object_max_count,
                **({"object_spacing": item.object_spacing} if item.object_spacing is not None else {}),
                "object_area": item.object_area,
                "nebula_intensity_area": item.nebula_intensity_area,
            }
            for item in fields
        ],
        "stargates": [],
        "stations": [],
        "objects": [],
        "highways": [],
    })


class FieldAuthoringTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.project_root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def _save_test_asset(self):
        return save_field_asset_atomic(
            self.project_root, "test_nebula", "Test Nebula",
            _field_asset()["functions"],
        )

    def test_field_asset_save_is_canonical_and_unknown_functions_are_rejected(self):
        path = self._save_test_asset()
        saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(saved, _field_asset())
        with self.assertRaisesRegex(ValueError, "Nicht registrierte"):
            save_field_asset_atomic(
                self.project_root, "bad_field", "Bad",
                {"npc_spawn": {"count": 1}},
            )
        self.assertFalse((self.project_root / "assets" / "fields" / "bad_field").exists())

    def test_failed_atomic_replace_preserves_previous_asset_and_cleans_temporary_file(self):
        path = self._save_test_asset()
        original = path.read_bytes()
        with (
            patch("field_asset_state.os.replace", side_effect=OSError("disk error")),
            self.assertRaisesRegex(OSError, "atomically"),
        ):
            save_field_asset_atomic(
                self.project_root, "test_nebula", "Changed",
                _field_asset()["functions"], previous_id="test_nebula",
            )
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(tuple(path.parent.glob(".field-*.tmp")), ())

    def test_field_catalog_rejects_unresolved_object_asset_references(self):
        path = self.project_root / "assets" / "fields" / "broken_field" / "field.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({
            "id": "broken_field",
            "name": "Broken",
            "asset_type": "field",
            "schema_version": 2,
            "functions": {
                "objects": {
                    "assets": [{
                        "asset_id": "missing_object", "weight": 1,
                        "minimum_scale": 1, "maximum_scale": 1,
                    }]
                }
            },
        }), encoding="utf-8")
        identifiers, errors = discover_field_assets(self.project_root)
        self.assertEqual(identifiers, ())
        self.assertEqual(len(errors), 1)
        self.assertIn("missing_object", errors[0])

    def test_registered_functions_expose_labels_contracts_and_editor_controls(self):
        self.assertEqual(set(FIELD_FUNCTION_TYPES), {"objects", "nebula"})
        for identifier, function_type in FIELD_FUNCTION_TYPES.items():
            self.assertEqual(function_type.identifier, identifier)
            self.assertTrue(function_type.label)
            self.assertTrue(function_type.tooltip)
            self.assertTrue(function_type.schema)
            self.assertTrue(function_type.editor_controls)
            payload = (
                {"assets": [{
                    "asset_id": "asteroid_mk1", "weight": 1,
                    "minimum_scale": 1, "maximum_scale": 2,
                }]}
                if identifier == "objects"
                else {"density": 0.5, "color": {"r": 0.1, "g": 0.2, "b": 0.3}}
            )
            self.assertEqual(function_type.serialize(payload), payload)

    def test_object_field_asset_checks_typed_asset_references(self):
        from field_asset_state import validate_field_asset_data

        choices = {
            "objects": {
                "assets": [{
                    "asset_id": "asteroid_mk1", "weight": 1,
                    "minimum_scale": 1, "maximum_scale": 2,
                }]
            }
        }
        value = validate_field_asset_data(ROOT, "valid_objects", "Valid", choices)
        self.assertEqual(value["functions"], choices)
        choices["objects"]["assets"][0]["asset_id"] = "not_an_object"
        with self.assertRaisesRegex(ValueError, "nicht gefunden"):
            validate_field_asset_data(ROOT, "invalid_objects", "Invalid", choices)

    def test_referenced_field_asset_cannot_be_deleted_and_unreferenced_asset_can(self):
        self._save_test_asset()
        field = MapFieldInstance(
            "field_001", "test_nebula", (1.0, 2.0, 3.0), (0.0, 0.0, 0.0),
            (40.0, 50.0, 60.0), 7,
        )
        document = _document((field,))
        save_map_document(self.project_root, document)
        self.assertEqual(load_map_catalog(self.project_root)[0].fields, (field,))
        with self.assertRaisesRegex(ValueError, "test_map"):
            delete_field_asset(self.project_root, "test_nebula")
        with self.assertRaisesRegex(ValueError, "test_map"):
            save_field_asset_atomic(
                self.project_root, "renamed_nebula", "Renamed",
                _field_asset()["functions"], previous_id="test_nebula",
            )
        empty_root = self.project_root / "empty"
        save_field_asset_atomic(
            empty_root, "unused_field", "Unused",
            _field_asset("unused_field")["functions"],
        )
        delete_field_asset(empty_root, "unused_field")
        self.assertFalse(
            (empty_root / "assets" / "fields" / "unused_field" / "field.json").exists()
        )

    def test_unsaved_map_references_also_block_asset_deletion(self):
        self._save_test_asset()
        field = MapFieldInstance(
            "field_001", "test_nebula", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0),
            (10.0, 10.0, 10.0), 1,
        )
        with self.assertRaisesRegex(ValueError, "test_map"):
            delete_field_asset(
                self.project_root, "test_nebula",
                additional_documents=(_document((field,)),),
            )

    def test_field_placements_move_rotate_duplicate_delete_and_undo(self):
        self._save_test_asset()
        original = MapFieldInstance(
            "field_001", "test_nebula", (1.0, 2.0, 3.0), (0.0, 0.0, 0.0),
            (40.0, 50.0, 60.0), 7,
        )
        document = _document((original,))
        moved = move_map_objects(document, {"field_001": (4.0, 5.0, 6.0)})
        self.assertEqual(moved.fields[0].position, (4.0, 5.0, 6.0))
        rotated = rotate_map_objects(moved, {"field_001": ((7.0, 8.0, 9.0), (10.0, 20.0, 30.0))})
        self.assertEqual(rotated.fields[0].rotation_degrees, (10.0, 20.0, 30.0))
        duplicate = duplicate_map_objects(
            rotated, ("field_001",),
            lambda prefix, used: f"{prefix}_copy",
        )
        self.assertEqual(len(duplicate.fields), 2)
        self.assertNotEqual(duplicate.fields[0].instance_id, duplicate.fields[1].instance_id)
        deleted = delete_map_objects(duplicate, (duplicate.fields[0].instance_id,))
        self.assertEqual(len(deleted.fields), 1)

        state = EditorState(self.project_root, (document,))
        state.select_object("field_001")
        self.assertEqual(state.selected_object_id, "field_001")
        state.update_map(moved, "Move field")
        self.assertEqual(state.get_map("test_map").fields[0].position, (4.0, 5.0, 6.0))
        state.undo()
        self.assertEqual(state.get_map("test_map").fields[0].position, original.position)
        state.redo()
        self.assertEqual(state.get_map("test_map").fields[0].position, moved.fields[0].position)

    def test_map_wide_instance_identity_includes_fields(self):
        field = MapFieldInstance(
            "shared_id", "test_nebula", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0),
            (10.0, 10.0, 10.0), 1,
        )
        raw = serialize_map_document(_document((field,)))
        raw["objects"] = [{
            "instance_id": "shared_id",
            "asset_id": "asteroid_mk1",
            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
            "rotation_degrees": {"heading": 0.0, "pitch": 0.0, "roll": 0.0},
        }]
        with self.assertRaisesRegex(ValueError, "Doppelte map-lokale Instanz-ID"):
            parse_map_document(raw)

    def test_objects_only_field_uses_full_ellipsoid_effective_object_area(self):
        asset = {
            "id": "objects_only",
            "name": "Objects Only",
            "asset_type": "field",
            "schema_version": 2,
            "functions": {
                "objects": {
                    "assets": [{
                        "asset_id": "asteroid_mk1",
                        "weight": 1,
                        "minimum_scale": 1,
                        "maximum_scale": 1,
                    }]
                }
            },
        }
        parsed = parse_field_asset(asset, "objects_only")
        instance = MapFieldInstance(
            "field_001", "objects_only", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0),
            (100.0, 100.0, 100.0), 1, object_spacing=0.0, object_area=0.75,
        )
        self.assertEqual(instantiate_field(parsed, instance).object_area, 1.0)

    def test_field_inspector_applies_area_defaults_when_functions_change(self):
        fields_root = self.project_root / "assets" / "fields"
        for asset_id, functions in (
            ("objects_only", {
                "objects": {"assets": [{
                    "asset_id": "asteroid_mk1", "weight": 1,
                    "minimum_scale": 1, "maximum_scale": 2,
                }]}
            }),
            ("objects_nebula", {
                "objects": {"assets": [{
                    "asset_id": "asteroid_mk1", "weight": 1,
                    "minimum_scale": 1, "maximum_scale": 2,
                }]},
                "nebula": {
                    "density": 0.5,
                    "color": {"r": 0.3, "g": 0.4, "b": 0.8},
                },
            }),
        ):
            path = fields_root / asset_id / "field.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({
                "id": asset_id, "name": asset_id, "asset_type": "field",
                "schema_version": 2, "functions": functions,
            }), encoding="utf-8")

        initial = MapFieldInstance(
            "field_001", "objects_only", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0),
            (100.0, 100.0, 100.0), 3, object_spacing=5.0, object_area=0.75,
        )

        class State:
            selected_map_id = "test_map"
            selected_object_id = "field_001"

            def __init__(self):
                self.document = _document((initial,))

            def get_map(self, _map_id):
                return self.document

            def update_map(self, document, _label):
                self.document = document

        editor = object.__new__(MapEditor)
        editor.project_root = self.project_root
        editor.state = State()
        editor.mode = "map"
        editor._selected_kind = "field"
        editor._selected_id = "field_001"
        editor._inspector_error = ""
        editor._form = {
            key: SimpleNamespace(get=lambda value=value: value)
            for key, value in {
                "instance_id": "field_001", "asset_id": "objects_only",
                "x": "0", "y": "0", "z": "0",
                "heading": "0", "pitch": "0", "roll": "0",
                "size_x": "100", "size_y": "100", "size_z": "100",
                "seed": "3", "object_max_count": "500", "object_spacing": "5",
            }.items()
        }
        editor._snap_position = lambda position: position
        editor._log = lambda *_args, **_kwargs: None
        editor._render_map = lambda _document: None
        editor._refresh_tree = lambda: None
        editor._draw_galaxy = lambda: None
        editor._refresh_selection_heading = lambda: None
        editor._update_status = lambda: None
        editor.status_var = SimpleNamespace(set=lambda _value: None)
        editor.inspector_error_var = SimpleNamespace(set=lambda _value: None)

        self.assertTrue(editor._apply_inspector(refresh=False))
        self.assertEqual(editor.state.document.fields[0].object_area, 1.0)

        editor._form["asset_id"] = SimpleNamespace(get=lambda: "objects_nebula")
        self.assertTrue(editor._apply_inspector(refresh=False))
        self.assertEqual(editor.state.document.fields[0].object_area, 0.75)

    def test_shared_preview_generator_is_repeatable_and_reports_requested_count(self):
        field = MapFieldInstance(
            "field_preview", "asteroid_belt", (0.0, 0.0, 0.0),
            (0.0, 0.0, 0.0), (1000.0, 1000.0, 1000.0), 31,
            object_max_count=2, object_spacing=0.0,
        )
        document = _document((field,))
        first_fields, first_objects = generate_map_field_preview(ROOT, document)
        second_fields, second_objects = generate_map_field_preview(ROOT, document)
        self.assertEqual(first_fields, second_fields)
        self.assertEqual(first_objects, second_objects)
        self.assertEqual(len(first_objects), 2)
        self.assertEqual(first_fields[0].object_max_count, 2)
        second_field = replace(field, instance_id="field_preview_2", position=(500.0, 0.0, 0.0))
        ordered = _document((field, second_field))
        reversed_fields = replace(ordered, fields=tuple(reversed(ordered.fields)))
        _, forward_objects = generate_map_field_preview(ROOT, ordered)
        _, reverse_objects = generate_map_field_preview(ROOT, reversed_fields)
        self.assertEqual(
            sorted(forward_objects, key=lambda item: item.instance_id),
            sorted(reverse_objects, key=lambda item: item.instance_id),
        )

    def test_preview_cache_generates_only_on_map_load_or_explicit_renew(self):
        self._save_test_asset()
        first = MapFieldInstance(
            "field_001", "test_nebula", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0),
            (10.0, 10.0, 10.0), 1,
        )
        second = replace(first, instance_id="field_002")
        document = _document((first, second))
        cache = FieldPreviewCache()
        with patch(
            "field_preview_cache.generate_map_field_preview",
            wraps=generate_map_field_preview,
        ) as generate:
            initial = cache.load_map(self.project_root, document)
            self.assertEqual(set(initial), {"field_001", "field_002"})
            self.assertEqual(generate.call_count, 1)

            moved = replace(
                document,
                fields=(replace(first, position=(5.0, 0.0, 0.0)), second),
            )
            self.assertEqual(cache.load_map(self.project_root, moved), initial)
            self.assertEqual(generate.call_count, 1)

            added = replace(
                moved,
                fields=(*moved.fields, replace(first, instance_id="field_003")),
            )
            self.assertNotIn("field_003", cache.load_map(self.project_root, added))
            self.assertEqual(generate.call_count, 1)

            cache.renew(self.project_root, added, "field_003")
            self.assertEqual(generate.call_count, 2)
            self.assertEqual(generate.call_args.kwargs["field_instance_ids"], ("field_003",))


if __name__ == "__main__":
    unittest.main()
