"""Authoritative map-editor session state and undo/redo history."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from game.map_repository import validate_map_catalog
from game.map_schema import MapDocument, MapHighwayGate


SKYBOX_IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".tga", ".dds"})


def discover_skyboxes(project_root: str | Path) -> tuple[str, ...]:
    root = Path(project_root) / "content" / "textures" / "skyboxes"
    if not root.is_dir():
        return ()
    return tuple(
        path.relative_to(project_root).as_posix()
        for path in sorted(root.iterdir())
        if path.is_file() and path.suffix.lower() in SKYBOX_IMAGE_SUFFIXES
    )


def is_text_input_focus(widget: Any) -> bool:
    if widget is None:
        return False
    if getattr(widget, "winfo_class", None) is None:
        return False
    return widget.winfo_class() in {"Entry", "TEntry", "TCombobox", "TSpinbox", "Text"}


def menu_command_enabled(
    command: str,
    mode: str,
    *,
    selected_map_count: int = 0,
    selected_object_count: int = 0,
    selected_kind: str | None = None,
) -> bool:
    if command == "open_map":
        return mode == "galaxy" and selected_map_count == 1
    if command == "delete":
        return selected_map_count > 0 if mode == "galaxy" else selected_object_count > 0
    if command in {"new_asteroid", "new_highway", "objects_menu"}:
        return mode == "map"
    if command == "new_gate":
        return mode == "map" and selected_kind in {"gate", "highway"}
    if command.startswith("map_view_"):
        return mode == "map"
    raise KeyError(command)


def insert_gate_after(
    gates: tuple[MapHighwayGate, ...], selected_id: str | None, gate: MapHighwayGate
) -> tuple[MapHighwayGate, ...]:
    index = next((index for index, item in enumerate(gates) if item.instance_id == selected_id), len(gates) - 1)
    return (*gates[:index + 1], gate, *gates[index + 1:])


def move_map_objects(
    document: MapDocument, positions: dict[str, tuple[float, float, float]]
) -> MapDocument:
    asteroids = tuple(
        replace(item, position=positions[item.instance_id]) if item.instance_id in positions else item
        for item in document.asteroids
    )
    highways = tuple(
        replace(highway, gates=tuple(
            replace(gate, position=positions[gate.instance_id]) if gate.instance_id in positions else gate
            for gate in highway.gates
        ))
        for highway in document.highways
    )
    return replace(document, asteroids=asteroids, highways=highways)


def delete_map_objects(document: MapDocument, instance_ids: tuple[str, ...]) -> MapDocument:
    deleting = set(instance_ids)
    highways = []
    for highway in document.highways:
        if highway.instance_id in deleting:
            continue
        gates = tuple(gate for gate in highway.gates if gate.instance_id not in deleting)
        if len(gates) < 2:
            raise ValueError(f"Highway '{highway.instance_id}' benötigt mindestens zwei Gates")
        highways.append(replace(highway, gates=gates))
    return replace(
        document,
        asteroids=tuple(item for item in document.asteroids if item.instance_id not in deleting),
        highways=tuple(highways),
    )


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
        self.selected_map_ids: tuple[str, ...] = tuple(initial)[:1]
        self.map_selection_anchor_id: str | None = self.selected_map_ids[0] if self.selected_map_ids else None
        self.last_selected_map_id: str | None = self.map_selection_anchor_id
        self.selected_object_ids: tuple[str, ...] = ()
        self.object_selection_anchor_id: str | None = None
        self.last_selected_object_id: str | None = None

    @property
    def selected_map_id(self) -> str | None:
        return self.last_selected_map_id

    @property
    def selected_object_id(self) -> str | None:
        return self.last_selected_object_id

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

    def select_map(
        self,
        map_id: str | None,
        *,
        control: bool = False,
        shift: bool = False,
        order: tuple[str, ...] | None = None,
    ) -> None:
        if map_id is None:
            self.selected_map_ids = ()
            self.last_selected_map_id = None
            self.map_selection_anchor_id = None
        elif map_id not in self._maps:
            raise KeyError(map_id)
        else:
            self.selected_map_ids, self.map_selection_anchor_id, self.last_selected_map_id = (
                self._select_from_order(
                    self.selected_map_ids,
                    self.map_selection_anchor_id,
                    self.last_selected_map_id,
                    map_id,
                    tuple(order or self._maps),
                    control,
                    shift,
                )
            )
        self.select_objects(())

    def select_maps(self, map_ids: tuple[str, ...]) -> None:
        if any(map_id not in self._maps for map_id in map_ids):
            raise KeyError(next(map_id for map_id in map_ids if map_id not in self._maps))
        self.selected_map_ids = tuple(dict.fromkeys(map_ids))
        self.last_selected_map_id = self.selected_map_ids[-1] if self.selected_map_ids else None
        self.map_selection_anchor_id = self.last_selected_map_id
        self.select_objects(())

    def select_object(
        self,
        instance_id: str | None,
        *,
        control: bool = False,
        shift: bool = False,
        order: tuple[str, ...] | None = None,
    ) -> None:
        if instance_id is None:
            self.select_objects(())
            return
        available = self._object_ids(self.selected_map_id)
        if instance_id not in available:
            raise KeyError(instance_id)
        self.selected_object_ids, self.object_selection_anchor_id, self.last_selected_object_id = (
            self._select_from_order(
                self.selected_object_ids,
                self.object_selection_anchor_id,
                self.last_selected_object_id,
                instance_id,
                tuple(order or available),
                control,
                shift,
            )
        )

    def select_objects(self, instance_ids: tuple[str, ...]) -> None:
        available = set(self._object_ids(self.selected_map_id))
        if any(instance_id not in available for instance_id in instance_ids):
            raise KeyError(next(instance_id for instance_id in instance_ids if instance_id not in available))
        self.selected_object_ids = tuple(dict.fromkeys(instance_ids))
        self.last_selected_object_id = self.selected_object_ids[-1] if self.selected_object_ids else None
        self.object_selection_anchor_id = self.last_selected_object_id

    @staticmethod
    def _select_from_order(
        selected: tuple[str, ...],
        anchor: str | None,
        last_selected: str | None,
        item_id: str,
        order: tuple[str, ...],
        control: bool,
        shift: bool,
    ) -> tuple[tuple[str, ...], str | None, str | None]:
        if shift and anchor in order:
            start, end = sorted((order.index(anchor), order.index(item_id)))
            selected = tuple(order[start:end + 1])
            return selected, anchor, item_id
        if control:
            if item_id in selected:
                selected = tuple(value for value in selected if value != item_id)
                last_selected = selected[-1] if selected else None
            else:
                selected = (*selected, item_id)
                last_selected = item_id
            return selected, item_id, last_selected
        return (item_id,), item_id, item_id

    def _object_ids(self, map_id: str | None) -> tuple[str, ...]:
        if map_id is None or map_id not in self._maps:
            return ()
        document = self._maps[map_id]
        return tuple(
            [item.instance_id for item in document.asteroids]
            + [highway.instance_id for highway in document.highways]
            + [gate.instance_id for highway in document.highways for gate in highway.gates]
        )

    def update_map(self, document: MapDocument, label: str = "Map ändern") -> None:
        if document.id not in self._maps:
            raise KeyError(document.id)
        self._commit({**self._maps, document.id: document}, label)

    def update_maps(self, documents: tuple[MapDocument, ...], label: str = "Maps ändern") -> None:
        updated = dict(self._maps)
        for document in documents:
            if document.id not in updated:
                raise KeyError(document.id)
            updated[document.id] = document
        self._commit(updated, label)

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

    def delete_maps(self, map_ids: tuple[str, ...]) -> None:
        deleting = set(map_ids)
        if not deleting <= self._maps.keys():
            raise KeyError(next(iter(deleting - self._maps.keys())))
        if not deleting:
            return
        updated = {key: value for key, value in self._maps.items() if key not in deleting}
        self._commit(updated, "Maps löschen")
        remaining = tuple(map_id for map_id in self.selected_map_ids if map_id not in deleting)
        if not remaining:
            remaining = tuple(self._maps)[:1]
        self.select_maps(remaining)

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
        valid_maps = set(self._maps)
        self.selected_map_ids = tuple(map_id for map_id in self.selected_map_ids if map_id in valid_maps)
        if not self.selected_map_ids:
            self.selected_map_ids = tuple(self._maps)[:1]
        if self.last_selected_map_id not in self.selected_map_ids:
            self.last_selected_map_id = self.selected_map_ids[-1] if self.selected_map_ids else None
        if self.map_selection_anchor_id not in self.selected_map_ids:
            self.map_selection_anchor_id = self.last_selected_map_id
        valid_objects = set(self._object_ids(self.selected_map_id))
        self.selected_object_ids = tuple(
            instance_id for instance_id in self.selected_object_ids if instance_id in valid_objects
        )
        if self.last_selected_object_id not in self.selected_object_ids:
            self.last_selected_object_id = self.selected_object_ids[-1] if self.selected_object_ids else None
        if self.object_selection_anchor_id not in self.selected_object_ids:
            self.object_selection_anchor_id = self.last_selected_object_id


def rename_map(document: MapDocument, name: str) -> MapDocument:
    """Change a display name without changing its stable map identity."""
    return replace(document, name=name)
