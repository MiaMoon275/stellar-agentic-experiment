"""Session cache for generated field preview data."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from game.asset_loader import (
    AssetLoadError,
    MapObjectInstance,
    generate_map_field_preview,
)
from game.field_generation import FieldDefinition
from game.map_schema import MapDocument


@dataclass(frozen=True)
class CachedFieldPreview:
    definition: FieldDefinition
    objects: tuple[MapObjectInstance, ...]


class FieldPreviewCache:
    def __init__(self) -> None:
        self._maps: dict[str, dict[str, CachedFieldPreview]] = {}
        self._loaded_maps: set[str] = set()
        self._lifetimes = {}
        self._archived = {}

    def reconcile(self, map_id: str, lifetimes: dict) -> set[str]:
        """Swap live caches by placement lifetime; retain snapshots for undo."""
        old = self._lifetimes.get(map_id, {})
        previews = self._maps.setdefault(map_id, {})
        changed = {key for key in old.keys() | lifetimes.keys()
                   if old.get(key) is not lifetimes.get(key)}
        for key in changed:
            cached = previews.pop(key, None)
            if cached is not None and key in old:
                self._archived[(map_id, old[key])] = cached
            restored = self._archived.get((map_id, lifetimes.get(key)))
            if restored is not None:
                previews[key] = restored
        self._lifetimes[map_id] = dict(lifetimes)
        return changed

    def load_map(
        self, project_root: str | Path, document: MapDocument
    ) -> dict[str, CachedFieldPreview]:
        if document.id not in self._loaded_maps:
            previews: dict[str, CachedFieldPreview] = {}
            field_ids = tuple(field.instance_id for field in document.fields)
            if field_ids:
                self._generate(project_root, document, field_ids, previews)
            self._maps[document.id] = previews
            self._loaded_maps.add(document.id)
        return self.get_map(document.id)

    def is_loaded(self, map_id: str) -> bool:
        return map_id in self._loaded_maps

    def get_map(self, map_id: str) -> dict[str, CachedFieldPreview]:
        return dict(self._maps.get(map_id, {}))

    def renew(
        self, project_root: str | Path, document: MapDocument, field_id: str
    ) -> CachedFieldPreview:
        if not any(field.instance_id == field_id for field in document.fields):
            raise KeyError(field_id)
        previews = self._maps.setdefault(document.id, {})
        self._generate(project_root, document, (field_id,), previews)
        self._loaded_maps.add(document.id)
        return previews[field_id]

    def clear(self) -> None:
        self._maps.clear()
        self._loaded_maps.clear()
        self._lifetimes.clear()
        self._archived.clear()

    @staticmethod
    def _generate(
        project_root: str | Path,
        document: MapDocument,
        field_ids: tuple[str, ...],
        previews: dict[str, CachedFieldPreview],
    ) -> None:
        definitions, objects = generate_map_field_preview(
            project_root, document, field_instance_ids=field_ids
        )
        definitions_by_id = {definition.id: definition for definition in definitions}
        if set(definitions_by_id) != set(field_ids):
            raise AssetLoadError("Field-Vorschaugenerator lieferte nicht alle angeforderten Felder")
        objects_by_field: dict[str, list[MapObjectInstance]] = {
            field_id: [] for field_id in field_ids
        }
        for item in objects:
            if item.field_id not in objects_by_field:
                raise AssetLoadError(
                    f"Field-Vorschaugenerator lieferte unerwartete Field-ID: {item.field_id!r}"
                )
            objects_by_field[item.field_id].append(item)
        for field_id in field_ids:
            previews[field_id] = CachedFieldPreview(
                definitions_by_id[field_id], tuple(objects_by_field[field_id])
            )
