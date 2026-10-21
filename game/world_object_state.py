"""Graphics-free world-object lifecycle rules and a bounded state-store contract."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
import re
from typing import Any, Protocol

from game.damage import DamageResult, DamageSystem


_ID_PATTERN = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*\Z")


@dataclass
class WorldObjectState:
    map_id: str
    instance_id: str
    maximum_shield: float | None
    maximum_hull: float | None
    shield: float | None
    hull: float | None
    active: bool = True
    destroyed: bool = False
    respawn_at: datetime | None = None


class WorldObjectStateStore(Protocol):
    """Per-instance state access required by the object lifecycle."""

    def read(self, map_id: str, instance_id: str) -> WorldObjectState | None: ...

    def write(self, state: WorldObjectState) -> None: ...


class InMemoryWorldObjectStateStore:
    """Validated in-memory implementation; it does not survive process restart."""

    def __init__(self) -> None:
        self._states: dict[tuple[str, str], dict[str, Any]] = {}
        self._generated_slot_signatures: dict[tuple[str, str], str] = {}

    def read(self, map_id: str, instance_id: str) -> WorldObjectState | None:
        _validate_identity(map_id, instance_id)
        raw = self._states.get((map_id, instance_id))
        return deserialize_world_object_state(raw) if raw is not None else None

    def write(self, state: WorldObjectState) -> None:
        data = serialize_world_object_state(state)
        self._states[(state.map_id, state.instance_id)] = data

    def validate_generated_slots(
        self, map_id: str, expected: Mapping[str, str]
    ) -> None:
        """Reject changed or removed generated slots while their state exists."""
        if not isinstance(map_id, str) or not _ID_PATTERN.fullmatch(map_id):
            raise ValueError("Ungültige map_id für generierte Field-Instanzen")
        if any(
            not isinstance(instance_id, str)
            or not _ID_PATTERN.fullmatch(instance_id)
            or not isinstance(signature, str)
            or not re.fullmatch(r"[0-9a-f]{64}", signature)
            for instance_id, signature in expected.items()
        ):
            raise ValueError("Ungültige Field-Slot-Identität oder Signatur")
        previous = {
            instance_id: signature
            for (stored_map_id, instance_id), signature
            in self._generated_slot_signatures.items()
            if stored_map_id == map_id
        }
        for instance_id, signature in previous.items():
            if expected.get(instance_id) == signature:
                continue
            if (map_id, instance_id) in self._states:
                raise ValueError(
                    f"Field-Slot '{instance_id}' hat gespeicherten Zustand und "
                    "wurde geändert oder entfernt; explizite Migration erforderlich"
                )
        for key in tuple(self._generated_slot_signatures):
            if key[0] == map_id:
                del self._generated_slot_signatures[key]
        self._generated_slot_signatures.update(
            ((map_id, instance_id), signature)
            for instance_id, signature in expected.items()
        )


def create_world_object_state(
    map_id: str,
    instance_id: str,
    damage_config: Mapping[str, Any] | None,
) -> WorldObjectState:
    if damage_config is None:
        return WorldObjectState(map_id, instance_id, None, None, None, None)
    maximum_shield = _nonnegative(damage_config.get("maximum_shield", 0.0), "maximum_shield")
    raw_maximum_hull = damage_config.get("maximum_hull")
    maximum_hull = (
        _nonnegative(raw_maximum_hull, "maximum_hull")
        if raw_maximum_hull is not None else None
    )
    return WorldObjectState(
        map_id,
        instance_id,
        maximum_shield,
        maximum_hull,
        maximum_shield,
        maximum_hull,
    )


def register_object_damage_state(
    damage_system: DamageSystem,
    state: WorldObjectState,
    target_id: str,
) -> None:
    if state.shield is None or state.maximum_shield is None:
        return
    current_hull = state.hull if state.hull is not None else 0.0
    maximum_hull = state.maximum_hull if state.maximum_hull is not None else 0.0
    damage_system.register(
        target_id,
        state.shield,
        current_hull,
        destroyable=maximum_hull > 0.0,
        maximum_shield=state.maximum_shield,
        maximum_hull=maximum_hull,
    )


def apply_world_object_damage(
    state: WorldObjectState,
    damage_system: DamageSystem,
    target_id: str,
    shield_damage: float,
    hull_damage: float,
    now: datetime,
    choose_respawn_delay: Callable[[float, float], float],
    minimum_respawn_seconds: float = 3600.0,
    maximum_respawn_seconds: float = 7200.0,
) -> DamageResult | None:
    """Apply one hit and resolve a single absolute UTC respawn timestamp."""
    if not state.active or state.shield is None:
        return None
    current = damage_system.get(target_id)
    if current is None:
        return None
    instant = _utc_datetime(now)
    minimum = _nonnegative(minimum_respawn_seconds, "minimum_respawn_seconds")
    maximum = _nonnegative(maximum_respawn_seconds, "maximum_respawn_seconds")
    if maximum < minimum:
        raise ValueError("Respawn-Maximum muss mindestens dem Minimum entsprechen")
    previous = (
        current.shield,
        current.hull,
        current.destroyed,
        current.shield_recovery_delay_remaining,
    )
    result = damage_system.apply(target_id, shield_damage, hull_damage)
    if result is None:
        return None
    state.shield = current.shield
    state.hull = current.hull if state.maximum_hull is not None else None
    if result.destroyed and state.respawn_at is None:
        try:
            delay = _nonnegative(choose_respawn_delay(minimum, maximum), "respawn delay")
            if not minimum <= delay <= maximum:
                raise ValueError("Respawn-Delay liegt außerhalb der Assetgrenzen")
            respawn_at = instant + timedelta(seconds=delay)
        except (OverflowError, ValueError):
            (
                current.shield,
                current.hull,
                current.destroyed,
                current.shield_recovery_delay_remaining,
            ) = previous
            state.shield = previous[0]
            state.hull = previous[1] if state.maximum_hull is not None else None
            raise
        state.active = False
        state.destroyed = True
        state.respawn_at = respawn_at
    return result


def process_due_respawn(
    state: WorldObjectState,
    damage_system: DamageSystem,
    target_id: str,
    now: datetime,
) -> bool:
    """Restore one destroyed instance at its due UTC timestamp, at most once."""
    if not state.destroyed or state.active or state.respawn_at is None:
        return False
    if _utc_datetime(now) < state.respawn_at:
        return False
    state.active = True
    state.destroyed = False
    state.respawn_at = None
    if state.maximum_shield is not None:
        state.shield = state.maximum_shield
        state.hull = state.maximum_hull
        damage_system.unregister(target_id)
        register_object_damage_state(damage_system, state, target_id)
    return True


def serialize_world_object_state(state: WorldObjectState) -> dict[str, Any]:
    _validate_state(state)
    return {
        "map_id": state.map_id,
        "instance_id": state.instance_id,
        "maximum_shield": state.maximum_shield,
        "maximum_hull": state.maximum_hull,
        "shield": state.shield,
        "hull": state.hull,
        "active": state.active,
        "destroyed": state.destroyed,
        "respawn_at": state.respawn_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        if state.respawn_at is not None else None,
    }


def deserialize_world_object_state(value: Any) -> WorldObjectState:
    if not isinstance(value, dict) or set(value) != {
        "map_id", "instance_id", "maximum_shield", "maximum_hull",
        "shield", "hull", "active", "destroyed", "respawn_at",
    }:
        raise ValueError("Ungültige Weltobjektzustands-Serialisierung")
    raw_timestamp = value["respawn_at"]
    if raw_timestamp is None:
        respawn_at = None
    elif isinstance(raw_timestamp, str):
        try:
            respawn_at = _utc_datetime(datetime.fromisoformat(raw_timestamp.replace("Z", "+00:00")))
        except ValueError as error:
            raise ValueError("Ungültiger respawn_at-Zeitpunkt") from error
    else:
        raise ValueError("respawn_at muss ein UTC-Zeitstempel oder null sein")
    state = WorldObjectState(
        map_id=value["map_id"],
        instance_id=value["instance_id"],
        maximum_shield=value["maximum_shield"],
        maximum_hull=value["maximum_hull"],
        shield=value["shield"],
        hull=value["hull"],
        active=value["active"],
        destroyed=value["destroyed"],
        respawn_at=respawn_at,
    )
    _validate_state(state)
    return state


def _validate_state(state: WorldObjectState) -> None:
    _validate_identity(state.map_id, state.instance_id)
    if not isinstance(state.active, bool) or not isinstance(state.destroyed, bool):
        raise ValueError("active und destroyed müssen boolesch sein")
    for name in ("maximum_shield", "maximum_hull", "shield", "hull"):
        value = getattr(state, name)
        if value is not None:
            _nonnegative(value, name)
    if (state.maximum_shield is None) != (state.shield is None):
        raise ValueError("Schild-Maximum und aktueller Schildwert müssen gemeinsam gesetzt sein")
    if (state.maximum_hull is None) != (state.hull is None):
        raise ValueError("Hüllen-Maximum und aktueller Hüllenwert müssen gemeinsam gesetzt sein")
    if state.shield is not None and state.shield > state.maximum_shield:
        raise ValueError("Schildwert überschreitet sein Maximum")
    if state.hull is not None and state.hull > state.maximum_hull:
        raise ValueError("Hüllenwert überschreitet sein Maximum")
    if state.destroyed != (not state.active):
        raise ValueError("Nur zerstörte Objekte dürfen inaktiv sein")
    if state.destroyed != (state.respawn_at is not None):
        raise ValueError("Zerstörungsstatus und respawn_at müssen zusammenpassen")
    if state.respawn_at is not None:
        _utc_datetime(state.respawn_at)
        if state.maximum_hull is None or state.maximum_hull <= 0.0:
            raise ValueError("Nur Objekte mit positivem Hüllenmaximum können respawnen")
        if state.hull != 0.0:
            raise ValueError("Zerstörte Objekte müssen null Hülle haben")


def _utc_datetime(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Zeitpunkt muss eine explizite UTC-Zeitzone besitzen")
    return value.astimezone(timezone.utc)


def _validate_identity(map_id: str, instance_id: str) -> None:
    if (
        not isinstance(map_id, str)
        or not _ID_PATTERN.fullmatch(map_id)
        or not isinstance(instance_id, str)
        or not _ID_PATTERN.fullmatch(instance_id)
    ):
        raise ValueError("Weltobjektzustand benötigt gültige map_id und instance_id")


def _nonnegative(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} muss eine nichtnegative endliche Zahl sein")
    try:
        numeric = float(value)
    except (OverflowError, TypeError, ValueError) as error:
        raise ValueError(f"{label} muss eine nichtnegative endliche Zahl sein") from error
    if not math.isfinite(numeric) or numeric < 0.0:
        raise ValueError(f"{label} muss eine nichtnegative endliche Zahl sein")
    return numeric
