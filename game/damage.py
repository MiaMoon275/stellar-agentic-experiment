"""Instance-local damage state and hit-start shield component selection."""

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
    component: str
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

    def apply(
        self,
        target_id: str,
        shield_damage: float,
        hull_damage: float,
    ) -> DamageResult | None:
        state = self._states.get(target_id)
        if state is None or state.destroyed:
            return None
        shield_amount = _positive_finite(shield_damage, "Schildschaden")
        hull_amount = _positive_finite(hull_damage, "Hüllenschaden")
        if state.shield > 0.0:
            component = "shield"
            applied_shield_damage = min(state.shield, shield_amount)
            applied_hull_damage = 0.0
            state.shield = max(0.0, state.shield - applied_shield_damage)
        else:
            component = "hull"
            applied_shield_damage = 0.0
            applied_hull_damage = min(state.hull, hull_amount)
            state.hull = max(0.0, state.hull - applied_hull_damage)
        state.destroyed = state.hull <= 0.0
        return DamageResult(
            target_id=target_id,
            component=component,
            shield_damage=applied_shield_damage,
            hull_damage=applied_hull_damage,
            destroyed=state.destroyed,
        )


def _positive_finite(value: float, label: str) -> float:
    try:
        numeric_value = float(value)
    except (OverflowError, TypeError, ValueError) as error:
        raise ValueError(f"{label} muss positiv und endlich sein") from error
    if isinstance(value, bool) or not math.isfinite(numeric_value) or numeric_value <= 0.0:
        raise ValueError(f"{label} muss positiv und endlich sein")
    return numeric_value
