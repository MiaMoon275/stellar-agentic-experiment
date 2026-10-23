"""Validated field definitions and deterministic, renderer-independent object generation."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_EVEN, localcontext
import hashlib
import json
import re
from typing import Any, Mapping

from game.map_schema import MapFieldInstance

FIELD_GENERATOR_VERSION = 4
_COORDINATE_UNITS_PER_METER = 1000
_RANDOM_SCALE = 1_000_000
_HIGHWAY_INDEX_CELL_MM = 100_000
_ID_PATTERN = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*\Z")


class FieldDefinitionError(ValueError):
    """A field asset or generated field result is invalid."""


@dataclass(frozen=True)
class FieldObjectChoice:
    asset_id: str
    weight: int
    minimum_scale: Decimal
    maximum_scale: Decimal


@dataclass(frozen=True)
class FieldNebula:
    density: Decimal
    color: tuple[Decimal, Decimal, Decimal]


@dataclass(frozen=True)
class FieldAsset:
    id: str
    name: str
    object_choices: tuple[FieldObjectChoice, ...]
    nebula: FieldNebula | None


@dataclass(frozen=True)
class FieldDefinition:
    id: str
    asset_id: str
    name: str
    position_mm: tuple[int, int, int]
    rotation_millidegrees: tuple[int, int, int]
    size_mm: tuple[int, int, int]
    seed: int
    object_max_count: int
    object_area: Decimal
    nebula_intensity_area: Decimal
    object_spacing_mm: int | None
    object_choices: tuple[FieldObjectChoice, ...]
    nebula: FieldNebula | None

    @property
    def position(self) -> tuple[float, float, float]:
        return tuple(value / _COORDINATE_UNITS_PER_METER for value in self.position_mm)

    @property
    def rotation_degrees(self) -> tuple[float, float, float]:
        return tuple(value / 1000.0 for value in self.rotation_millidegrees)

    @property
    def size(self) -> tuple[float, float, float]:
        return tuple(value / _COORDINATE_UNITS_PER_METER for value in self.size_mm)


@dataclass(frozen=True)
class GeneratedFieldObject:
    instance_id: str
    field_id: str
    asset_id: str
    position: tuple[float, float, float]
    rotation_degrees: tuple[float, float, float]
    scale_multiplier: float
    generation_signature: str


def parse_field_asset(value: Any, expected_id: str) -> FieldAsset:
    if not isinstance(value, dict) or set(value) != {
        "id", "name", "asset_type", "schema_version", "functions",
    }:
        raise FieldDefinitionError("Field enthält unerwartete oder fehlende Felder")
    if (
        not _valid_id(expected_id)
        or value["id"] != expected_id
        or value["asset_type"] != "field"
        or type(value["schema_version"]) is not int
        or value["schema_version"] != 2
    ):
        raise FieldDefinitionError("Field-ID, asset_type oder schema_version ist ungültig")
    if not isinstance(value["name"], str) or not value["name"].strip():
        raise FieldDefinitionError("Field-Name darf nicht leer sein")
    functions = value["functions"]
    if not isinstance(functions, dict) or set(functions) - {"objects", "nebula"}:
        raise FieldDefinitionError("functions darf nur objects und nebula enthalten")
    choices: tuple[FieldObjectChoice, ...] = ()
    if "objects" in functions:
        objects = functions["objects"]
        if not isinstance(objects, dict) or set(objects) != {"assets"}:
            raise FieldDefinitionError("functions.objects benötigt assets")
        assets = objects["assets"]
        if not isinstance(assets, list) or not assets:
            raise FieldDefinitionError("functions.objects.assets muss eine nichtleere Liste sein")
        parsed_choices = []
        for index, choice in enumerate(assets):
            if not isinstance(choice, dict) or set(choice) != {
                "asset_id", "weight", "minimum_scale", "maximum_scale",
            }:
                raise FieldDefinitionError(f"Ungültige objects.assets[{index}]")
            if not _valid_id(choice["asset_id"]):
                raise FieldDefinitionError(f"Ungültige asset_id in objects.assets[{index}]")
            weight = choice["weight"]
            if type(weight) is not int or not 1 <= weight <= 1_000_000:
                raise FieldDefinitionError(f"Ungültiges weight in objects.assets[{index}]")
            minimum = _decimal_number(choice["minimum_scale"], "minimum_scale")
            maximum_scale = _decimal_number(choice["maximum_scale"], "maximum_scale")
            minimum_fixed = int(minimum * _RANDOM_SCALE)
            maximum_fixed = int(maximum_scale * _RANDOM_SCALE)
            if minimum_fixed <= 0 or maximum_fixed < minimum_fixed:
                raise FieldDefinitionError(f"Ungültiger Scale-Bereich in objects.assets[{index}]")
            parsed_choices.append(FieldObjectChoice(
                choice["asset_id"], weight, minimum, maximum_scale
            ))
        choices = tuple(parsed_choices)

    nebula = None
    if "nebula" in functions:
        config = functions["nebula"]
        if not isinstance(config, dict) or set(config) != {"density", "color"}:
            raise FieldDefinitionError("functions.nebula benötigt density und color")
        density = _decimal_number(config["density"], "nebula.density")
        if not 0 <= density <= 1:
            raise FieldDefinitionError("nebula.density muss zwischen 0 und 1 liegen")
        color = config["color"]
        if not isinstance(color, dict) or set(color) != {"r", "g", "b"}:
            raise FieldDefinitionError("nebula.color benötigt r, g und b")
        channels = tuple(_decimal_number(color[channel], f"nebula.color.{channel}") for channel in ("r", "g", "b"))
        if any(channel < 0 or channel > 1 for channel in channels):
            raise FieldDefinitionError("Nebula-Farbkanäle müssen zwischen 0 und 1 liegen")
        nebula = FieldNebula(density, channels)
    if not functions:
        raise FieldDefinitionError("functions muss mindestens eine Funktion enthalten")
    return FieldAsset(expected_id, value["name"], choices, nebula)


def instantiate_field(asset: FieldAsset, instance: MapFieldInstance) -> FieldDefinition:
    if asset.id != instance.asset_id:
        raise FieldDefinitionError(
            f"Map-Field '{instance.instance_id}' referenziert Asset '{instance.asset_id}', "
            f"nicht '{asset.id}'"
        )
    if type(instance.seed) is not int or not 0 <= instance.seed <= 0xFFFFFFFFFFFFFFFF:
        raise FieldDefinitionError("seed muss eine unsigned 64-bit Ganzzahl sein")
    position = _parse_fixed_vector(
        dict(zip(("x", "y", "z"), instance.position)),
        ("x", "y", "z"), "position", False, 1000,
    )
    rotation = _parse_fixed_vector(
        dict(zip(("heading", "pitch", "roll"), instance.rotation_degrees)),
        ("heading", "pitch", "roll"), "rotation_degrees", False, 1000,
    )
    size = _parse_fixed_vector(
        dict(zip(("x", "y", "z"), instance.size)),
        ("x", "y", "z"), "size", True, 1000,
    )
    if (
        type(instance.object_max_count) is not int
        or not 1 <= instance.object_max_count <= 100_000
    ):
        raise FieldDefinitionError(
            "object_max_count muss eine Ganzzahl zwischen 1 und 100000 sein"
        )
    object_spacing_mm = None
    if instance.object_spacing is not None:
        spacing_value = _decimal_number(instance.object_spacing, "object_spacing")
        if spacing_value < 0:
            raise FieldDefinitionError("object_spacing muss nichtnegativ sein")
        object_spacing_mm = _meter_to_mm_ceil(spacing_value)
    if asset.object_choices and object_spacing_mm is None:
        raise FieldDefinitionError(
            "object_spacing muss in der Map-Field-Instanz angegeben sein"
        )
    object_area = _decimal_number(instance.object_area, "object_area")
    if not 0 < object_area < 1:
        raise FieldDefinitionError("object_area muss größer als 0 und kleiner als 1 sein")
    object_area_fixed = int(
        (object_area * _RANDOM_SCALE).to_integral_value(rounding=ROUND_FLOOR)
    )
    if not 0 < object_area_fixed < _RANDOM_SCALE:
        raise FieldDefinitionError("object_area liegt außerhalb der unterstützten Genauigkeit")
    nebula_intensity_area = _decimal_number(
        instance.nebula_intensity_area, "nebula_intensity_area"
    )
    if not 0 <= nebula_intensity_area < 1:
        raise FieldDefinitionError(
            "nebula_intensity_area muss zwischen 0 (inklusive) und 1 liegen"
        )
    nebula_area_fixed = int(
        (nebula_intensity_area * _RANDOM_SCALE).to_integral_value(
            rounding=ROUND_FLOOR
        )
    )
    if not 0 <= nebula_area_fixed < _RANDOM_SCALE:
        raise FieldDefinitionError(
            "nebula_intensity_area liegt außerhalb der unterstützten Genauigkeit"
        )
    return FieldDefinition(
        instance.instance_id, asset.id, asset.name, position, rotation, size,
        instance.seed, instance.object_max_count,
        Decimal(object_area_fixed) / _RANDOM_SCALE,
        Decimal(nebula_area_fixed) / _RANDOM_SCALE, object_spacing_mm,
        asset.object_choices, asset.nebula,
    )


def estimate_field_object_count(
    field: FieldDefinition, maximum_object_radius_mm: int = 0
) -> int:
    if field.object_spacing_mm is None or not field.object_choices:
        return 0
    object_center_spacing_mm = (
        field.object_spacing_mm + 2 * maximum_object_radius_mm
    )
    if object_center_spacing_mm <= 0:
        raise FieldDefinitionError(
            "object_spacing und Kollisionsradius ergeben keinen positiven Mindestabstand"
        )
    a, b, c = field.size_mm
    denominator = 1_000_000 * object_center_spacing_mm ** 3
    area_fixed = int(field.object_area * _RANDOM_SCALE)
    numerator = 712_094 * a * b * c * area_fixed ** 3
    denominator *= _RANDOM_SCALE ** 3
    lower, remainder = divmod(numerator, denominator)
    rng = _stream(field.seed, field.id, "count")
    return min(
        field.object_max_count,
        lower + (rng.below(denominator) < remainder),
    )


def generate_field_objects(
    field: FieldDefinition,
    object_definitions: Mapping[str, Any],
    highways: tuple[tuple[tuple[tuple[int, int, int], ...], int], ...] = (),
) -> tuple[GeneratedFieldObject, ...]:
    """Create stable field-owned objects, excluding highway passage corridors."""
    for choice in field.object_choices:
        if choice.asset_id not in object_definitions:
            raise FieldDefinitionError(
                f"Field '{field.id}' verweist auf nicht geladenes Objekt-Asset "
                f"'{choice.asset_id}'"
            )
    maximum_object_radius_mm = max(
        (
            _meter_to_mm_ceil(
                Decimal(str(object_definitions[choice.asset_id].configs["collision_radius"]))
                * Decimal(str(object_definitions[choice.asset_id].configs["scale"]))
                * choice.maximum_scale
            )
            for choice in field.object_choices
        ),
        default=0,
    )
    count = estimate_field_object_count(field, maximum_object_radius_mm)
    if not count:
        return ()
    highway_index = _build_highway_segment_index(
        highways, maximum_object_radius_mm
    )
    generated = []
    object_spacing_mm = field.object_spacing_mm or 0
    minimum_distance_mm = object_spacing_mm + 2 * maximum_object_radius_mm
    cell_size_mm = max(1, minimum_distance_mm)
    placement_cells: dict[tuple[int, int, int], list[int]] = {}
    accepted_positions: list[tuple[tuple[int, int, int], int]] = []
    for slot in range(count):
        accepted = None
        for attempt in range(64):
            stream_label = f"slot:{slot}:attempt:{attempt}"
            choice_rng = _stream(field.seed, field.id, f"{stream_label}:asset")
            choice = _weighted_choice(choice_rng, field.object_choices)
            definition = object_definitions.get(choice.asset_id)
            scale_rng = _stream(field.seed, field.id, f"{stream_label}:scale")
            scale_low = int(choice.minimum_scale * _RANDOM_SCALE)
            scale_high = int(choice.maximum_scale * _RANDOM_SCALE)
            scale_multiplier = scale_low + scale_rng.below(scale_high - scale_low + 1)
            radius = Decimal(str(definition.configs["collision_radius"]))
            radius *= Decimal(str(definition.configs["scale"]))
            radius *= Decimal(scale_multiplier) / Decimal(_RANDOM_SCALE)
            collision_radius = _meter_to_mm(radius)
            placement_radius_mm = _meter_to_mm_ceil(radius)
            minimum_axis_mm = min(field.size_mm)
            containment_radius_mm = placement_radius_mm + 2
            radius_area_fixed = (
                containment_radius_mm * _RANDOM_SCALE + minimum_axis_mm - 1
            ) // minimum_axis_mm
            center_area_fixed = int(field.object_area * _RANDOM_SCALE) - radius_area_fixed
            if center_area_fixed <= 0:
                continue
            placement_rng = _stream(
                field.seed, field.id, f"{stream_label}:position"
            )
            center_axes = tuple(
                axis * center_area_fixed // _RANDOM_SCALE for axis in field.size_mm
            )
            local = _sample_ellipsoid(placement_rng, center_axes)
            rotated = _rotate_fixed(local, field.rotation_millidegrees)
            position = tuple(
                field.position_mm[axis] + rotated[axis] for axis in range(3)
            )
            if _inside_highway_corridor(
                position, placement_radius_mm, highways, highway_index
            ):
                continue
            cell = tuple(coordinate // cell_size_mm for coordinate in position)
            intersects = False
            for offset_x in (-1, 0, 1):
                for offset_y in (-1, 0, 1):
                    for offset_z in (-1, 0, 1):
                        neighbor_cell = (
                            cell[0] + offset_x,
                            cell[1] + offset_y,
                            cell[2] + offset_z,
                        )
                        for neighbor_index in placement_cells.get(neighbor_cell, ()):
                            neighbor_position, neighbor_radius = accepted_positions[
                                neighbor_index
                            ]
                            minimum_distance = (
                                placement_radius_mm + neighbor_radius + object_spacing_mm
                            )
                            if sum(
                                (position[axis] - neighbor_position[axis]) ** 2
                                for axis in range(3)
                            ) < minimum_distance ** 2:
                                intersects = True
                                break
                        if intersects:
                            break
                    if intersects:
                        break
                if intersects:
                    break
            if intersects:
                continue
            accepted = (
                choice, scale_multiplier, definition, collision_radius,
                placement_radius_mm, position, cell,
            )
            break
        if accepted is None:
            break
        (
            choice, scale_multiplier, definition, collision_radius,
            placement_radius_mm, position, cell,
        ) = accepted
        placement_cells.setdefault(cell, []).append(len(accepted_positions))
        accepted_positions.append((position, placement_radius_mm))
        rotation_rng = _stream(field.seed, field.id, f"slot:{slot}:rotation")
        heading_offset = rotation_rng.below(360_000) - 180_000
        rotation = (
            (field.rotation_millidegrees[0] + heading_offset) / 1000.0,
            field.rotation_millidegrees[1] / 1000.0,
            field.rotation_millidegrees[2] / 1000.0,
        )
        instance_id = f"field_{field.id}_slot_{slot:04d}"
        signature_payload = (
            f"{field.id}|{field.asset_id}|{slot}|{choice.asset_id}|"
            f"{position[0]}|{position[1]}|"
            f"{position[2]}|{rotation[0]:.3f}|{rotation[1]:.3f}|{rotation[2]:.3f}|"
            f"{scale_multiplier}|{FIELD_GENERATOR_VERSION}"
        )
        signature = hashlib.sha256(signature_payload.encode("ascii")).hexdigest()
        generated.append(GeneratedFieldObject(
            instance_id, field.id, choice.asset_id,
            tuple(value / _COORDINATE_UNITS_PER_METER for value in position),
            rotation, scale_multiplier / _RANDOM_SCALE, signature,
        ))
    return tuple(generated)


def field_fingerprint(field: FieldDefinition) -> str:
    payload = {
        "id": field.id,
        "asset_id": field.asset_id,
        "position_mm": field.position_mm,
        "rotation_millidegrees": field.rotation_millidegrees,
        "size_mm": field.size_mm,
        "seed": field.seed,
        "object_max_count": field.object_max_count,
        "object_area": str(field.object_area),
        "object_spacing_mm": field.object_spacing_mm,
        "choices": [
            (
                item.asset_id, item.weight,
                str(item.minimum_scale), str(item.maximum_scale),
            )
            for item in field.object_choices
        ],
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("ascii")
    ).hexdigest()


class _SplitMix64:
    def __init__(self, seed: int) -> None:
        self.state = seed & 0xFFFFFFFFFFFFFFFF

    def next(self) -> int:
        self.state = (self.state + 0x9E3779B97F4A7C15) & 0xFFFFFFFFFFFFFFFF
        value = self.state
        value = ((value ^ (value >> 30)) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
        value = ((value ^ (value >> 27)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
        return value ^ (value >> 31)

    def below(self, bound: int) -> int:
        if bound <= 0:
            raise ValueError("Random bound must be positive")
        bits = bound.bit_length()
        mask = (1 << bits) - 1
        while True:
            value = 0
            remaining = bits
            while remaining > 0:
                value = (value << 64) | self.next()
                remaining -= 64
            value &= mask
            if value < bound:
                return value


def _stream(seed: int, field_id: str, label: str) -> _SplitMix64:
    data = seed.to_bytes(8, "little") + field_id.encode("ascii") + b"\0" + label.encode("ascii")
    value = 0xCBF29CE484222325
    for byte in data:
        value = ((value ^ byte) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return _SplitMix64(value)


def _sample_ellipsoid(rng: _SplitMix64, size_mm: tuple[int, int, int]) -> tuple[int, int, int]:
    while True:
        point = tuple(rng.below(2 * _RANDOM_SCALE + 1) - _RANDOM_SCALE for _ in range(3))
        if sum(value * value for value in point) <= _RANDOM_SCALE * _RANDOM_SCALE:
            return tuple(
                _round_ratio(point[axis] * size_mm[axis], _RANDOM_SCALE)
                for axis in range(3)
            )


def _rotate_fixed(
    point_mm: tuple[int, int, int], rotation_millidegrees: tuple[int, int, int]
) -> tuple[int, int, int]:
    # Decimal Taylor evaluation with fixed precision keeps the quantized transform
    # independent of platform libm implementations.
    with localcontext() as context:
        context.prec = 48
        x, y, z = (Decimal(value) for value in point_mm)
        roll, pitch, heading = (
            _decimal_sin_cos(Decimal(angle) * _PI / Decimal(180_000))
            for angle in rotation_millidegrees[::-1]
        )
        sr, cr = roll
        sp, cp = pitch
        sh, ch = heading
        x, z = cr * x + sr * z, -sr * x + cr * z
        y, z = cp * y - sp * z, sp * y + cp * z
        x, y = ch * x - sh * y, sh * x + ch * y
        return tuple(int(value.quantize(Decimal(1), rounding=ROUND_HALF_EVEN)) for value in (x, y, z))


_PI = Decimal("3.1415926535897932384626433832795028841971693993751")


def _decimal_sin_cos(radians: Decimal) -> tuple[Decimal, Decimal]:
    with localcontext() as context:
        context.prec = 48
        two_pi = _PI * 2
        radians = (radians + _PI) % two_pi - _PI
        sine = radians
        cosine = Decimal(1)
        sine_term = radians
        cosine_term = Decimal(1)
        index = 1
        while True:
            sine_term *= -(radians * radians) / Decimal((2 * index) * (2 * index + 1))
            cosine_term *= -(radians * radians) / Decimal((2 * index - 1) * (2 * index))
            previous = sine + cosine
            sine += sine_term
            cosine += cosine_term
            if sine + cosine == previous or index > 80:
                return sine, cosine
            index += 1


def _inside_highway_corridor(
    point: tuple[int, int, int],
    object_radius_mm: int,
    highways: tuple[tuple[tuple[tuple[int, int, int], ...], int], ...],
    segment_index: Mapping[
        tuple[int, int, int], tuple[tuple[tuple[int, int, int], tuple[int, int, int], int], ...]
    ] | None = None,
) -> bool:
    segments = (
        segment_index.get(tuple(value // _HIGHWAY_INDEX_CELL_MM for value in point), ())
        if segment_index is not None
        else tuple(
            (start, end, passage_radius_mm)
            for samples, passage_radius_mm in highways
            for start, end in zip(samples, samples[1:])
        )
    )
    for start, end, passage_radius_mm in segments:
        vector = tuple(end[index] - start[index] for index in range(3))
        offset = tuple(point[index] - start[index] for index in range(3))
        length_squared = sum(value * value for value in vector)
        if not length_squared:
            continue
        dot = sum(offset[index] * vector[index] for index in range(3))
        clearance = passage_radius_mm + object_radius_mm
        if dot <= 0:
            distance_squared = sum(value * value for value in offset)
            if distance_squared < clearance * clearance:
                return True
        elif dot >= length_squared:
            tail = tuple(point[index] - end[index] for index in range(3))
            if sum(value * value for value in tail) < clearance * clearance:
                return True
        else:
            cross = (
                offset[1] * vector[2] - offset[2] * vector[1],
                offset[2] * vector[0] - offset[0] * vector[2],
                offset[0] * vector[1] - offset[1] * vector[0],
            )
            if sum(value * value for value in cross) < clearance * clearance * length_squared:
                return True
    return False


def _build_highway_segment_index(
    highways: tuple[tuple[tuple[tuple[int, int, int], ...], int], ...],
    maximum_object_radius_mm: int,
) -> Mapping[
    tuple[int, int, int], tuple[tuple[tuple[int, int, int], tuple[int, int, int], int], ...]
]:
    buckets: dict[
        tuple[int, int, int],
        list[tuple[tuple[int, int, int], tuple[int, int, int], int]],
    ] = {}
    for samples, passage_radius_mm in highways:
        for start, end in zip(samples, samples[1:]):
            segment = (start, end, passage_radius_mm)
            margin = passage_radius_mm + maximum_object_radius_mm
            minimum_cells = tuple(
                (min(start[axis], end[axis]) - margin) // _HIGHWAY_INDEX_CELL_MM
                for axis in range(3)
            )
            maximum_cells = tuple(
                (max(start[axis], end[axis]) + margin) // _HIGHWAY_INDEX_CELL_MM
                for axis in range(3)
            )
            for x_cell in range(minimum_cells[0], maximum_cells[0] + 1):
                for y_cell in range(minimum_cells[1], maximum_cells[1] + 1):
                    for z_cell in range(minimum_cells[2], maximum_cells[2] + 1):
                        buckets.setdefault((x_cell, y_cell, z_cell), []).append(segment)
    return {key: tuple(value) for key, value in buckets.items()}


def _weighted_choice(
    rng: _SplitMix64, choices: tuple[FieldObjectChoice, ...]
) -> FieldObjectChoice:
    selected = rng.below(sum(choice.weight for choice in choices))
    for choice in choices:
        if selected < choice.weight:
            return choice
        selected -= choice.weight
    raise AssertionError("Weighted selection exhausted valid choices")


def _parse_fixed_vector(
    value: Any,
    names: tuple[str, str, str],
    context: str,
    positive: bool,
    scale: int,
) -> tuple[int, int, int]:
    if not isinstance(value, dict) or set(value) != set(names):
        raise FieldDefinitionError(f"{context} benötigt genau {', '.join(names)}")
    values = tuple(_fixed_integer(value[name], f"{context}.{name}", scale, positive) for name in names)
    return values


def _fixed_integer(value: Any, label: str, scale: int, positive: bool = False) -> int:
    decimal_value = _decimal_number(value, label)
    try:
        fixed = int(
            (decimal_value * scale).quantize(
                Decimal(1), rounding=ROUND_HALF_EVEN
            )
        )
    except (ArithmeticError, ValueError) as error:
        raise FieldDefinitionError(f"{label} liegt außerhalb des unterstützten Bereichs") from error
    if positive and fixed <= 0:
        raise FieldDefinitionError(f"{label} muss positiv sein")
    return fixed


def _meter_to_mm(value: Decimal) -> int:
    return int((value * _COORDINATE_UNITS_PER_METER).quantize(Decimal(1), rounding=ROUND_HALF_EVEN))


def _meter_to_mm_ceil(value: Decimal) -> int:
    return int(
        (value * _COORDINATE_UNITS_PER_METER).to_integral_value(
            rounding=ROUND_CEILING
        )
    )


def _round_ratio(numerator: int, denominator: int) -> int:
    sign = -1 if numerator < 0 else 1
    quotient, remainder = divmod(abs(numerator), denominator)
    if remainder * 2 >= denominator:
        quotient += 1
    return sign * quotient


def _decimal_number(value: Any, label: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise FieldDefinitionError(f"{label} muss eine endliche Zahl sein")
    try:
        result = Decimal(str(value))
    except (ValueError, ArithmeticError) as error:
        raise FieldDefinitionError(f"{label} muss eine endliche Zahl sein") from error
    if not result.is_finite():
        raise FieldDefinitionError(f"{label} muss eine endliche Zahl sein")
    return result


def _valid_id(value: Any) -> bool:
    return isinstance(value, str) and _ID_PATTERN.fullmatch(value) is not None
