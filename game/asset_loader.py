"""Load and validate immutable, project-relative game asset definitions."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path, PurePosixPath, PureWindowsPath
from types import MappingProxyType
import time
from typing import Any, Callable

from game.scales import default_highway_gate_straight_length, minimum_highway_passage_radius
from game.map_schema import (
    MapDocument,
    MapFieldInstance,
    MapSchemaError,
    parse_map_document,
)
from game.field_generation import (
    FieldAsset,
    FieldDefinition,
    FieldDefinitionError,
    GeneratedFieldObject,
    generate_field_objects,
    instantiate_field,
    parse_field_asset,
)
from game.highway_geometry import RouteGate, build_route, transform_local_point


class AssetLoadError(ValueError):
    """Raised when a game asset definition or one of its resources is invalid."""


@dataclass(frozen=True)
class ModuleAssignment:
    anchor_id: str
    module_id: str


@dataclass(frozen=True)
class AssetDefinition:
    id: str
    name: str
    asset_type: str
    schema_version: int
    definition_path: Path
    model_path: Path
    textures: Mapping[str, Path]
    materials: Mapping[str, Path]
    configs: Mapping[str, Any]
    sounds: Mapping[str, Path]
    anchors_path: Path | None = None
    modules: tuple[ModuleAssignment, ...] = ()
    module_type: str | None = None
    mount_metadata_path: Path | None = None


@dataclass(frozen=True)
class WeaponEffectDefinition:
    id: str
    name: str
    effect_type: str
    definition_path: Path
    visual: Mapping[str, Any]


@dataclass(frozen=True)
class EngineEffectDefinition:
    id: str
    name: str
    definition_path: Path
    visual: Mapping[str, Any]


@dataclass(frozen=True)
class ObjectDefinition:
    id: str
    name: str
    asset_type: str
    schema_version: int
    category: str
    targetable: bool
    definition_path: Path
    model_path: Path
    textures: Mapping[str, Path]
    materials: Mapping[str, Path]
    configs: Mapping[str, Any]


@dataclass(frozen=True)
class MapObjectInstance:
    instance_id: str
    asset_id: str
    position: tuple[float, float, float]
    rotation_degrees: tuple[float, float, float]
    field_id: str | None = None
    scale_multiplier: float = 1.0
    generation_signature: str | None = None


AsteroidDefinition = ObjectDefinition
MapAsteroidInstance = MapObjectInstance


@dataclass(frozen=True)
class HighwayGateDefinition:
    id: str
    name: str
    definition_path: Path
    model_path: Path
    anchors_path: Path
    textures: Mapping[str, Path]
    materials: Mapping[str, Path]
    configs: Mapping[str, Any]
    access: Mapping[str, Any]
    metadata_passage_radius: float
    passage_center: tuple[float, float, float]
    capture_radius: float
    passage_radius: float
    persistent: bool


@dataclass(frozen=True)
class MapHighwayGateInstance:
    instance_id: str
    position: tuple[float, float, float]
    rotation_degrees: tuple[float, float, float]


@dataclass(frozen=True)
class MapHighwayInstance:
    instance_id: str
    gate_asset_id: str
    max_speed: float
    acceleration: float
    gates: tuple[MapHighwayGateInstance, ...]
    gate_straight_length: float
    curve_strength: float
    additional_arcs: int
    field_clearance_margin: float = 0.0


@dataclass(frozen=True)
class MapDefinition:
    id: str
    name: str
    faction_id: str | None
    visible_by_default: bool
    galaxy_position: tuple[int, int, int]
    fields: tuple[MapFieldInstance, ...]
    stargates: tuple[str, ...]
    stations: tuple[str, ...]
    highways: tuple[str, ...]
    definition_path: Path
    skybox_path: Path | None
    asteroids: tuple[MapObjectInstance, ...] = ()
    highway_instances: tuple[MapHighwayInstance, ...] = ()
    field_definitions: tuple[FieldDefinition, ...] = ()

    @property
    def objects(self) -> tuple[MapObjectInstance, ...]:
        return self.asteroids

_ID_PATTERN = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*\Z")
_COMMON_FIELDS = {
    "id", "name", "asset_type", "schema_version", "model", "textures", "materials", "configs"
}
_ASSET_FIELDS = {
    "ship": _COMMON_FIELDS | {"anchors", "modules"},
    "module": _COMMON_FIELDS | {"module_type", "mount_metadata", "sounds"},
}
_WEAPON_MODULE_TYPES = {"weapon_forward", "weapon_launcher", "weapon_turret"}
_WEAPON_CONFIG_FIELDS = {
    "effect_id", "level", "fire_rate", "shield_damage", "hull_damage", "projectile_speed",
    "range", "projectile_lifetime", "firing_cone_angle", "energy_per_shot",
    "muzzle_offset",
}
_REQUIRED_WEAPON_CONFIG_FIELDS = _WEAPON_CONFIG_FIELDS - {"muzzle_offset"}


def load_asset_definition(
    project_root: str | Path,
    asset_id: str,
    asset_type: str | None = None,
) -> AssetDefinition:
    """Load a ship or module definition by stable ID and validate its file references."""
    root = Path(project_root).expanduser().resolve()
    if not isinstance(asset_id, str) or not _ID_PATTERN.fullmatch(asset_id):
        raise AssetLoadError(f"Ungültige Asset-ID: {asset_id!r}")
    if asset_type not in (None, "ship", "module"):
        raise AssetLoadError(f"Unbekannter Asset-Typ: {asset_type!r}")

    candidates = {
        "ship": root / "assets" / "ships" / asset_id / "ship.json",
        "module": root / "assets" / "ships" / "modules" / asset_id / "module.json",
    }
    matches = [
        (kind, path)
        for kind, path in candidates.items()
        if (asset_type is None or asset_type == kind) and path.is_file()
    ]
    if not matches:
        expected = candidates[asset_type] if asset_type else root / "assets"
        raise AssetLoadError(f"Asset '{asset_id}' ({asset_type or 'beliebiger Typ'}) nicht gefunden: {expected}")
    if len(matches) > 1:
        raise AssetLoadError(f"Asset-ID '{asset_id}' ist mehrdeutig; Asset-Typ angeben")

    found_type, definition_path = matches[0]
    data = _read_json(definition_path)
    if not isinstance(data, dict):
        raise AssetLoadError(f"Ungültige Assetdefinition in {definition_path}: JSON-Objekt erwartet")
    unknown_fields = set(data) - _ASSET_FIELDS[found_type]
    if unknown_fields:
        raise AssetLoadError(
            f"Unbekannte Felder in {definition_path}: {', '.join(sorted(unknown_fields))}"
        )

    type_fields = {"anchors", "modules"} if found_type == "ship" else {"module_type", "mount_metadata"}
    required = _COMMON_FIELDS | type_fields
    missing = sorted(field for field in required if field not in data)
    if missing:
        raise AssetLoadError(f"Pflichtfelder fehlen in {definition_path}: {', '.join(missing)}")
    if data["id"] != asset_id:
        raise AssetLoadError(f"Asset-ID in {definition_path} ist {data['id']!r}, erwartet {asset_id!r}")
    if data["asset_type"] != found_type:
        raise AssetLoadError(
            f"Asset-Typ in {definition_path} ist {data['asset_type']!r}, erwartet {found_type!r}"
        )
    if type(data["schema_version"]) is not int or data["schema_version"] not in {1, 2}:
        raise AssetLoadError(f"Nicht unterstützte schema_version in {definition_path}: {data['schema_version']!r}")
    if not isinstance(data["name"], str) or not data["name"].strip():
        raise AssetLoadError(f"Ungültiger Anzeigename in {definition_path}")

    model_path = _resource_path(root, data["model"], "Modell", definition_path)
    raw_textures = data["textures"]
    if not isinstance(raw_textures, dict) or not raw_textures:
        raise AssetLoadError(f"textures muss in {definition_path} ein nichtleeres Objekt sein")
    textures: dict[str, Path] = {}
    for texture_name, texture_value in raw_textures.items():
        if not isinstance(texture_name, str) or not texture_name.strip():
            raise AssetLoadError(f"Ungültiger Texturschlüssel in {definition_path}")
        textures[texture_name] = _resource_path(
            root, texture_value, f"Textur '{texture_name}'", definition_path
        )
    raw_materials = data["materials"]
    if not isinstance(raw_materials, dict) or not raw_materials:
        raise AssetLoadError(f"materials muss in {definition_path} ein nichtleeres Objekt sein")
    materials: dict[str, Path] = {}
    for material_name, material_value in raw_materials.items():
        if not isinstance(material_name, str) or not material_name.strip():
            raise AssetLoadError(f"Ungültiger Materialschlüssel in {definition_path}")
        materials[material_name] = _resource_path(
            root, material_value, f"Material '{material_name}'", definition_path
        )
    configs = data["configs"]
    if not isinstance(configs, dict):
        raise AssetLoadError(f"configs muss in {definition_path} ein JSON-Objekt sein")

    if found_type == "ship":
        if data["schema_version"] != 2:
            raise AssetLoadError(f"Ship-Assets benötigen schema_version 2 in {definition_path}")
        _validate_ship_capacities(configs, definition_path)
        _validate_ship_recovery(configs, definition_path)
        anchors_path = _resource_path(root, data["anchors"], "Ankerdefinition", definition_path)
        raw_modules = data["modules"]
        if not isinstance(raw_modules, list) or not raw_modules:
            raise AssetLoadError(f"modules muss in {definition_path} eine nichtleere Liste sein")
        assignments: list[ModuleAssignment] = []
        seen_anchors: set[str] = set()
        for index, raw_assignment in enumerate(raw_modules):
            context = f"{definition_path}: modules[{index}]"
            if not isinstance(raw_assignment, dict) or set(raw_assignment) != {"anchor_id", "module_id"}:
                raise AssetLoadError(f"Ungültige Modulzuordnung in {context}: anchor_id und module_id erwartet")
            anchor_id = raw_assignment["anchor_id"]
            module_id = raw_assignment["module_id"]
            if not isinstance(anchor_id, str) or not anchor_id.strip():
                raise AssetLoadError(f"Ungültige anchor_id in {context}")
            if anchor_id in seen_anchors:
                raise AssetLoadError(f"Anchor '{anchor_id}' ist in {definition_path} mehrfach belegt")
            if not isinstance(module_id, str) or not _ID_PATTERN.fullmatch(module_id):
                raise AssetLoadError(f"Ungültige module_id in {context}: {module_id!r}")
            seen_anchors.add(anchor_id)
            assignments.append(ModuleAssignment(anchor_id, module_id))
        return AssetDefinition(
            id=asset_id,
            name=data["name"],
            asset_type=found_type,
            schema_version=data["schema_version"],
            definition_path=definition_path,
            model_path=model_path,
            textures=MappingProxyType(textures),
            materials=MappingProxyType(materials),
            configs=_freeze(configs),
            sounds=MappingProxyType({}),
            anchors_path=anchors_path,
            modules=tuple(assignments),
        )

    module_type = data["module_type"]
    if not isinstance(module_type, str) or not module_type.strip():
        raise AssetLoadError(f"Ungültiger module_type in {definition_path}")
    sound_fields = {"fire"} if module_type in _WEAPON_MODULE_TYPES else {"engine_loop"} if module_type == "engine" else set()
    raw_sounds = data.get("sounds", {})
    if not isinstance(raw_sounds, dict) or set(raw_sounds) - sound_fields:
        expected = ", ".join(sorted(sound_fields)) or "no sound fields"
        raise AssetLoadError(f"Ungültige sounds in {definition_path}: erlaubt {expected}")
    sounds = {
        name: _resource_path(root, value, f"Sound '{name}'", definition_path)
        for name, value in raw_sounds.items()
    }
    if module_type in _WEAPON_MODULE_TYPES:
        if data["schema_version"] != 2:
            raise AssetLoadError(f"Waffenmodule benötigen schema_version 2 in {definition_path}")
        _validate_weapon_config(configs, definition_path)
        load_weapon_effect_definition(root, configs["effect_id"])
    elif module_type == "engine":
        if data["schema_version"] != 1:
            raise AssetLoadError(f"Engine-Module benötigen schema_version 1 in {definition_path}")
        _validate_engine_config(configs, definition_path)
        load_engine_effect_definition(root, configs["effect_id"])
    mount_metadata_path = _resource_path(
        root, data["mount_metadata"], "Montage-Metadaten", definition_path
    )
    return AssetDefinition(
        id=asset_id,
        name=data["name"],
        asset_type=found_type,
        schema_version=data["schema_version"],
        definition_path=definition_path,
        model_path=model_path,
        textures=MappingProxyType(textures),
        materials=MappingProxyType(materials),
        configs=_freeze(configs),
        sounds=MappingProxyType(sounds),
        module_type=module_type,
        mount_metadata_path=mount_metadata_path,
    )


def load_map_definition(
    project_root: str | Path,
    map_id: str,
    phase_callback: Callable[[str, float], None] | None = None,
) -> MapDefinition:
    """Load a schema-v3 map and resolve its referenced assets and resources."""
    load_started = time.perf_counter()
    root = Path(project_root).expanduser().resolve()
    if not isinstance(map_id, str) or not _ID_PATTERN.fullmatch(map_id):
        raise AssetLoadError(f"Ungültige Map-ID: {map_id!r}")

    definition_path = root / "assets" / "sols" / map_id / "map.json"
    if not definition_path.is_file():
        raise AssetLoadError(f"Map '{map_id}' nicht gefunden: {definition_path}")
    try:
        document = parse_map_document(_read_json(definition_path), expected_id=map_id)
    except MapSchemaError as error:
        raise AssetLoadError(f"Ungültige Map-Definition in {definition_path}: {error}") from error

    skybox_path = validate_map_document_assets(root, document)

    authored_objects = tuple(
        MapObjectInstance(
            item.instance_id, item.asset_id, item.position, item.rotation_degrees
        )
        for item in document.objects
    )
    field_definitions, generated_objects = generate_map_field_preview(
        root, document, phase_callback=phase_callback, map_assets_started=load_started
    )
    highway_instances = tuple(
        MapHighwayInstance(
            highway.instance_id,
            highway.gate_asset_id,
            highway.max_speed,
            highway.acceleration,
            tuple(
                MapHighwayGateInstance(gate.instance_id, gate.position, gate.rotation_degrees)
                for gate in highway.gates
            ),
            highway.gate_straight_length,
            highway.curve_strength,
            highway.additional_arcs,
            highway.field_clearance_margin,
        )
        for highway in document.highways
    )
    authored_ids = {
        instance_id
        for instance_id in (
            *(item.instance_id for item in authored_objects),
            *(highway.instance_id for highway in highway_instances),
            *(gate.instance_id for highway in highway_instances for gate in highway.gates),
        )
    }
    if any(item.instance_id in authored_ids for item in generated_objects):
        raise AssetLoadError("Generierte Field-Instanz-ID kollidiert mit einer Map-Instanz-ID")
    objects = authored_objects + generated_objects
    return MapDefinition(
        id=document.id,
        name=document.name,
        faction_id=document.faction_id,
        visible_by_default=document.visible_by_default,
        galaxy_position=document.galaxy_position,
        fields=document.fields,
        stargates=document.stargates,
        stations=document.stations,
        highways=(),
        definition_path=definition_path,
        skybox_path=skybox_path,
        asteroids=objects,
        highway_instances=highway_instances,
        field_definitions=field_definitions,
    )


def generate_map_field_preview(
    project_root: str | Path,
    document: MapDocument,
    *,
    field_instance_ids: Iterable[str] | None = None,
    phase_callback: Callable[[str, float], None] | None = None,
    map_assets_started: float | None = None,
) -> tuple[tuple[FieldDefinition, ...], tuple[MapObjectInstance, ...]]:
    """Generate field previews with the same assets, routes, and rules as map loading."""
    root = Path(project_root).expanduser().resolve()
    available_ids = {instance.instance_id for instance in document.fields}
    selected_ids = (
        available_ids if field_instance_ids is None else set(field_instance_ids)
    )
    if not selected_ids <= available_ids:
        raise ValueError(
            "Field-Preview enthält unbekannte Instanz-IDs: "
            + ", ".join(sorted(selected_ids - available_ids))
        )
    fields = tuple(
        instantiate_field(load_field_definition(root, instance.asset_id), instance)
        for instance in document.fields
        if instance.instance_id in selected_ids
    )
    object_definitions = {}
    for field in fields:
        for choice in field.object_choices:
            if choice.asset_id not in object_definitions:
                object_definitions[choice.asset_id] = load_object_definition(
                    root, choice.asset_id
                )

    highway_corridors = []
    gate_definitions = {}
    for highway in document.highways:
        gate_definition = gate_definitions.get(highway.gate_asset_id)
        if gate_definition is None:
            gate_definition = load_highway_gate_definition(root, highway.gate_asset_id)
            gate_definitions[highway.gate_asset_id] = gate_definition
        route_gates = tuple(
            RouteGate(
                transform_local_point(
                    gate_definition.passage_center, gate.position, gate.rotation_degrees
                ),
                gate.rotation_degrees,
            )
            for gate in highway.gates
        )
        samples = build_route(
            route_gates,
            gate_straight_length=highway.gate_straight_length,
            curve_strength=highway.curve_strength,
            additional_arcs=highway.additional_arcs,
        )
        highway_corridors.append((
            tuple(
                tuple(_quantize_millimeters(coordinate) for coordinate in sample.position)
                for sample in samples
            ),
            _quantize_millimeters(
                gate_definition.passage_radius + highway.field_clearance_margin
            ),
        ))
    if phase_callback is not None:
        if map_assets_started is None:
            raise ValueError("map_assets_started is required when reporting map-load phases")
        phase_callback(
            "map_assets_and_routes", time.perf_counter() - map_assets_started
        )
    generation_started = time.perf_counter()
    generated = tuple(
        MapObjectInstance(
            item.instance_id, item.asset_id, item.position, item.rotation_degrees,
            item.field_id, item.scale_multiplier, item.generation_signature,
        )
        for field in fields
        for item in generate_field_objects(field, object_definitions, tuple(highway_corridors))
    )
    if phase_callback is not None:
        phase_callback("field_generation", time.perf_counter() - generation_started)
    authored_ids = {
        instance_id
        for instance_id in (
            *(item.instance_id for item in document.objects),
            *(highway.instance_id for highway in document.highways),
            *(gate.instance_id for highway in document.highways for gate in highway.gates),
        )
    }
    if any(item.instance_id in authored_ids for item in generated):
        raise AssetLoadError("Generierte Field-Instanz-ID kollidiert mit einer Map-Instanz-ID")
    return fields, generated


def validate_map_document_assets(
    project_root: str | Path, document: MapDocument
) -> Path | None:
    """Resolve and validate resources referenced by renderer-independent map data."""
    root = Path(project_root).expanduser().resolve()
    context = root / "assets" / "sols" / document.id / "map.json"
    for asset_id in {instance.asset_id for instance in document.objects}:
        load_object_definition(root, asset_id)
    for field in document.fields:
        asset = load_field_definition(root, field.asset_id)
        for choice in asset.object_choices:
            load_object_definition(root, choice.asset_id)
    for asset_id in {highway.gate_asset_id for highway in document.highways}:
        load_highway_gate_definition(root, asset_id)
    if document.skybox is None:
        return None
    return _resource_path(root, document.skybox, "Skybox", context)


def load_field_definition(project_root: str | Path, field_id: str) -> FieldAsset:
    root = Path(project_root).expanduser().resolve()
    if not isinstance(field_id, str) or not _ID_PATTERN.fullmatch(field_id):
        raise AssetLoadError(f"Ungültige Field-ID: {field_id!r}")
    definition_path = root / "assets" / "fields" / field_id / "field.json"
    if not definition_path.is_file():
        raise AssetLoadError(f"Field-Asset '{field_id}' nicht gefunden: {definition_path}")
    try:
        return parse_field_asset(_read_json(definition_path), field_id)
    except (FieldDefinitionError, OSError, ValueError) as error:
        raise AssetLoadError(
            f"Ungültige Field-Definition in {definition_path}: {error}"
        ) from error


def _quantize_millimeters(value: float) -> int:
    from decimal import Decimal, ROUND_HALF_EVEN

    return int(
        (Decimal(str(value)) * 1000).quantize(
            Decimal(1), rounding=ROUND_HALF_EVEN
        )
    )


def load_highway_gate_definition(
    project_root: str | Path, gate_id: str
) -> HighwayGateDefinition:
    root = Path(project_root).expanduser().resolve()
    if not isinstance(gate_id, str) or not _ID_PATTERN.fullmatch(gate_id):
        raise AssetLoadError(f"Ungültige Highway-Gate-ID: {gate_id!r}")
    definition_path = root / "assets" / "infrastructure" / "highway_gates" / gate_id / "highway.json"
    if not definition_path.is_file():
        raise AssetLoadError(f"Highway-Gate-Asset '{gate_id}' nicht gefunden: {definition_path}")
    data = _read_json(definition_path)
    required = {"id", "name", "asset_type", "schema_version", "model", "anchors", "textures", "materials", "access", "configs"}
    if not isinstance(data, dict) or not required <= set(data) or set(data) - required - {"persistent"}:
        raise AssetLoadError(f"Ungültige Highway-Gate-Definition in {definition_path}: unerwartete oder fehlende Felder")
    if (data["id"] != gate_id or data["asset_type"] != "highway_gate"
            or type(data["schema_version"]) is not int or data["schema_version"] != 3):
        raise AssetLoadError(f"Ungültige ID, asset_type oder schema_version in {definition_path}")
    persistent = data.get("persistent", False)
    if not isinstance(data["name"], str) or not data["name"].strip() or not isinstance(persistent, bool):
        raise AssetLoadError(f"Ungültiger Name oder persistent-Wert in {definition_path}")
    model_path = _resource_path(root, data["model"], "Modell", definition_path)
    if model_path.suffix.lower() != ".obj":
        raise AssetLoadError(f"Highway-Gate-Modell muss ein OBJ sein in {definition_path}")
    anchors_path = _resource_path(root, data["anchors"], "Anker-Metadaten", definition_path)
    metadata = _read_json(anchors_path)
    if (
        not isinstance(metadata, dict)
        or not {"schema", "type", "class", "passage_radius", "units", "forward", "anchors"} <= set(metadata)
        or metadata.get("schema") != "modelweaver.anchors.v1"
        or metadata.get("type") != "highway_gate"
        or not isinstance(metadata.get("class"), str)
        or metadata.get("units") != "m"
        or metadata.get("forward") != "+Y"
        or not _is_finite_number(metadata.get("passage_radius"))
        or metadata["passage_radius"] <= 0.0
    ):
        raise AssetLoadError(f"Ungültige highway_gate Anchor-Metadaten in {anchors_path}")
    raw_anchors = metadata.get("anchors")
    if not isinstance(raw_anchors, list):
        raise AssetLoadError(f"Ungültige highway_gate Anchor-Liste in {anchors_path}")
    for anchor in raw_anchors:
        if (
            not isinstance(anchor, dict)
            or not {"name", "type", "class", "position", "forward", "up"} <= set(anchor)
            or not isinstance(anchor["name"], str)
            or not isinstance(anchor["type"], str)
            or not isinstance(anchor["class"], str)
            or any(
                not isinstance(anchor[field], list)
                or len(anchor[field]) != 3
                or any(not _is_finite_number(component) for component in anchor[field])
                for field in ("position", "forward", "up")
            )
        ):
            raise AssetLoadError(f"Ungültiger Anchor-Eintrag in {anchors_path}")
    path_centers = [anchor for anchor in raw_anchors if isinstance(anchor, dict) and anchor.get("type") == "path_center"]
    if len(path_centers) > 1:
        raise AssetLoadError(f"Mehrere path_center-Anker in {anchors_path}")
    passage_center = (0.0, 0.0, 0.0)
    if path_centers:
        raw_center = path_centers[0].get("position")
        if (not isinstance(raw_center, list) or len(raw_center) != 3
                or any(not _is_finite_number(value) for value in raw_center)):
            raise AssetLoadError(f"Ungültiger path_center-Anker in {anchors_path}")
        passage_center = tuple(raw_center)
    configs = data["configs"]
    config_fields = {"capture_radius", "passage_radius", "damage", "recovery"}
    if not isinstance(configs, dict) or set(configs) - config_fields or not {"damage", "recovery"} <= set(configs):
        raise AssetLoadError(f"Ungültige configs in {definition_path}")
    for field in ("capture_radius", "passage_radius"):
        if field in configs and (not _is_finite_number(configs[field]) or configs[field] <= 0.0):
            raise AssetLoadError(f"Ungültiger configs.{field} in {definition_path}: positiver endlicher Wert erwartet")
    model_radius = metadata["passage_radius"]
    capture_radius = configs.get("capture_radius", model_radius)
    passage_radius = configs.get("passage_radius", model_radius)
    if passage_radius > model_radius:
        raise AssetLoadError(f"configs.passage_radius überschreitet Metadatenradius in {definition_path}")
    if passage_radius < minimum_highway_passage_radius():
        raise AssetLoadError(f"Effektiver passage_radius unterschreitet die Medium-Kollisionshülle in {definition_path}")
    damage = configs["damage"]
    if not isinstance(damage, dict) or set(damage) != {"maximum_shield", "maximum_hull"}:
        raise AssetLoadError(f"Ungültige configs.damage in {definition_path}")
    if (not _is_finite_number(damage["maximum_shield"]) or damage["maximum_shield"] < 0.0
            or not _is_finite_number(damage["maximum_hull"]) or damage["maximum_hull"] <= 0.0):
        raise AssetLoadError(f"Ungültige damage-Maxima in {definition_path}")
    recovery = configs["recovery"]
    recovery_fields = {"shield_regeneration_rate", "hull_regeneration_rate"}
    if not isinstance(recovery, dict) or set(recovery) != recovery_fields or any(
        not _is_finite_number(recovery[field]) or recovery[field] < 0.0 for field in recovery_fields
    ):
        raise AssetLoadError(f"Ungültige configs.recovery in {definition_path}")
    if persistent and recovery["hull_regeneration_rate"] <= 0.0:
        raise AssetLoadError(f"persistent Highway-Gates benötigen positive hull_regeneration_rate in {definition_path}")
    access = data["access"]
    if (not isinstance(access, dict) or "allowed_types" not in access
            or not isinstance(access["allowed_types"], list) or not access["allowed_types"]
            or any(not isinstance(item, str) or not item.strip() for item in access["allowed_types"])
            or any(item != "ship" for item in access["allowed_types"])):
        raise AssetLoadError(f"Ungültige access-Regel in {definition_path}")
    if "ship" in access["allowed_types"] and (
        not isinstance(access.get("ship_classes"), list) or not access["ship_classes"]
        or any(not isinstance(item, str) or not item.strip() for item in access["ship_classes"])
    ):
        raise AssetLoadError(f"Ship-Zugriff benötigt ship_classes in {definition_path}")
    if set(access) - {"allowed_types", "ship_classes"}:
        raise AssetLoadError(f"Unbekannte access-Felder in {definition_path}")
    textures = _load_resource_map(root, data["textures"], "Textur", definition_path)
    materials = _load_resource_map(root, data["materials"], "Material", definition_path)
    if not any(path.suffix.lower() == ".png" for path in textures.values()):
        raise AssetLoadError(f"Highway-Gates benötigen eine PNG-Texturreferenz in {definition_path}")
    if not any(path.suffix.lower() == ".mtl" for path in materials.values()):
        raise AssetLoadError(f"Highway-Gates benötigen eine MTL-Materialreferenz in {definition_path}")
    return HighwayGateDefinition(
        gate_id, data["name"], definition_path, model_path, anchors_path,
        MappingProxyType(textures),
        MappingProxyType(materials),
        _freeze(configs), _freeze(access), model_radius, passage_center, capture_radius,
        passage_radius, persistent,
    )


def highway_access_allowed(access: Mapping[str, Any] | None, object_type: str, object_class: str | None = None) -> bool:
    """Check authored access without initiating route traversal or selection side effects."""
    if not isinstance(access, Mapping):
        return False
    allowed_types = access.get("allowed_types")
    if not isinstance(allowed_types, (list, tuple)) or object_type not in allowed_types:
        return False
    if object_type == "ship":
        classes = access.get("ship_classes")
        return isinstance(classes, (list, tuple)) and object_class is not None and object_class in classes
    return False


def highway_ship_access_allowed(
    project_root: str | Path,
    access: Mapping[str, Any] | None,
    ship_asset_id: str,
) -> bool:
    """Evaluate ship access using only its top-level anchor-document class."""
    if not isinstance(access, Mapping):
        return False
    allowed_types = access.get("allowed_types")
    if not isinstance(allowed_types, (list, tuple)) or "ship" not in allowed_types:
        return False
    ship = load_asset_definition(project_root, ship_asset_id, "ship")
    if ship.anchors_path is None:
        return False
    metadata = _read_json(ship.anchors_path)
    if not isinstance(metadata, dict) or metadata.get("schema") != "modelweaver.anchors.v1":
        return False
    ship_class = metadata.get("class")
    if not isinstance(ship_class, str) or not ship_class:
        return False
    return highway_access_allowed(access, "ship", ship_class)


def load_object_definition(project_root: str | Path, object_id: str) -> ObjectDefinition:
    """Load one immutable, reusable world-object definition and its resources."""
    root = Path(project_root).expanduser().resolve()
    if not isinstance(object_id, str) or not _ID_PATTERN.fullmatch(object_id):
        raise AssetLoadError(f"Ungültige Objekt-ID: {object_id!r}")

    definition_path = root / "assets" / "objects" / object_id / "object.json"
    if not definition_path.is_file():
        raise AssetLoadError(f"Objekt-Asset '{object_id}' nicht gefunden: {definition_path}")
    data = _read_json(definition_path)
    if not isinstance(data, dict):
        raise AssetLoadError(f"Ungültige Objekt-Definition in {definition_path}: JSON-Objekt erwartet")
    required = _COMMON_FIELDS | {"category"}
    optional = {"targetable"}
    if not required <= set(data) or set(data) - required - optional:
        raise AssetLoadError(
            f"Ungültige Objekt-Definition in {definition_path}: unerwartete oder fehlende Felder"
        )
    if data["id"] != object_id:
        raise AssetLoadError(f"Objekt-ID in {definition_path} ist {data['id']!r}, erwartet {object_id!r}")
    if data["asset_type"] != "object":
        raise AssetLoadError(f"Ungültiger asset_type in {definition_path}: 'object' erwartet")
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise AssetLoadError(f"Nicht unterstützte schema_version in {definition_path}: {data['schema_version']!r}")
    if not isinstance(data["name"], str) or not data["name"].strip():
        raise AssetLoadError(f"Ungültiger Anzeigename in {definition_path}")
    if not isinstance(data["category"], str) or not data["category"].strip():
        raise AssetLoadError(f"Ungültige category in {definition_path}: nichtleere Zeichenkette erwartet")
    targetable = data.get("targetable", True)
    if not isinstance(targetable, bool):
        raise AssetLoadError(f"Ungültiges targetable in {definition_path}: Boolean erwartet")

    model_path = _resource_path(root, data["model"], "Modell", definition_path)
    textures = _load_resource_map(root, data["textures"], "Textur", definition_path)
    materials = _load_resource_map(root, data["materials"], "Material", definition_path)
    if "diffuse" not in textures:
        raise AssetLoadError(f"textures.diffuse fehlt in {definition_path}")
    if "mtl" not in materials:
        raise AssetLoadError(f"materials.mtl fehlt in {definition_path}")
    configs = data["configs"]
    allowed_configs = {"collision_radius", "scale", "damage", "respawn"}
    if not isinstance(configs, dict) or "collision_radius" not in configs or set(configs) - allowed_configs:
        raise AssetLoadError(
            f"Ungültige configs in {definition_path}: collision_radius, scale, damage und respawn erwartet"
        )
    collision_radius = configs["collision_radius"]
    if not _is_finite_number(collision_radius) or collision_radius <= 0.0:
        raise AssetLoadError(
            f"Ungültiger configs.collision_radius in {definition_path}: positiver Meterwert erwartet"
        )
    scale = configs.get("scale", 1.0)
    if not _is_finite_number(scale) or scale <= 0.0:
        raise AssetLoadError(f"Ungültiges configs.scale in {definition_path}: positiver Wert erwartet")
    damage = configs.get("damage")
    if damage is not None:
        if not isinstance(damage, dict) or set(damage) - {"maximum_shield", "maximum_hull"}:
            raise AssetLoadError(f"Ungültige configs.damage in {definition_path}")
        maximum_shield = damage.get("maximum_shield", 0.0)
        maximum_hull = damage.get("maximum_hull")
        if not _is_finite_number(maximum_shield) or maximum_shield < 0.0:
            raise AssetLoadError(f"Ungültiges configs.damage.maximum_shield in {definition_path}")
        if maximum_hull is not None and (
            not _is_finite_number(maximum_hull) or maximum_hull < 0.0
        ):
            raise AssetLoadError(f"Ungültiges configs.damage.maximum_hull in {definition_path}")
        damage = {"maximum_shield": maximum_shield}
        if maximum_hull is not None:
            damage["maximum_hull"] = maximum_hull
    respawn = configs.get("respawn", {})
    if not isinstance(respawn, dict) or set(respawn) - {"min_seconds", "max_seconds"}:
        raise AssetLoadError(f"Ungültige configs.respawn in {definition_path}")
    minimum = respawn.get("min_seconds", 3600.0)
    maximum = respawn.get("max_seconds", 7200.0)
    if (
        not _is_finite_number(minimum)
        or not _is_finite_number(maximum)
        or minimum < 0.0
        or maximum < minimum
    ):
        raise AssetLoadError(f"Ungültige configs.respawn Grenzen in {definition_path}")
    normalized_configs = {
        "collision_radius": collision_radius,
        "scale": scale,
        "respawn": {"min_seconds": minimum, "max_seconds": maximum},
    }
    if damage is not None:
        normalized_configs["damage"] = damage
    return ObjectDefinition(
        id=object_id,
        name=data["name"],
        asset_type="object",
        schema_version=1,
        category=data["category"],
        targetable=targetable,
        definition_path=definition_path,
        model_path=model_path,
        textures=MappingProxyType(textures),
        materials=MappingProxyType(materials),
        configs=_freeze(normalized_configs),
    )


def load_asteroid_definition(project_root: str | Path, asteroid_id: str) -> ObjectDefinition:
    """Compatibility entry point for older consumers; loads only generic object assets."""
    return load_object_definition(project_root, asteroid_id)


def _load_resource_map(
    root: Path,
    values: Any,
    label: str,
    definition_path: Path,
) -> dict[str, Path]:
    if not isinstance(values, dict) or not values:
        raise AssetLoadError(f"{label.lower()}s muss in {definition_path} ein nichtleeres Objekt sein")
    resources: dict[str, Path] = {}
    for name, value in values.items():
        if not isinstance(name, str) or not name.strip():
            raise AssetLoadError(f"Ungültiger {label.lower()}schlüssel in {definition_path}")
        resources[name] = _resource_path(root, value, f"{label} '{name}'", definition_path)
    return resources


def load_weapon_effect_definition(
    project_root: str | Path,
    effect_id: str,
) -> WeaponEffectDefinition:
    """Load and validate one immutable weapon-shot visual definition by ID."""
    root = Path(project_root).expanduser().resolve()
    if not isinstance(effect_id, str) or not _ID_PATTERN.fullmatch(effect_id):
        raise AssetLoadError(f"Ungültige Schusseffekt-ID: {effect_id!r}")

    definition_path = root / "assets" / "weapon_effects" / effect_id / "effect.json"
    if not definition_path.is_file():
        raise AssetLoadError(f"Schusseffekt '{effect_id}' nicht gefunden: {definition_path}")
    data = _read_json(definition_path)
    expected_fields = {
        "id", "name", "asset_type", "schema_version", "effect_type", "visual"
    }
    if not isinstance(data, dict) or set(data) != expected_fields:
        raise AssetLoadError(f"Ungültige Schusseffekt-Definition in {definition_path}: unerwartete oder fehlende Felder")
    if data["id"] != effect_id:
        raise AssetLoadError(f"Schusseffekt-ID in {definition_path} ist {data['id']!r}, erwartet {effect_id!r}")
    if data["asset_type"] != "weapon_effect":
        raise AssetLoadError(f"Ungültiger asset_type in {definition_path}: 'weapon_effect' erwartet")
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise AssetLoadError(f"Nicht unterstützte schema_version in {definition_path}: {data['schema_version']!r}")
    if not isinstance(data["name"], str) or not data["name"].strip():
        raise AssetLoadError(f"Ungültiger Anzeigename in {definition_path}")
    if data["effect_type"] != "energy_projectile":
        raise AssetLoadError(f"Nicht unterstützter effect_type in {definition_path}: {data['effect_type']!r}")

    visual = data["visual"]
    visual_fields = {"shape", "color", "size", "glow_intensity", "trail"}
    optional_visual_fields = {"layers", "muzzle_flash", "impacts"}
    if (
        not isinstance(visual, dict)
        or not visual_fields <= set(visual)
        or set(visual) - visual_fields - optional_visual_fields
    ):
        raise AssetLoadError(f"Ungültige visual-Definition in {definition_path}")
    if not isinstance(visual["shape"], str) or visual["shape"] not in {"orb", "diamond"}:
        raise AssetLoadError(f"Ungültige visual.shape in {definition_path}: 'orb' oder 'diamond' erwartet")
    _validate_color(visual["color"], f"{definition_path}: visual.color")
    if not _is_finite_number(visual["size"]) or not 0.01 <= visual["size"] <= 5.0:
        raise AssetLoadError(f"Ungültiger visual.size in {definition_path}: erwartet 0.01 bis 5 Meter")
    if (
        not _is_finite_number(visual["glow_intensity"])
        or not 0.0 <= visual["glow_intensity"] <= 8.0
    ):
        raise AssetLoadError(f"Ungültiger visual.glow_intensity in {definition_path}: erwartet 0 bis 8")

    trail = visual["trail"]
    trail_fields = {"enabled", "duration_seconds", "width_pixels", "color"}
    if (
        not isinstance(trail, dict)
        or not trail_fields <= set(trail)
        or set(trail) - trail_fields - {"fade_power", "segments"}
    ):
        raise AssetLoadError(f"Ungültige visual.trail-Definition in {definition_path}")
    if not isinstance(trail["enabled"], bool):
        raise AssetLoadError(f"Ungültiger visual.trail.enabled in {definition_path}: Boolean erwartet")
    if (
        not _is_finite_number(trail["duration_seconds"])
        or not 0.0 <= trail["duration_seconds"] <= 2.0
        or (trail["enabled"] and trail["duration_seconds"] <= 0.0)
    ):
        raise AssetLoadError(f"Ungültige visual.trail.duration_seconds in {definition_path}: erwartet 0 bis 2 Sekunden")
    if (
        not _is_finite_number(trail["width_pixels"])
        or not 0.0 <= trail["width_pixels"] <= 16.0
        or (trail["enabled"] and trail["width_pixels"] <= 0.0)
    ):
        raise AssetLoadError(f"Ungültige visual.trail.width_pixels in {definition_path}: erwartet 0 bis 16 Pixel")
    _validate_color(trail["color"], f"{definition_path}: visual.trail.color")
    if "fade_power" in trail and (
        not _is_finite_number(trail["fade_power"])
        or not 0.2 <= trail["fade_power"] <= 4.0
    ):
        raise AssetLoadError(f"Ungültiges visual.trail.fade_power in {definition_path}")
    if "segments" in trail and (type(trail["segments"]) is not int or not 2 <= trail["segments"] <= 24):
        raise AssetLoadError(f"Ungültiges visual.trail.segments in {definition_path}")
    _validate_weapon_visual_profiles(visual, definition_path)

    return WeaponEffectDefinition(
        id=effect_id,
        name=data["name"],
        effect_type=data["effect_type"],
        definition_path=definition_path,
        visual=_freeze(visual),
    )


def _validate_weapon_visual_profiles(visual: dict[str, Any], definition_path: Path) -> None:
    layers = visual.get("layers")
    if layers is not None:
        if not isinstance(layers, dict) or set(layers) != {"core", "shell"}:
            raise AssetLoadError(f"Ungültige visual.layers-Definition in {definition_path}")
        for layer_name, layer in layers.items():
            context = f"{definition_path}: visual.layers.{layer_name}"
            if not isinstance(layer, dict) or set(layer) != {"color", "size_scale", "opacity"}:
                raise AssetLoadError(f"Ungültige Sprite-Layerdefinition in {context}")
            _validate_color(layer["color"], f"{context}.color")
            for field, minimum, maximum in (("size_scale", 0.05, 5.0), ("opacity", 0.0, 1.0)):
                if not _is_finite_number(layer[field]) or not minimum <= layer[field] <= maximum:
                    raise AssetLoadError(f"Ungültiger Wert in {context}.{field}")

    muzzle = visual.get("muzzle_flash")
    if muzzle is not None:
        if not isinstance(muzzle, dict) or set(muzzle) != {
            "enabled", "core_color", "shell_color", "size_scale", "core_scale", "shell_scale",
            "lifetime_seconds", "fade_power"
        }:
            raise AssetLoadError(f"Ungültige visual.muzzle_flash-Definition in {definition_path}")
        if not isinstance(muzzle["enabled"], bool):
            raise AssetLoadError(f"Ungültiger visual.muzzle_flash.enabled in {definition_path}")
        _validate_color(muzzle["core_color"], f"{definition_path}: visual.muzzle_flash.core_color")
        _validate_color(muzzle["shell_color"], f"{definition_path}: visual.muzzle_flash.shell_color")
        for field, minimum, maximum in (
            ("size_scale", 0.1, 5.0),
            ("core_scale", 0.05, 2.0),
            ("shell_scale", 0.1, 5.0),
            ("lifetime_seconds", 0.01, 0.5),
            ("fade_power", 0.2, 4.0),
        ):
            if not _is_finite_number(muzzle[field]) or not minimum <= muzzle[field] <= maximum:
                raise AssetLoadError(f"Ungültiger visual.muzzle_flash.{field} in {definition_path}")

    impacts = visual.get("impacts")
    if impacts is not None:
        if (
            not isinstance(impacts, dict)
            or not {"hull", "shield"} <= set(impacts)
            or set(impacts) - {"hull", "shield", "destruction"}
        ):
            raise AssetLoadError(f"Ungültige visual.impacts-Definition in {definition_path}")
        for impact_name, impact in impacts.items():
            context = f"{definition_path}: visual.impacts.{impact_name}"
            if not isinstance(impact, dict) or set(impact) != {
                "shape", "core_color", "shell_color", "size_scale", "core_scale", "shell_scale",
                "lifetime_seconds", "fade_power", "growth_scale"
            }:
                raise AssetLoadError(f"Ungültiges Trefferprofil in {context}")
            if not isinstance(impact["shape"], str) or impact["shape"] not in {"orb", "diamond", "ring"}:
                raise AssetLoadError(f"Ungültiges visual.impacts.{impact_name}.shape in {definition_path}")
            _validate_color(impact["core_color"], f"{context}.core_color")
            _validate_color(impact["shell_color"], f"{context}.shell_color")
            for field, minimum, maximum in (
                ("size_scale", 0.1, 8.0),
                ("core_scale", 0.05, 2.0),
                ("shell_scale", 0.1, 5.0),
                ("lifetime_seconds", 0.02, 2.0),
                ("fade_power", 0.2, 4.0),
                ("growth_scale", 0.5, 4.0),
            ):
                if not _is_finite_number(impact[field]) or not minimum <= impact[field] <= maximum:
                    raise AssetLoadError(f"Ungültiger Wert in {context}.{field}")


def load_engine_effect_definition(
    project_root: str | Path,
    effect_id: str,
) -> EngineEffectDefinition:
    """Load and validate one engine module's continuous exhaust effect."""
    root = Path(project_root).expanduser().resolve()
    if not isinstance(effect_id, str) or not _ID_PATTERN.fullmatch(effect_id):
        raise AssetLoadError(f"Ungültige Antriebseffekt-ID: {effect_id!r}")

    definition_path = root / "assets" / "engine_effects" / effect_id / "effect.json"
    if not definition_path.is_file():
        raise AssetLoadError(f"Antriebseffekt '{effect_id}' nicht gefunden: {definition_path}")
    data = _read_json(definition_path)
    expected_fields = {"id", "name", "asset_type", "schema_version", "visual"}
    if not isinstance(data, dict) or set(data) != expected_fields:
        raise AssetLoadError(f"Ungültige Antriebseffekt-Definition in {definition_path}")
    if data["id"] != effect_id or data["asset_type"] != "engine_effect":
        raise AssetLoadError(f"ID oder asset_type in {definition_path} ist ungültig")
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise AssetLoadError(f"Nicht unterstützte schema_version in {definition_path}: {data['schema_version']!r}")
    if not isinstance(data["name"], str) or not data["name"].strip():
        raise AssetLoadError(f"Ungültiger Anzeigename in {definition_path}")

    visual = data["visual"]
    visual_fields = {
        "emitter_offset", "idle_intensity", "maximum_intensity",
        "glow_intensity", "particles", "layers",
    }
    if (
        not isinstance(visual, dict)
        or not visual_fields <= set(visual)
        or set(visual) - visual_fields - {"plume"}
    ):
        raise AssetLoadError(f"Ungültige visual-Definition in {definition_path}")
    _validate_vector3(visual["emitter_offset"], f"{definition_path}: visual.emitter_offset")
    for field, minimum, maximum in (
        ("idle_intensity", 0.0, 1.0),
        ("maximum_intensity", 0.0, 1.0),
        ("glow_intensity", 0.0, 8.0),
    ):
        value = visual[field]
        if not _is_finite_number(value) or not minimum <= value <= maximum:
            raise AssetLoadError(f"Ungültiger visual.{field} in {definition_path}")
    if visual["maximum_intensity"] < visual["idle_intensity"]:
        raise AssetLoadError(f"visual.maximum_intensity ist kleiner als idle_intensity in {definition_path}")

    particles = visual["particles"]
    particle_fields = {
        "birth_rate_idle", "birth_rate_maximum", "size_meters",
        "lifetime_seconds", "lifetime_spread_seconds", "velocity_mps",
        "velocity_spread_mps", "emitter_radius_meters",
    }
    if not isinstance(particles, dict) or set(particles) != particle_fields:
        raise AssetLoadError(f"Ungültige visual.particles-Definition in {definition_path}")
    for field, minimum, maximum in (
        ("birth_rate_idle", 0.0, 200.0),
        ("birth_rate_maximum", 0.1, 500.0),
        ("size_meters", 0.01, 2.0),
        ("lifetime_seconds", 0.05, 5.0),
        ("lifetime_spread_seconds", 0.0, 2.0),
        ("velocity_mps", 0.1, 50.0),
        ("velocity_spread_mps", 0.0, 20.0),
        ("emitter_radius_meters", 0.0, 1.0),
    ):
        value = particles[field]
        if not _is_finite_number(value) or not minimum <= value <= maximum:
            raise AssetLoadError(f"Ungültiger visual.particles.{field} in {definition_path}")
    if particles["birth_rate_maximum"] <= 0.0 or particles["birth_rate_maximum"] < particles["birth_rate_idle"]:
        raise AssetLoadError(f"visual.particles.birth_rate_maximum ist kleiner als birth_rate_idle in {definition_path}")

    layers = visual["layers"]
    if not isinstance(layers, dict) or set(layers) != {"core", "shell"}:
        raise AssetLoadError(f"Ungültige visual.layers-Definition in {definition_path}")
    for layer_name, layer in layers.items():
        context = f"{definition_path}: visual.layers.{layer_name}"
        if not isinstance(layer, dict) or set(layer) != {
            "color", "size_scale", "opacity", "birth_rate_scale", "velocity_scale"
        }:
            raise AssetLoadError(f"Ungültige Engine-Partikelschicht in {context}")
        _validate_color(layer["color"], f"{context}.color")
        for field, minimum, maximum in (
            ("size_scale", 0.1, 4.0),
            ("opacity", 0.0, 1.0),
            ("birth_rate_scale", 0.1, 2.0),
            ("velocity_scale", 0.1, 2.0),
        ):
            if not _is_finite_number(layer[field]) or not minimum <= layer[field] <= maximum:
                raise AssetLoadError(f"Ungültiger Wert in {context}.{field}")

    plume = visual.get("plume")
    if plume is not None:
        if not isinstance(plume, dict) or set(plume) != {
            "enabled", "shape", "length_meters", "width_meters", "core_width_scale", "fade_power"
        }:
            raise AssetLoadError(f"Ungültige visual.plume-Definition in {definition_path}")
        if not isinstance(plume["enabled"], bool):
            raise AssetLoadError(f"Ungültiger visual.plume.enabled in {definition_path}")
        if not isinstance(plume["shape"], str) or plume["shape"] not in {"plume", "orb"}:
            raise AssetLoadError(f"Ungültiges visual.plume.shape in {definition_path}")
        for field, minimum, maximum in (
            ("length_meters", 0.1, 20.0),
            ("width_meters", 0.05, 10.0),
            ("core_width_scale", 0.1, 0.8),
            ("fade_power", 0.2, 4.0),
        ):
            if not _is_finite_number(plume[field]) or not minimum <= plume[field] <= maximum:
                raise AssetLoadError(f"Ungültiger visual.plume.{field} in {definition_path}")

    return EngineEffectDefinition(
        id=effect_id,
        name=data["name"],
        definition_path=definition_path,
        visual=_freeze(visual),
    )

