"""Authoritative map-editor session state and undo/redo history."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from pathlib import Path
from collections.abc import Callable, Iterable
from typing import Any

from panda3d.core import Quat, Vec3
from game.asset_loader import AssetLoadError, load_object_definition
from game.map_repository import validate_map_catalog
from game.map_schema import MapDocument, MapHighway, MapHighwayGate, MapObject


SKYBOX_IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".tga", ".dds"})
DUPLICATE_DRAG_THRESHOLD = 5.0
MAX_VISIBLE_GRID_LINES_PER_AXIS = 512


def discover_skyboxes(project_root: str | Path) -> tuple[str, ...]:
    root = Path(project_root) / "content" / "textures" / "skyboxes"
    if not root.is_dir():
        return ()
    return tuple(
        path.relative_to(project_root).as_posix()
        for path in sorted(root.iterdir())
        if path.is_file() and path.suffix.lower() in SKYBOX_IMAGE_SUFFIXES
    )


def discover_object_assets(
    project_root: str | Path,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    root = Path(project_root).expanduser().resolve()
    asset_root = root / "assets" / "objects"
    if not asset_root.is_dir():
        return (), ()
    valid_ids = []
    errors = []
    for path in sorted(asset_root.iterdir()):
        if not path.is_dir() or not (path / "object.json").is_file():
            continue
        try:
            valid_ids.append(load_object_definition(root, path.name).id)
        except AssetLoadError as error:
            errors.append(str(error))
    return tuple(valid_ids), tuple(errors)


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
    if command in {"new_object", "new_highway", "objects_menu"}:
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


def insert_gate_before(
    gates: tuple[MapHighwayGate, ...], selected_id: str, gate: MapHighwayGate
) -> tuple[MapHighwayGate, ...]:
    index = next((index for index, item in enumerate(gates) if item.instance_id == selected_id), None)
    if index is None:
        raise KeyError(selected_id)
    return (*gates[:index], gate, *gates[index:])


def gate_position_after(
    gate_centers: tuple[tuple[float, float, float], ...],
    selected_index: int,
    local_passage_offset: tuple[float, float, float],
) -> tuple[float, float, float]:
    if not gate_centers or not 0 <= selected_index < len(gate_centers):
        raise ValueError("A valid selected Highway Gate is required")
    values = (*local_passage_offset, *(value for center in gate_centers for value in center))
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Highway Gate centers and offsets must be finite")
    current = gate_centers[selected_index]
    if selected_index + 1 < len(gate_centers):
        following = gate_centers[selected_index + 1]
        desired_center = tuple((current[axis] + following[axis]) * 0.5 for axis in range(3))
    elif selected_index > 0:
        previous = gate_centers[selected_index - 1]
        desired_center = tuple(
            current[axis] + current[axis] - previous[axis]
            for axis in range(3)
        )
    else:
        desired_center = (current[0], current[1] + 100.0, current[2])
    return tuple(
        desired_center[axis] - local_passage_offset[axis]
        for axis in range(3)
    )


def move_map_objects(
    document: MapDocument, positions: dict[str, tuple[float, float, float]]
) -> MapDocument:
    fields = tuple(
        replace(item, position=positions[item.instance_id])
        if item.instance_id in positions else item
        for item in document.fields
    )
    objects = tuple(
        replace(item, position=positions[item.instance_id]) if item.instance_id in positions else item
        for item in document.objects
    )
    highways = tuple(
        replace(highway, gates=tuple(
            replace(gate, position=positions[gate.instance_id]) if gate.instance_id in positions else gate
            for gate in highway.gates
        ))
        for highway in document.highways
    )
    return replace(document, fields=fields, asteroids=objects, highways=highways)


def grid_line_coordinates(
    bounds: tuple[float, float, float, float],
    spacing: float,
    max_lines_per_axis: int = MAX_VISIBLE_GRID_LINES_PER_AXIS,
) -> tuple[tuple[float, ...], tuple[float, ...]]:
    if not math.isfinite(spacing) or spacing <= 0.0:
        raise ValueError("Grid spacing must be a finite positive number")
    if type(max_lines_per_axis) is not int or max_lines_per_axis < 1:
        raise ValueError("Maximum grid line count must be a positive integer")
    min_x, min_y, max_x, max_y = bounds
    if not all(math.isfinite(value) for value in bounds) or min_x > max_x or min_y > max_y:
        raise ValueError("Grid view bounds are invalid")
    x_start = math.floor(min_x / spacing) - 1
    x_end = math.ceil(max_x / spacing) + 1
    y_start = math.floor(min_y / spacing) - 1
    y_end = math.ceil(max_y / spacing) + 1

    def coordinates(start: int, end: int) -> tuple[float, ...]:
        stride = max(1, math.ceil((end - start + 1) / max_lines_per_axis))
        indices = list(range(start, end + 1, stride))
        if start <= 0 <= end and 0 not in indices:
            indices.append(0)
            indices.sort()
        return tuple(index * spacing for index in indices)

    return (
        coordinates(x_start, x_end),
        coordinates(y_start, y_end),
    )


def pixels_to_world_translation(
    dx: float,
    dy: float,
    right: tuple[float, float, float],
    up: tuple[float, float, float],
    units_per_pixel: float,
) -> tuple[float, float, float]:
    values = (dx, dy, units_per_pixel, *right, *up)
    if not all(math.isfinite(value) for value in values) or units_per_pixel <= 0.0:
        raise ValueError("Viewport movement contains invalid values")
    return tuple(
        (right[index] * dx - up[index] * dy) * units_per_pixel
        for index in range(3)
    )


def rotate_position(
    position: tuple[float, float, float],
    pivot: tuple[float, float, float],
    axis: str,
    degrees: float,
) -> tuple[float, float, float]:
    axes = {"x": Vec3(1, 0, 0), "y": Vec3(0, 1, 0), "z": Vec3(0, 0, 1)}
    if axis not in axes or not math.isfinite(degrees):
        raise ValueError("Rotation axis or angle is invalid")
    rotation = Quat()
    rotation.setFromAxisAngle(degrees, axes[axis])
    rotated = rotation.xform(Vec3(*position) - Vec3(*pivot)) + Vec3(*pivot)
    return tuple(float(value) for value in rotated)


def highway_rotation_pivot(
    gate_positions: Iterable[tuple[float, float, float]],
) -> tuple[float, float, float]:
    positions = tuple(gate_positions)
    if not positions or not all(
        math.isfinite(value) for position in positions for value in position
    ):
        raise ValueError("Highway rotation pivot requires valid gate positions")
    return tuple(
        math.fsum(position[axis] for position in positions) / len(positions)
        for axis in range(3)
    )


def rotate_hpr(
    hpr: tuple[float, float, float], axis: str, degrees: float
) -> tuple[float, float, float]:
    axes = {"x": Vec3(1, 0, 0), "y": Vec3(0, 1, 0), "z": Vec3(0, 0, 1)}
    if axis not in axes or not math.isfinite(degrees) or not all(math.isfinite(value) for value in hpr):
        raise ValueError("Rotation is invalid")
    original = Quat()
    original.setHpr(Vec3(*hpr))
    delta = Quat()
    delta.setFromAxisAngle(degrees, axes[axis])
    result = delta * original
    result.normalize()
    return tuple(float(value) for value in result.getHpr())


def rotate_map_objects(
    document: MapDocument,
    transforms: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]],
) -> MapDocument:
    fields = tuple(
        replace(
            item,
            position=transforms[item.instance_id][0],
            rotation_degrees=transforms[item.instance_id][1],
        )
        if item.instance_id in transforms
        else item
        for item in document.fields
    )
    objects = tuple(
        replace(
            item,
            position=transforms[item.instance_id][0],
            rotation_degrees=transforms[item.instance_id][1],
        )
        if item.instance_id in transforms
        else item
        for item in document.objects
    )
    highways = tuple(
        replace(
            highway,
            gates=tuple(
                replace(gate, position=transform[0], rotation_degrees=transform[1])
                if (transform := transforms.get(gate.instance_id)) is not None
                else gate
                for gate in highway.gates
            ),
        )
        for highway in document.highways
    )
    return replace(document, fields=fields, asteroids=objects, highways=highways)


def duplicate_map_objects(
    document: MapDocument,
    selected_ids: Iterable[str],
    allocate_id: Callable[[str, set[str]], str],
) -> MapDocument:
    selected = set(selected_ids)
    if not selected:
        return document

    used_ids = {
        item.instance_id for item in document.fields
    } | {
        item.instance_id for item in document.objects
    } | {
        highway.instance_id for highway in document.highways
    } | {
        gate.instance_id for highway in document.highways for gate in highway.gates
    }

    def fresh(prefix: str) -> str:
        instance_id = allocate_id(prefix, used_ids)
        used_ids.add(instance_id)
        return instance_id

    copied_objects = [
        replace(item, instance_id=fresh(f"{item.instance_id}_copy"))
        for item in document.objects
        if item.instance_id in selected
    ]
    copied_fields = [
        replace(item, instance_id=fresh(f"{item.instance_id}_copy"))
        for item in document.fields
        if item.instance_id in selected
    ]
    copied_highways: list[MapHighway] = []
    changed_highways: list[MapHighway] = []
    for highway in document.highways:
        if highway.instance_id in selected:
            copied_gates = tuple(
                replace(gate, instance_id=fresh(f"{gate.instance_id}_copy"))
                for gate in highway.gates
            )
            copied_highways.append(
                replace(
                    highway,
                    instance_id=fresh(f"{highway.instance_id}_copy"),
                    gates=copied_gates,
                )
            )
            changed_highways.append(highway)
            continue

        gates = highway.gates
        for gate in highway.gates:
            if gate.instance_id in selected:
                copied_gate = replace(
                    gate, instance_id=fresh(f"{gate.instance_id}_copy")
                )
                gates = insert_gate_before(gates, gate.instance_id, copied_gate)
        changed_highways.append(replace(highway, gates=gates))

    return replace(
        document,
        fields=(*document.fields, *copied_fields),
        asteroids=(*document.objects, *copied_objects),
        highways=(*changed_highways, *copied_highways),
    )


def duplicate_map_document(
    document: MapDocument,
    new_map_id: str,
    allocate_id: Callable[[str, set[str]], str],
) -> MapDocument:
    existing_ids = {
        item.instance_id for item in document.fields
    } | {
        item.instance_id for item in document.objects
    } | {
        highway.instance_id for highway in document.highways
    } | {
        gate.instance_id for highway in document.highways for gate in highway.gates
    }

    def fresh(instance_id: str) -> str:
        result = allocate_id(f"{instance_id}_copy", existing_ids)
        existing_ids.add(result)
        return result

    id_map = {
        instance_id: fresh(instance_id)
        for instance_id in (
            [item.instance_id for item in document.objects]
            + [item.instance_id for item in document.fields]
            + [highway.instance_id for highway in document.highways]
            + [gate.instance_id for highway in document.highways for gate in highway.gates]
        )
    }
    objects = tuple(
        replace(item, instance_id=id_map[item.instance_id])
        for item in document.objects
    )
    fields = tuple(
        replace(item, instance_id=id_map[item.instance_id])
        for item in document.fields
    )
    highways = tuple(
        replace(
            highway,
            instance_id=id_map[highway.instance_id],
            gates=tuple(
                replace(gate, instance_id=id_map[gate.instance_id])
                for gate in highway.gates
            ),
        )
        for highway in document.highways
    )
    return replace(
        document,
        id=new_map_id,
        name=f"{document.name} Copy",
        fields=fields,
        asteroids=objects,
        highways=highways,
    )


def delete_map_objects(document: MapDocument, instance_ids: tuple[str, ...]) -> MapDocument:
    deleting = set(instance_ids)
    highways = []
    for highway in document.highways:
        if highway.instance_id in deleting:
            continue
        gates = tuple(gate for gate in highway.gates if gate.instance_id not in deleting)
        if len(gates) < 2:
            raise ValueError(f"Highway '{highway.instance_id}' requires at least two gates")
        highways.append(replace(highway, gates=gates))
    return replace(
        document,
        fields=tuple(item for item in document.fields if item.instance_id not in deleting),
        asteroids=tuple(item for item in document.objects if item.instance_id not in deleting),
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
        # Keep document references alongside tokens (no id reuse). History uses
        # these immutable documents, so undo restores the same placement lifetime.
        self._field_lifetimes = {}
        for document in initial.values():
            self._field_lifetimes[id(document)] = (
                document, {item.instance_id: object() for item in document.fields}
            )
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
            [item.instance_id for item in document.fields]
            + [item.instance_id for item in document.objects]
            + [highway.instance_id for highway in document.highways]
            + [gate.instance_id for highway in document.highways for gate in highway.gates]
        )

    def update_map(self, document: MapDocument, label: str = "Edit map") -> None:
        if document.id not in self._maps:
            raise KeyError(document.id)
        self._commit({**self._maps, document.id: document}, label)

    def update_maps(self, documents: tuple[MapDocument, ...], label: str = "Edit maps") -> None:
        updated = dict(self._maps)
        for document in documents:
            if document.id not in updated:
                raise KeyError(document.id)
            updated[document.id] = document
        self._commit(updated, label)

    def update_catalog(
        self, documents: Iterable[MapDocument], label: str = "Edit map catalog"
    ) -> None:
        updated = {document.id: document for document in documents}
        self._commit(updated, label)

    def create_map(self, document: MapDocument) -> None:
        if document.id in self._maps:
            raise ValueError(f"Map-ID ist bereits vorhanden: {document.id}")
        self._commit({**self._maps, document.id: document}, "Create map")
        self.select_map(document.id)

    def delete_map(self, map_id: str) -> None:
        if map_id not in self._maps:
            raise KeyError(map_id)
        updated = {key: value for key, value in self._maps.items() if key != map_id}
        self._commit(updated, "Delete map")
        if self.selected_map_id == map_id:
            self.select_map(next(iter(self._maps), None))

    def delete_maps(self, map_ids: tuple[str, ...]) -> None:
        deleting = set(map_ids)
        if not deleting <= self._maps.keys():
            raise KeyError(next(iter(deleting - self._maps.keys())))
        if not deleting:
            return
        updated = {key: value for key, value in self._maps.items() if key not in deleting}
        self._commit(updated, "Delete maps")
        remaining = tuple(map_id for map_id in self.selected_map_ids if map_id not in deleting)
        if not remaining:
            remaining = tuple(self._maps)[:1]
        self.select_maps(remaining)

    def undo(self) -> str:
        if not self.can_undo:
            raise IndexError("Nothing to undo")
        self._history_index -= 1
        entry = self._history[self._history_index]
        self._maps = dict(entry.before)
        self._discard_invalid_selection()
        return entry.label

    def redo(self) -> str:
        if not self.can_redo:
            raise IndexError("Nothing to redo")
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

    def field_lifetimes(self, document: MapDocument) -> dict:
        return dict(self._field_lifetimes[id(document)][1])

    def _commit(self, updated: dict[str, MapDocument], label: str) -> None:
        if updated == self._maps:
            return
        validated = validate_map_catalog(self.project_root, updated.values())
        next_maps = {document.id: document for document in validated}
        for map_id, document in tuple(next_maps.items()):
            previous = self._maps.get(document.id)
            tokens = self.field_lifetimes(previous) if previous is not None else {}
            if document is not previous and id(document) in self._field_lifetimes:
                document = replace(document)
                next_maps[map_id] = document
            self._field_lifetimes[id(document)] = (
                document,
                {item.instance_id: tokens.get(item.instance_id, object())
                 for item in document.fields},
            )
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
