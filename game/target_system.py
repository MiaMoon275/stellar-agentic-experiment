"""Authoritative interactive-object registry and selected target ID."""

from __future__ import annotations

from dataclasses import dataclass
import math

from game.damage import DamageableState
import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from game.damage import DamageableState


@dataclass
class TargetObject:
    """One runtime instance; ``id`` is unique while ``asset_id`` may be shared."""

    id: str
    name: str
    category: str
    position: tuple[float, float, float]
    collision_radius: float
    interactive: bool = True
    asset_id: str | None = None
    scene_node: object | None = None
    faction: str | None = None
    active: bool = True
    destroyed: bool = False
    damage_state: DamageableState | None = None
    targetable: bool = True

    @property
    def instance_id(self) -> str:
        return self.id


class TargetManager:
    """Own interactive runtime instances and one explicitly selected target ID."""

    def __init__(self) -> None:
        self._objects: dict[str, TargetObject] = {}
        self.selected_id: str | None = None

    def register(self, target: TargetObject, before_id: str | None = None) -> None:
        if target.id in self._objects:
            raise ValueError(f"Doppelte Weltobjekt-ID: {target.id}")
        try:
            collision_radius = float(target.collision_radius)
        except (OverflowError, TypeError, ValueError) as error:
            raise ValueError(
                "Weltobjekt benötigt eine Instanz-ID und einen positiven Kollisionsradius"
            ) from error
        if (
            not target.id
            or isinstance(target.collision_radius, bool)
            or not isinstance(target.collision_radius, (int, float))
            or not math.isfinite(collision_radius)
            or target.collision_radius <= 0.0
        ):
            raise ValueError("Weltobjekt benötigt eine Instanz-ID und einen positiven Kollisionsradius")
        if before_id is None or before_id not in self._objects:
            self._objects[target.id] = target
            return
        ordered_objects: dict[str, TargetObject] = {}
        for object_id, existing in self._objects.items():
            if object_id == before_id:
                ordered_objects[target.id] = target
            ordered_objects[object_id] = existing
        self._objects = ordered_objects

    def unregister(self, target_id: str) -> TargetObject | None:
        target = self._objects.pop(target_id, None)
        if target is not None:
            target.active = False
        if self.selected_id == target_id:
            self.selected_id = None
        return target

    def select_target(self, target_id: str | None) -> bool:
        if target_id is None:
            self.selected_id = None
            return True
        target = self._objects.get(target_id)
        if (
            target is None
            or not target.interactive
            or not target.targetable
            or not target.active
            or target.destroyed
        ):
            return False
        self.selected_id = target_id
        return True

    def clear_target(self) -> None:
        self.selected_id = None

    def update_position(self, target_id: str, position: tuple[float, float, float]) -> bool:
        target = self._objects.get(target_id)
        if target is None or not target.active or target.destroyed:
            return False
        target.position = position
        return True

    def get(self, target_id: str) -> TargetObject | None:
        return self._objects.get(target_id)

    def current_target(self) -> TargetObject | None:
        if self.selected_id is None:
            return None
        target = self._objects.get(self.selected_id)
        if target is None or not target.active or target.destroyed:
            self.clear_target()
            return None
        return target

    def objects(self) -> tuple[TargetObject, ...]:
        return tuple(self._objects.values())
