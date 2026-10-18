"""Authoritative map-editor session state and undo/redo history."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from game.map_repository import validate_map_catalog
from game.map_schema import MapDocument


@dataclass(frozen=True)
class HistoryEntry:
    label: str
    before: dict[str, MapDocument]
    after: dict[str, MapDocument]


class EditorState:
    def __init__(self, project_root: str | Path, documents: tuple[MapDocument, ...]) -> None:
        self.project_root = Path(project_root).expanduser().resolve()
        initial = {document.id: document for document in documents}
        validate_map_catalog(self.project_root, initial.values())
        self._maps = initial
        self._saved_maps = dict(initial)
        self._history: list[HistoryEntry] = []
        self._history_index = 0
        self.selected_map_id: str | None = next(iter(initial), None)
        self.selected_object_id: str | None = None

    @property
    def maps(self) -> tuple[MapDocument, ...]:
        return tuple(self._maps.values())

    @property
    def dirty_map_ids(self) -> frozenset[str]:
        map_ids = self._maps.keys() | self._saved_maps.keys()
        return frozenset(
            map_id
            for map_id in map_ids
            if self._maps.get(map_id) != self._saved_maps.get(map_id)
        )

    @property
    def is_dirty(self) -> bool:
        return bool(self.dirty_map_ids)

    @property
    def can_undo(self) -> bool:
        return self._history_index > 0

    @property
    def can_redo(self) -> bool:
        return self._history_index < len(self._history)

    def get_map(self, map_id: str) -> MapDocument:
        return self._maps[map_id]

    def select_map(self, map_id: str | None) -> None:
        if map_id is not None and map_id not in self._maps:
            raise KeyError(map_id)
        self.selected_map_id = map_id
        self.selected_object_id = None

    def select_object(self, instance_id: str | None) -> None:
        if instance_id is not None and not any(
            instance_id in {asteroid.instance_id for asteroid in document.asteroids}
            | {highway.instance_id for highway in document.highways}
            | {gate.instance_id for highway in document.highways for gate in highway.gates}
            for document in self._maps.values()
        ):
            raise KeyError(instance_id)
        self.selected_object_id = instance_id

    def update_map(self, document: MapDocument, label: str = "Map ändern") -> None:
        if document.id not in self._maps:
            raise KeyError(document.id)
        self._commit({**self._maps, document.id: document}, label)

    def create_map(self, document: MapDocument) -> None:
        if document.id in self._maps:
            raise ValueError(f"Map-ID ist bereits vorhanden: {document.id}")
        self._commit({**self._maps, document.id: document}, "Map erstellen")
        self.select_map(document.id)

    def delete_map(self, map_id: str) -> None:
        if map_id not in self._maps:
            raise KeyError(map_id)
        updated = {key: value for key, value in self._maps.items() if key != map_id}
        self._commit(updated, "Map löschen")
        if self.selected_map_id == map_id:
            self.select_map(next(iter(self._maps), None))

    def undo(self) -> str:
        if not self.can_undo:
            raise IndexError("Nichts rückgängig zu machen")
        self._history_index -= 1
        entry = self._history[self._history_index]
        self._maps = dict(entry.before)
        self._discard_invalid_selection()
        return entry.label

    def redo(self) -> str:
        if not self.can_redo:
            raise IndexError("Nichts wiederherzustellen")
        entry = self._history[self._history_index]
        self._history_index += 1
        self._maps = dict(entry.after)
        self._discard_invalid_selection()
        return entry.label

    def mark_saved(self, map_id: str) -> None:
        if map_id not in self._maps:
            raise KeyError(map_id)
        self._saved_maps[map_id] = self._maps[map_id]

    def mark_deleted_saved(self, map_id: str) -> None:
        if map_id in self._maps:
            raise ValueError(f"Map {map_id!r} existiert weiterhin im Editorzustand")
        self._saved_maps.pop(map_id, None)

    def _commit(self, updated: dict[str, MapDocument], label: str) -> None:
        if updated == self._maps:
            return
        validated = validate_map_catalog(self.project_root, updated.values())
        next_maps = {document.id: document for document in validated}
        self._history = self._history[:self._history_index]
        self._history.append(HistoryEntry(label, dict(self._maps), next_maps))
        self._history_index += 1
        self._maps = next_maps
        self._discard_invalid_selection()

    def _discard_invalid_selection(self) -> None:
        if self.selected_map_id not in self._maps:
            self.selected_map_id = next(iter(self._maps), None)
        if self.selected_object_id is not None:
            try:
                self.select_object(self.selected_object_id)
            except KeyError:
                self.selected_object_id = None


def rename_map(document: MapDocument, name: str) -> MapDocument:
    """Change a display name without changing its stable map identity."""
    return replace(document, name=name)
