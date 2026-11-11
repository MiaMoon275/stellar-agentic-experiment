"""Pure effective-value calculation for authored combat attributes."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True)
class AttributeModifier:
    modifier_id: str
    source: str
    attribute: str
    additive_delta: float


def calculate_effective_attributes(
    base_values: Mapping[str, float],
    modifiers: Iterable[AttributeModifier] = (),
) -> Mapping[str, float]:
    """Return base values plus each unique matching additive modifier exactly once."""
    normalized_bases: dict[str, float] = {}
    for attribute, value in base_values.items():
        if not isinstance(attribute, str) or not attribute.strip():
            raise ValueError("Attribute-Namen müssen nichtleerer Text sein")
        normalized_bases[attribute] = _finite_number(value, f"Basiswert für {attribute}")
        if normalized_bases[attribute] < 0.0:
            raise ValueError(f"Basiswert für {attribute} darf nicht negativ sein")

    seen_ids: set[str] = set()
    deltas: dict[str, list[float]] = {attribute: [] for attribute in normalized_bases}
    for modifier in modifiers:
        if not isinstance(modifier, AttributeModifier):
            raise TypeError("Modifier müssen AttributeModifier sein")
        for value, label in (
            (modifier.modifier_id, "modifier_id"),
            (modifier.source, "source"),
            (modifier.attribute, "attribute"),
        ):
            if not isinstance(value, str):
                raise TypeError(f"Modifier-{label} muss Text sein")
            if not value.strip():
                raise ValueError(f"Modifier-{label} muss nichtleerer Text sein")
        if modifier.modifier_id in seen_ids:
            raise ValueError(f"Doppelte Modifier-ID: {modifier.modifier_id}")
        seen_ids.add(modifier.modifier_id)
        delta = _finite_number(modifier.additive_delta, f"Modifier {modifier.modifier_id}")
        if modifier.attribute not in normalized_bases:
            raise ValueError(f"Unbekanntes Modifier-Attribut: {modifier.attribute}")
        deltas[modifier.attribute].append(delta)

    effective: dict[str, float] = {}
    for attribute, base_value in normalized_bases.items():
        value = math.fsum((base_value, *sorted(deltas[attribute])))
        if not math.isfinite(value) or value < 0.0:
            raise ValueError(f"Effektiver Wert für {attribute} muss endlich und nichtnegativ sein")
        effective[attribute] = value
    return MappingProxyType(effective)


def _finite_number(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} muss endlich und numerisch sein")
    return float(value)