def _validate_ship_capacities(configs: dict[str, Any], definition_path: Path) -> None:
    capacities = configs.get("capacities")
    context = f"{definition_path}: configs.capacities"
    if not isinstance(capacities, dict) or set(capacities) != {
        "maximum_energy_units", "maximum_cargo_units"
    }:
        raise AssetLoadError(
            f"Ungültige Kapazitäten in {context}: maximum_energy_units und maximum_cargo_units erwartet"
        )
    for field, value in capacities.items():
        if not _is_finite_number(value) or value < 0:
            raise AssetLoadError(f"Ungültiger Wert in {context}.{field}: muss nichtnegativ und endlich sein")


def _validate_ship_recovery(configs: dict[str, Any], definition_path: Path) -> None:
    if "recovery" not in configs:
        return
    recovery = configs["recovery"]
    context = f"{definition_path}: configs.recovery"
    allowed = {"energy_regeneration_rate", "shield_regeneration_rate"}
    if not isinstance(recovery, dict) or set(recovery) - allowed:
        raise AssetLoadError(
            f"Ungültige Wiederherstellung in {context}: nur energy_regeneration_rate und shield_regeneration_rate erlaubt"
        )
    for field, value in recovery.items():
        if not _is_finite_number(value) or value < 0.0:
            raise AssetLoadError(
                f"Ungültiger Wert in {context}.{field}: muss nichtnegativ und endlich sein"
            )


