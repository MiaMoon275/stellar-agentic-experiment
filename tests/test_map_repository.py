import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from game.map_repository import (
    MapRepositoryError,
    delete_map_document,
    discover_map_ids,
    load_map_catalog,
    save_map_catalog_atomic,
    save_map_document,
    validate_map_catalog,
)
from game.map_schema import MapDocument, parse_map_document


class MapRepositoryTests(unittest.TestCase):
    @staticmethod
    def _document(map_id: str, position: tuple[int, int, int] = (0, 0, 0)) -> MapDocument:
        return parse_map_document({
            "id": map_id,
            "name": map_id.title(),
            "asset_type": "map",
            "schema_version": 3,
            "faction_id": None,
            "visible_by_default": True,
            "galaxy_position": {"x": position[0], "y": position[1], "z": position[2]},
            "fields": [],
            "stargates": [],
            "stations": [],
            "objects": [],
            "highways": [],
        })

    def test_catalog_rejects_occupied_xy_even_when_z_differs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            with self.assertRaisesRegex(MapRepositoryError, "Galaxy-Zelle"):
                validate_map_catalog(root, (
                    self._document("sol", (2, -1, 0)),
                    self._document("luna", (2, -1, 5)),
                ))

    def test_save_discovers_and_reloads_map(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            document = self._document("sol", (0, 0, 4))

            path = save_map_document(root, document, (document,))

            self.assertTrue(path.is_file())
            self.assertEqual(discover_map_ids(root), ("sol",))
            self.assertEqual(load_map_catalog(root), (document,))

    def test_failed_atomic_replace_preserves_old_map_and_cleans_temporary_file(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            original = self._document("sol")
            path = save_map_document(root, original, (original,))
            original_bytes = path.read_bytes()
            changed = replace(original, name="Changed")

            with (
                patch(
                    "game.map_repository.os.replace",
                    side_effect=OSError("blocked"),
                ),
                self.assertRaisesRegex(MapRepositoryError, "atomar gespeichert"),
            ):
                save_map_document(root, changed, (changed,))

            self.assertEqual(path.read_bytes(), original_bytes)
            self.assertEqual(tuple(path.parent.glob(".map-*.tmp")), ())

    def test_catalog_save_rolls_back_earlier_files_when_later_replace_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            original = (self._document("sol"), self._document("luna", (1, 0, 0)))
            save_map_catalog_atomic(root, original)
            original_bytes = {
                map_id: (root / "assets" / "sols" / map_id / "map.json").read_bytes()
                for map_id in ("sol", "luna")
            }
            changed = (replace(original[0], name="Changed Sol"), replace(original[1], name="Changed Luna"))
            real_replace = os.replace
            calls = 0

            def fail_second_replace(source, destination):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise OSError("second replace blocked")
                real_replace(source, destination)

            with (
                patch(
                    "game.map_repository.os.replace",
                    side_effect=fail_second_replace,
                ),
                self.assertRaisesRegex(
                    MapRepositoryError, "Katalog konnte nicht sicher gespeichert"
                ),
            ):
                save_map_catalog_atomic(root, changed)

            for map_id, expected in original_bytes.items():
                path = root / "assets" / "sols" / map_id / "map.json"
                self.assertEqual(path.read_bytes(), expected)
                self.assertEqual(tuple(path.parent.glob(".map-*.tmp")), ())

    def test_delete_removes_only_existing_map_document(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            document = self._document("sol")
            path = save_map_document(root, document, (document,))

            delete_map_document(root, "sol")

            self.assertFalse(path.exists())
            with self.assertRaisesRegex(MapRepositoryError, "existiert nicht"):
                delete_map_document(root, "sol")


if __name__ == "__main__":
    unittest.main()
