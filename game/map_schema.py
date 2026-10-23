"""Renderer-independent map document types, validation, and JSON conversion."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from decimal import Decimal, ROUND_FLOOR
from typing import Any

from game.highway_geometry import RouteGate, build_route
from game.scales import default_highway_gate_straight_length


MAP_SCHEMA_VERSION = 3
_ID_PATTERN = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*\Z")


class MapSchemaError(ValueError):
    """A map document does not satisfy the authoritative map schema."""


@dataclass(frozen=True)
class MapObject:
    instance_id: str
    asset_id: str
    position: tuple[float, float, float]
    rotation_degrees: tuple[float, float, float] = (0.0, 0.0, 0.0)


MapAsteroid = MapObject


@dataclass(frozen=True)
class MapFieldInstance:
    instance_id: str
    asset_id: str
    position: tuple[float, float, float]
    rotation_degrees: tuple[float, float, float]
    size: tuple[float, float, float]
    seed: int
    object_max_count: int = 500
    object_spacing: float | None = None
    object_area: float = 0.75
    nebula_intensity_area: float = 0.7


@dataclass(frozen=True)
class MapHighwayGate:
    instance_id: str
    position: tuple[float, float, float]
    rotation_degrees: tuple[float, float, float]


@dataclass(frozen=True)
class MapHighway:
    instance_id: str
    gate_asset_id: str
    max_speed: float
    acceleration: float
    gates: tuple[MapHighwayGate, ...]
    gate_straight_length: float
    curve_strength: float
    additional_arcs: int
    field_clearance_margin: float = 0.0


@dataclass(frozen=True)
class MapDocument:
    id: str
    name: str
    faction_id: str | None
    visible_by_default: bool
    galaxy_position: tuple[int, int, int]
    fields: tuple[MapFieldInstance, ...]
    stargates: tuple[str, ...]
    stations: tuple[str, ...]
    asteroids: tuple[MapObject, ...]
    highways: tuple[MapHighway, ...]
    skybox: str | None = None

    @property
    def objects(self) -> tuple[MapObject, ...]:
        return self.asteroids


def parse_map_document(value: Any, expected_id: str | None = None) -> MapDocument:
    """Validate and parse a schema-v3 map without resolving external resources."""
    if not isinstance(value, dict):
        raise MapSchemaError("Map muss ein JSON-Objekt sein")
    required = {
        "id", "name", "asset_type", "schema_version", "faction_id",
        "visible_by_default", "galaxy_position", "fields", "stargates",
        "stations", "objects", "highways",
    }
    allowed = required | {"skybox"}
    if not required <= set(value) or set(value) - allowed:
        raise MapSchemaError("Map enthält unerwartete oder fehlende Felder")
    map_id = value["id"]
    if not _valid_id(map_id) or (expected_id is not None and map_id != expected_id):
        raise MapSchemaError(f"Ungültige oder unerwartete Map-ID: {map_id!r}")
    if value["asset_type"] != "map":
        raise MapSchemaError("asset_type muss 'map' sein")
    if type(value["schema_version"]) is not int or value["schema_version"] != MAP_SCHEMA_VERSION:
        raise MapSchemaError(
            f"Nicht unterstützte schema_version: {value['schema_version']!r}"
        )
    name = value["name"]
    if not isinstance(name, str) or not name.strip():
        raise MapSchemaError("Map-Name darf nicht leer sein")
    faction_id = value["faction_id"]
    if faction_id is not None and not _valid_id(faction_id):
        raise MapSchemaError(f"Ungültige faction_id: {faction_id!r}")
    if not isinstance(value["visible_by_default"], bool):
        raise MapSchemaError("visible_by_default muss ein Boolean sein")

    galaxy_position = value["galaxy_position"]
    if (
        not isinstance(galaxy_position, dict)
        or set(galaxy_position) != {"x", "y", "z"}
        or any(type(galaxy_position[axis]) is not int for axis in ("x", "y", "z"))
    ):
        raise MapSchemaError("galaxy_position benötigt ganzzahlige x-, y- und z-Werte")

    instances: set[str] = set()
    fields = _parse_fields(value["fields"], instances)
    objects = _parse_objects(value["objects"], instances)
    highways = _parse_highways(value["highways"], instances)
    references = {
        field: _parse_id_list(value[field], field)
        for field in ("stargates", "stations")
    }
    skybox = value.get("skybox")
    if skybox is not None and (not isinstance(skybox, str) or not skybox.strip()):
        raise MapSchemaError("skybox muss ein nichtleerer Ressourcenpfad sein")

    return MapDocument(
        id=map_id,
        name=name,
        faction_id=faction_id,
        visible_by_default=value["visible_by_default"],
        galaxy_position=tuple(galaxy_position[axis] for axis in ("x", "y", "z")),
        fields=fields,
        stargates=references["stargates"],
        stations=references["stations"],
        asteroids=objects,
        highways=highways,
        skybox=skybox,
    )


def serialize_map_document(document: MapDocument) -> dict[str, Any]:
    """Convert validated map data into the canonical schema-v3 JSON shape."""
    result: dict[str, Any] = {
        "id": document.id,
        "name": document.name,
        "asset_type": "map",
        "schema_version": MAP_SCHEMA_VERSION,
        "faction_id": document.faction_id,
        "visible_by_default": document.visible_by_default,
        "galaxy_position": dict(zip(("x", "y", "z"), document.galaxy_position)),
        "fields": [
            {
                "instance_id": field.instance_id,
                "asset_id": field.asset_id,
                "position": dict(zip(("x", "y", "z"), field.position)),
                "rotation_degrees": dict(zip(
                    ("heading", "pitch", "roll"), field.rotation_degrees
                )),
                "size": dict(zip(("x", "y", "z"), field.size)),
                "seed": field.seed,
                "object_max_count": field.object_max_count,
                **(
                    {"object_spacing": field.object_spacing}
                    if field.object_spacing is not None else {}
                ),
                "object_area": field.object_area,
                "nebula_intensity_area": field.nebula_intensity_area,
            }
            for field in document.fields
        ],
        "stargates": list(document.stargates),
        "stations": list(document.stations),
        "objects": [
            {
                "instance_id": item.instance_id,
                "asset_id": item.asset_id,
                "position": dict(zip(("x", "y", "z"), item.position)),
                "rotation_degrees": dict(zip(
                    ("heading", "pitch", "roll"), item.rotation_degrees
                )),
            }
            for item in document.objects
        ],
        "highways": [
            {
                "instance_id": highway.instance_id,
                "gate_asset_id": highway.gate_asset_id,
                "max_speed": highway.max_speed,
                "acceleration": highway.acceleration,
                "gate_straight_length": highway.gate_straight_length,
                "curve_strength": highway.curve_strength,
                "additional_arcs": highway.additional_arcs,
                **(
                    {"field_clearance_margin": highway.field_clearance_margin}
                    if highway.field_clearance_margin != 0.0 else {}
                ),
                "gates": [
                    {
                        "instance_id": gate.instance_id,
                        "position": dict(zip(("x", "y", "z"), gate.position)),
                        "rotation_degrees": dict(zip(
                            ("heading", "pitch", "roll"), gate.rotation_degrees
                        )),
                    }
                    for gate in highway.gates
                ],
            }
            for highway in document.highways
        ],
    }
    if document.skybox is not None:
        result["skybox"] = document.skybox
    return result


def _parse_objects(values: Any, instance_ids: set[str]) -> tuple[MapObject, ...]:
    if not isinstance(values, list):
        raise MapSchemaError("objects muss eine Liste sein")
    objects = []
    for index, value in enumerate(values):
        context = f"objects[{index}]"
        if not isinstance(value, dict) or set(value) != {
            "instance_id", "asset_id", "position", "rotation_degrees"
        }:
            raise MapSchemaError(f"Ungültige Objekt-Instanz in {context}")
        instance_id = _claim_instance_id(value["instance_id"], instance_ids, context)
        asset_id = _require_id(value["asset_id"], f"{context}.asset_id")
        position = _parse_vector(value["position"], ("x", "y", "z"), f"{context}.position")
        rotation = _parse_vector(
            value["rotation_degrees"], ("heading", "pitch", "roll"),
            f"{context}.rotation_degrees",
        )
        objects.append(MapObject(instance_id, asset_id, position, rotation))
    return tuple(objects)


def _parse_fields(
    values: Any, instance_ids: set[str]
) -> tuple[MapFieldInstance, ...]:
    if not isinstance(values, list):
        raise MapSchemaError("fields muss eine Liste von Field-Instanzen sein")
    fields = []
    for index, value in enumerate(values):
        context = f"fields[{index}]"
        required = {
            "instance_id", "asset_id", "position", "rotation_degrees", "size", "seed",
        }
        optional = {
            "object_max_count", "object_spacing", "object_area",
            "nebula_intensity_area",
        }
        if (
            not isinstance(value, dict)
            or not required <= set(value)
            or set(value) - required - optional
        ):
            raise MapSchemaError(f"Ungültige Field-Instanz in {context}")
        instance_id = _claim_instance_id(value["instance_id"], instance_ids, context)
        asset_id = _require_id(value["asset_id"], f"{context}.asset_id")
        position = _parse_vector(value["position"], ("x", "y", "z"), f"{context}.position")
        rotation = _parse_vector(
            value["rotation_degrees"], ("heading", "pitch", "roll"),
            f"{context}.rotation_degrees",
        )
        size = _parse_vector(value["size"], ("x", "y", "z"), f"{context}.size")
        if any(axis <= 0.0 for axis in size):
            raise MapSchemaError(f"{context}.size muss positive Halbachsen enthalten")
        seed = value["seed"]
        if type(seed) is not int or not 0 <= seed <= 0xFFFFFFFFFFFFFFFF:
            raise MapSchemaError(f"{context}.seed muss eine unsigned 64-bit Ganzzahl sein")
        object_max_count = value.get("object_max_count", 500)
        if type(object_max_count) is not int or not 1 <= object_max_count <= 100_000:
            raise MapSchemaError(
                f"{context}.object_max_count muss eine Ganzzahl zwischen 1 und 100000 sein"
            )
        object_spacing = (
            _nonnegative_number(
                value["object_spacing"], f"{context}.object_spacing"
            )
            if "object_spacing" in value else None
        )
        object_area = _normalized_fraction(
            value.get("object_area", 0.75), f"{context}.object_area",
            allow_zero=False, minimum=0.1, allow_one=True,
        )
        nebula_intensity_area = _normalized_fraction(
            value.get("nebula_intensity_area", 0.7),
            f"{context}.nebula_intensity_area",
            allow_zero=True,
        )
        fields.append(MapFieldInstance(
            instance_id, asset_id, position, rotation, size, seed,
            object_max_count, object_spacing, object_area,
            nebula_intensity_area,
        ))
    return tuple(fields)


def _parse_highways(values: Any, instance_ids: set[str]) -> tuple[MapHighway, ...]:
    if not isinstance(values, list):
        raise MapSchemaError("highways muss eine Liste sein")
    highways = []
    for index, value in enumerate(values):
        context = f"highways[{index}]"
        required = {"instance_id", "gate_asset_id", "max_speed", "acceleration", "gates"}
        optional = {
            "gate_straight_length", "curve_strength", "additional_arcs",
            "field_clearance_margin",
        }
        if not isinstance(value, dict) or not required <= set(value) or set(value) - required - optional:
            raise MapSchemaError(f"Ungültige Highway-Instanz in {context}")
        highway_id = _claim_instance_id(value["instance_id"], instance_ids, context)
        gate_asset_id = _require_id(value["gate_asset_id"], f"{context}.gate_asset_id")
        max_speed = _positive_number(value["max_speed"], f"{context}.max_speed")
        acceleration = _positive_number(value["acceleration"], f"{context}.acceleration")
        straight_length = value.get("gate_straight_length", default_highway_gate_straight_length())
        straight_length = _positive_number(straight_length, f"{context}.gate_straight_length")
        curve_strength = _positive_number(value.get("curve_strength", 1.0), f"{context}.curve_strength")
        additional_arcs = value.get("additional_arcs", 0)
        if type(additional_arcs) is not int or additional_arcs < 0:
            raise MapSchemaError(f"{context}.additional_arcs muss eine nichtnegative Ganzzahl sein")
        field_clearance_margin = value.get("field_clearance_margin", 0.0)
        if not _is_finite_number(field_clearance_margin) or field_clearance_margin < 0.0:
            raise MapSchemaError(
                f"{context}.field_clearance_margin muss endlich und nichtnegativ sein"
            )
        raw_gates = value["gates"]
        if not isinstance(raw_gates, list) or len(raw_gates) < 2:
            raise MapSchemaError(f"Highway benötigt mindestens zwei Gates in {context}")
        gates = []
        for gate_index, raw_gate in enumerate(raw_gates):
            gate_context = f"{context}.gates[{gate_index}]"
            if not isinstance(raw_gate, dict) or set(raw_gate) != {
                "instance_id", "position", "rotation_degrees"
            }:
                raise MapSchemaError(f"Ungültige Gate-Instanz in {gate_context}")
            gate_id = _claim_instance_id(raw_gate["instance_id"], instance_ids, gate_context)
            position = _parse_vector(raw_gate["position"], ("x", "y", "z"), f"{gate_context}.position")
            rotation = _parse_vector(
                raw_gate["rotation_degrees"], ("heading", "pitch", "roll"),
                f"{gate_context}.rotation_degrees",
            )
            gates.append(MapHighwayGate(gate_id, position, rotation))
        try:
            build_route(
                tuple(RouteGate(gate.position, gate.rotation_degrees) for gate in gates),
                gate_straight_length=straight_length,
                curve_strength=curve_strength,
                additional_arcs=additional_arcs,
            )
        except ValueError as error:
            raise MapSchemaError(f"Ungültige Highway-Geometrie in {context}: {error}") from error
        highways.append(MapHighway(
            highway_id, gate_asset_id, max_speed, acceleration, tuple(gates),
            straight_length, curve_strength, additional_arcs, field_clearance_margin,
        ))
    return tuple(highways)


def _parse_id_list(values: Any, field: str) -> tuple[str, ...]:
    if not isinstance(values, list):
        raise MapSchemaError(f"{field} muss eine Liste von Asset-IDs sein")
    result = tuple(_require_id(value, field) for value in values)
    if len(result) != len(set(result)):
        raise MapSchemaError(f"{field} enthält doppelte IDs")
    return result


def _parse_vector(values: Any, fields: tuple[str, str, str], context: str) -> tuple[float, float, float]:
    if not isinstance(values, dict) or set(values) != set(fields):
        raise MapSchemaError(f"{context} benötigt genau {', '.join(fields)}")
    result = tuple(values[field] for field in fields)
    if any(not _is_finite_number(value) for value in result):
        raise MapSchemaError(f"{context} benötigt endliche Zahlen")
    return result


def _claim_instance_id(value: Any, instance_ids: set[str], context: str) -> str:
    instance_id = _require_id(value, f"{context}.instance_id")
    if instance_id in instance_ids:
        raise MapSchemaError(f"Doppelte map-lokale Instanz-ID '{instance_id}' in {context}")
    instance_ids.add(instance_id)
    return instance_id


def _require_id(value: Any, context: str) -> str:
    if not _valid_id(value):
        raise MapSchemaError(f"Ungültige ID in {context}: {value!r}")
    return value


def _valid_id(value: Any) -> bool:
    return isinstance(value, str) and _ID_PATTERN.fullmatch(value) is not None


def _positive_number(value: Any, context: str) -> float:
    if not _is_finite_number(value) or value <= 0.0:
        raise MapSchemaError(f"{context} muss eine positive endliche Zahl sein")
    return value


def _nonnegative_number(value: Any, context: str) -> float:
    if not _is_finite_number(value) or value < 0.0:
        raise MapSchemaError(f"{context} muss eine nichtnegative endliche Zahl sein")
    return value


def _normalized_fraction(
    value: Any,
    context: str,
    allow_zero: bool,
    minimum: float = 0.0,
    allow_one: bool = False,
) -> float:
    if not _is_finite_number(value):
        raise MapSchemaError(f"{context} muss eine endliche Zahl sein")
    upper_bound_valid = value <= 1.0 if allow_one else value < 1.0
    if value < minimum or (not allow_zero and value == 0.0) or not upper_bound_valid:
        upper_bound = "1" if allow_one else "kleiner 1"
        raise MapSchemaError(
            f"{context} muss im Bereich {minimum} bis {upper_bound} liegen"
        )
    fixed = int(
        (Decimal(str(value)) * 1_000_000).to_integral_value(
            rounding=ROUND_FLOOR
        )
    )
    if (
        fixed > 1_000_000
        or (fixed == 1_000_000 and not allow_one)
        or (not allow_zero and fixed <= 0)
        or fixed / 1_000_000 < minimum
    ):
        raise MapSchemaError(f"{context} liegt außerhalb der unterstützten Genauigkeit")
    return fixed / 1_000_000


def _is_finite_number(value: Any) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False
