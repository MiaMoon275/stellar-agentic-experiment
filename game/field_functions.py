"""Registry for the field-generation functions supported by the project."""

from __future__ import annotations

import re
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any


class FieldFunctionError(ValueError):
    """A field function payload does not match its registered contract."""


_ID_PATTERN = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*\Z")


@dataclass(frozen=True)
class FieldFunctionType:
    identifier: str
    label: str
    tooltip: str
    schema: dict[str, Any]
    editor_controls: tuple[dict[str, Any], ...]
    validate: Callable[[Any], dict[str, Any]]

    def serialize(self, value: Any) -> dict[str, Any]:
        return deepcopy(self.validate(value))


def _number(value: Any, label: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise FieldFunctionError(f"{label} muss eine endliche Zahl sein")
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise FieldFunctionError(f"{label} muss eine endliche Zahl sein") from error
    if not parsed.is_finite():
        raise FieldFunctionError(f"{label} muss eine endliche Zahl sein")
    return parsed


def _validate_objects(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {"assets"}:
        raise FieldFunctionError("functions.objects benötigt assets")
    assets = value["assets"]
    if not isinstance(assets, list) or not assets:
        raise FieldFunctionError("functions.objects.assets muss eine nichtleere Liste sein")
    normalized = []
    for index, choice in enumerate(assets):
        context = f"objects.assets[{index}]"
        if not isinstance(choice, dict) or set(choice) != {
            "asset_id", "weight", "minimum_scale", "maximum_scale",
        }:
            raise FieldFunctionError(f"Ungültige {context}")
        if not isinstance(choice["asset_id"], str) or not _ID_PATTERN.fullmatch(choice["asset_id"]):
            raise FieldFunctionError(f"Ungültige asset_id in {context}")
        weight = choice["weight"]
        if type(weight) is not int or not 1 <= weight <= 1_000_000:
            raise FieldFunctionError(f"Ungültiges weight in {context}")
        minimum = _number(choice["minimum_scale"], f"{context}.minimum_scale")
        maximum = _number(choice["maximum_scale"], f"{context}.maximum_scale")
        if minimum <= 0 or maximum < minimum:
            raise FieldFunctionError(f"Ungültiger Scale-Bereich in {context}")
        normalized.append({
            "asset_id": choice["asset_id"],
            "weight": weight,
            "minimum_scale": choice["minimum_scale"],
            "maximum_scale": choice["maximum_scale"],
        })
    return {"assets": normalized}


def _validate_nebula(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {"density", "color"}:
        raise FieldFunctionError("functions.nebula benötigt density und color")
    density = _number(value["density"], "nebula.density")
    color = value["color"]
    if not isinstance(color, dict) or set(color) != {"r", "g", "b"}:
        raise FieldFunctionError("nebula.color benötigt r, g und b")
    channels = {channel: _number(color[channel], f"nebula.color.{channel}") for channel in ("r", "g", "b")}
    if not Decimal(0) <= density <= Decimal(1):
        raise FieldFunctionError("nebula.density muss zwischen 0 und 1 liegen")
    if any(not Decimal(0) <= component <= Decimal(1) for component in channels.values()):
        raise FieldFunctionError("Nebula-Farbkanäle müssen zwischen 0 und 1 liegen")
    return {"density": value["density"], "color": dict(color)}


FIELD_FUNCTION_TYPES: dict[str, FieldFunctionType] = {
    "objects": FieldFunctionType(
        "objects",
        "Objects",
        "Generates weighted, scaled object assets inside the field.",
        {
            "type": "object",
            "required": ["assets"],
            "properties": {
                "assets": {
                    "type": "array",
                    "minItems": 1,
                    "items": {
                        "type": "object",
                        "required": [
                            "asset_id", "weight", "minimum_scale", "maximum_scale",
                        ],
                        "properties": {
                            "asset_id": {"type": "string", "pattern": _ID_PATTERN.pattern},
                            "weight": {"type": "integer", "minimum": 1, "maximum": 1_000_000},
                            "minimum_scale": {"type": "number", "exclusiveMinimum": 0},
                            "maximum_scale": {"type": "number", "exclusiveMinimum": 0},
                        },
                    },
                },
            },
        },
        ({"kind": "weighted_object_choices", "key": "assets"},),
        _validate_objects,
    ),
    "nebula": FieldFunctionType(
        "nebula",
        "Nebula",
        "Presents a colored nebula volume inside the field.",
        {
            "type": "object",
            "required": ["density", "color"],
            "properties": {
                "density": {"type": "number", "minimum": 0, "maximum": 1},
                "color": {
                    "type": "object",
                    "required": ["r", "g", "b"],
                    "properties": {
                        channel: {"type": "number", "minimum": 0, "maximum": 1}
                        for channel in ("r", "g", "b")
                    },
                },
            },
        },
        (
            {"kind": "number", "key": "density", "minimum": 0, "maximum": 1, "default": 0.5},
            {"kind": "color", "key": "color", "channels": ("r", "g", "b")},
        ),
        _validate_nebula,
    ),
}


def register_field_function(function_type: FieldFunctionType) -> None:
    if not _ID_PATTERN.fullmatch(function_type.identifier):
        raise ValueError(f"Ungültiger Field-Function-Identifier: {function_type.identifier!r}")
    if function_type.identifier in FIELD_FUNCTION_TYPES:
        raise ValueError(f"Field-Function ist bereits registriert: {function_type.identifier}")
    FIELD_FUNCTION_TYPES[function_type.identifier] = function_type


def validate_field_functions(value: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(value, dict) or not value:
        raise FieldFunctionError("functions muss mindestens eine Funktion enthalten")
    unknown = set(value) - FIELD_FUNCTION_TYPES.keys()
    if unknown:
        raise FieldFunctionError(
            "Nicht registrierte Field-Funktionen: " + ", ".join(sorted(unknown))
        )
    return {
        identifier: FIELD_FUNCTION_TYPES[identifier].validate(payload)
        for identifier, payload in value.items()
    }


def serialize_field_functions(value: Any) -> dict[str, dict[str, Any]]:
    validated = validate_field_functions(value)
    return {
        identifier: FIELD_FUNCTION_TYPES[identifier].serialize(payload)
        for identifier, payload in validated.items()
    }
