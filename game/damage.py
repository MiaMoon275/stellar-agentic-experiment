"""Damageable test-world status and shield-before-hull hit processing."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class DamageableState:
    shield: float
    hull: float
    maximum_shield: float
    maximum_hull: float
    destroyed: bool = False


@dataclass(frozen=True)
class DamageResult:
    target_id: str
    damage_type: str
    shield_damage: float
    hull_damage: float
    destroyed: bool


class DamageSystem:
    """Own health values and apply each projectile hit no more than once."""

    def __init__(self) -> None:
        self._states: dict[str, DamageableState] = {}

    def register(self, target_id: str, shield: float, hull: float) -> None:
        if target_id in self._states:
            raise ValueError(f"Doppelter Schadensstatus: {target_id}")
        try:
            shield_value = float(shield)
            hull_value = float(hull)
        except (OverflowError, TypeError, ValueError) as error:
            raise ValueError("Schild und Hülle müssen endlich und numerisch sein") from error
        if (
            isinstance(shield, bool)
            or isinstance(hull, bool)
            or not math.isfinite(shield_value)
            or not math.isfinite(hull_value)
            or shield_value < 0.0
            or hull_value <= 0.0
        ):
            raise ValueError("Schild muss nichtnegativ und Hülle positiv und endlich sein")
        self._states[target_id] = DamageableState(
            shield_value, hull_value, shield_value, hull_value
        )

    def unregister(self, target_id: str) -> None:
        self._states.pop(target_id, None)

    def get(self, target_id: str) -> DamageableState | None:
        return self._states.get(target_id)

    def apply(self, target_id: str, amount: float, damage_type: str) -> DamageResult | None:
        state = self._states.get(target_id)
        if state is None or state.destroyed:
            return None
        try:
            damage_amount = float(amount)
        except (OverflowError, TypeError, ValueError) as error:
            raise ValueError("Schaden muss positiv und endlich sein") from error
        if isinstance(amount, bool) or not math.isfinite(damage_amount) or damage_amount <= 0.0:
            raise ValueError("Schaden muss positiv und endlich sein")
        shield_damage = min(state.shield, damage_amount)
        state.shield -= shield_damage
        hull_damage = min(state.hull, damage_amount - shield_damage)
        state.hull -= hull_damage
        state.destroyed = state.hull <= 0.0
        return DamageResult(
            target_id=target_id,
            damage_type=damage_type,
            shield_damage=shield_damage,
            hull_damage=hull_damage,
            destroyed=state.destroyed,
        )