def _validate_weapon_config(configs: dict[str, Any], definition_path: Path) -> None:
    context = f"{definition_path}: configs"
    missing = _REQUIRED_WEAPON_CONFIG_FIELDS - set(configs)
    unknown = set(configs) - _WEAPON_CONFIG_FIELDS
    if missing:
        raise AssetLoadError(f"Waffenfelder fehlen in {context}: {', '.join(sorted(missing))}")
    if unknown:
        raise AssetLoadError(f"Unbekannte Waffenfelder in {context}: {', '.join(sorted(unknown))}")

    effect_id = configs["effect_id"]
    if not isinstance(effect_id, str) or not _ID_PATTERN.fullmatch(effect_id):
        raise AssetLoadError(f"Ungültige effect_id in {context}: {effect_id!r}")

    level = configs["level"]
    if type(level) is not int or level < 1:
        raise AssetLoadError(f"Ungültiger Wert in {context}.level: positive Ganzzahl erwartet")

    for field in ("fire_rate", "shield_damage", "hull_damage", "projectile_speed", "range", "projectile_lifetime"):
        value = configs[field]
        if (
            not _is_finite_number(value)
            or value <= 0
        ):
            raise AssetLoadError(f"Ungültiger Wert in {context}.{field}: muss positiv und endlich sein")

    angle = configs["firing_cone_angle"]
    if (
        not _is_finite_number(angle)
        or not 0 <= angle <= 180
    ):
        raise AssetLoadError(f"Ungültiger Wert in {context}.firing_cone_angle: erwartet 0 bis 180 Grad")

    if "energy_per_shot" in configs:
        energy_per_shot = configs["energy_per_shot"]
        if (
            not _is_finite_number(energy_per_shot)
            or energy_per_shot < 0
        ):
            raise AssetLoadError(f"Ungültiger Wert in {context}.energy_per_shot: muss nichtnegativ und endlich sein")

    if "muzzle_offset" in configs:
        offset = configs["muzzle_offset"]
        if (
            not isinstance(offset, list)
            or len(offset) != 3
            or any(
                isinstance(component, bool)
                or not _is_finite_number(component)
                for component in offset
            )
        ):
            raise AssetLoadError(f"Ungültiger Wert in {context}.muzzle_offset: endlicher 3D-Vektor erwartet")


