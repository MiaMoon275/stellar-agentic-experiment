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
    energy: float | None = None
    maximum_energy: float | None = None
    energy_regeneration_rate: float | None = None
    shield_regeneration_rate: float | None = None
    hull_regeneration_rate: float | None = None
    persistent: bool = False
    shield_recovery_delay_remaining: float = 0.0
    destroyable: bool = True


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

    def register(
        self,
        target_id: str,
        shield: float,
        hull: float,
        maximum_energy_units: float | None = None,
        energy_regeneration_rate: float | None = None,
        shield_regeneration_rate: float | None = None,
        hull_regeneration_rate: float | None = None,
        persistent: bool = False,
        destroyable: bool = True,
        maximum_shield: float | None = None,
        maximum_hull: float | None = None,
    ) -> None:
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
            or hull_value < 0.0
            or (hull_value == 0.0 and destroyable)
        ):
            raise ValueError("Schild muss nichtnegativ und Hülle endlich und passend zur Zerstörbarkeit sein")
        if not isinstance(destroyable, bool):
            raise ValueError("destroyable muss boolesch sein")
        maximum_shield_value = _optional_nonnegative_finite(maximum_shield, "Maximales Schild")
        maximum_hull_value = _optional_nonnegative_finite(maximum_hull, "Maximale Hülle")
        maximum_shield_value = shield_value if maximum_shield_value is None else maximum_shield_value
        maximum_hull_value = hull_value if maximum_hull_value is None else maximum_hull_value
        if maximum_shield_value < shield_value or maximum_hull_value < hull_value:
            raise ValueError("Aktuelle Gesundheit darf ihre Maximalwerte nicht überschreiten")
        energy_capacity = _optional_nonnegative_finite(
            maximum_energy_units, "Maximale Energie"
        )
        energy_rate = _optional_nonnegative_finite(
            energy_regeneration_rate, "Energiewiederherstellung"
        )
        shield_rate = _optional_nonnegative_finite(
            shield_regeneration_rate, "Schildwiederherstellung"
        )
        hull_rate = _optional_nonnegative_finite(
            hull_regeneration_rate, "Hüllenwiederherstellung"
        )
        if not isinstance(persistent, bool):
            raise ValueError("persistent muss boolesch sein")
        self._states[target_id] = DamageableState(
            shield=shield_value,
            hull=hull_value,
            maximum_shield=maximum_shield_value,
            maximum_hull=maximum_hull_value,
            energy=energy_capacity,
            maximum_energy=energy_capacity,
            energy_regeneration_rate=energy_rate,
            shield_regeneration_rate=shield_rate,
            hull_regeneration_rate=hull_rate,
            persistent=persistent,
            destroyable=destroyable,
        )

    def unregister(self, target_id: str) -> None:
        self._states.pop(target_id, None)

    def get(self, target_id: str) -> DamageableState | None:
        return self._states.get(target_id)

    def advance(self, dt: float) -> None:
        """Regenerate living instances by elapsed simulation time."""
        elapsed = _nonnegative_finite(dt, "Zeitintervall")
        for state in self._states.values():
            if state.destroyed:
                continue
            if (
                state.energy is not None
                and state.maximum_energy is not None
                and state.energy_regeneration_rate is not None
            ):
                state.energy = min(
                    state.maximum_energy,
                    state.energy + state.energy_regeneration_rate * elapsed,
                )
            if state.shield_regeneration_rate is not None:
                recovery_elapsed = max(
                    0.0, elapsed - state.shield_recovery_delay_remaining
                )
                state.shield_recovery_delay_remaining = max(
                    0.0, state.shield_recovery_delay_remaining - elapsed
                )
                state.shield = min(
                    state.maximum_shield,
                    state.shield + state.shield_regeneration_rate * recovery_elapsed,
                )
            if state.hull_regeneration_rate is not None:
                state.hull = min(
                    state.maximum_hull,
                    state.hull + state.hull_regeneration_rate * elapsed,
                )

    def consume_energy(self, target_id: str, amount: float) -> bool:
        state = self._states.get(target_id)
        if state is None or state.destroyed:
            return False
        cost = _nonnegative_finite(amount, "Energieverbrauch")
        if cost == 0.0:
            return True
        if state.energy is None or state.energy < cost:
            return False
        state.energy = max(0.0, state.energy - cost)
        return True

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
        state.destroyed = state.destroyable and state.hull <= 0.0 and not state.persistent
        if applied_shield_damage > 0.0 or applied_hull_damage > 0.0:
            state.shield_recovery_delay_remaining = 3.0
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


def _optional_nonnegative_finite(value: float | None, label: str) -> float | None:
    if value is None:
        return None
    return _nonnegative_finite(value, label)


def _nonnegative_finite(value: float, label: str) -> float:
    try:
        numeric_value = float(value)
    except (OverflowError, TypeError, ValueError) as error:
        raise ValueError(f"{label} muss nichtnegativ und endlich sein") from error
    if isinstance(value, bool) or not math.isfinite(numeric_value) or numeric_value < 0.0:
        raise ValueError(f"{label} muss nichtnegativ und endlich sein")
    return numeric_value