def _validate_engine_config(configs: dict[str, Any], definition_path: Path) -> None:
    context = f"{definition_path}: configs"
    if set(configs) != {"effect_id"}:
        raise AssetLoadError(f"Engine configs in {context} müssen genau effect_id enthalten")
    effect_id = configs["effect_id"]
    if not isinstance(effect_id, str) or not _ID_PATTERN.fullmatch(effect_id):
        raise AssetLoadError(f"Ungültige effect_id in {context}: {effect_id!r}")

def _validate_color(value: Any, context: str) -> None:
    if (
        not isinstance(value, list)
        or len(value) != 4
        or any(
            not _is_finite_number(component) or not 0.0 <= component <= 1.0
            for component in value
        )
    ):
        raise AssetLoadError(f"Ungültige Farbe in {context}: RGBA-Werte von 0 bis 1 erwartet")

def _validate_vector3(value: Any, context: str) -> None:
    if (
        not isinstance(value, list)
        or len(value) != 3
        or any(not _is_finite_number(component) for component in value)
    ):
        raise AssetLoadError(f"Ungültiger 3D-Vektor in {context}")


def _is_finite_number(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


@lru_cache(maxsize=512)
def _read_json_cached(path: str, modified_ns: int, size: int) -> Any:
    del modified_ns, size
    with Path(path).open("r", encoding="utf-8-sig") as source:
        return json.load(source, parse_constant=_reject_json_constant)


def _read_json(path: Path) -> Any:
    try:
        resolved = path.resolve()
        metadata = resolved.stat()
        return deepcopy(
            _read_json_cached(str(resolved), metadata.st_mtime_ns, metadata.st_size)
        )
    except (OSError, UnicodeError, ValueError) as error:
        raise AssetLoadError(f"Assetdefinition kann nicht gelesen werden ({path}): {error}") from error


def _resource_path(root: Path, value: Any, label: str, definition_path: Path) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise AssetLoadError(f"Ungültiger {label}-Pfad in {definition_path}: projekt-relativer Pfad erwartet")
    posix_path = PurePosixPath(value.replace("\\", "/"))
    if posix_path.is_absolute() or PureWindowsPath(value).is_absolute() or ".." in posix_path.parts:
        raise AssetLoadError(f"Ungültiger projekt-relativer {label}-Pfad in {definition_path}: {value!r}")
    resolved = (root / Path(*posix_path.parts)).resolve()
    if not resolved.is_relative_to(root):
        raise AssetLoadError(f"{label}-Pfad verlässt das Projektverzeichnis in {definition_path}: {value!r}")
    if not resolved.is_file():
        raise AssetLoadError(f"{label} fehlt laut Assetdefinition {definition_path}: {resolved}")
    return resolved


def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    return value


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"Nicht standardkonstanter JSON-Wert {value}")
