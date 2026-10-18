"""Load and validate immutable, project-relative game asset definitions."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from types import MappingProxyType
from typing import Any

from game.scales import default_highway_gate_straight_length, minimum_highway_passage_radius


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
class AsteroidDefinition:
    id: str
    name: str
    definition_path: Path
    model_path: Path
    textures: Mapping[str, Path]
    materials: Mapping[str, Path]
    configs: Mapping[str, Any]


@dataclass(frozen=True)
class MapAsteroidInstance:
    instance_id: str
    asset_id: str
    position: tuple[float, float, float]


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


@dataclass(frozen=True)
class MapDefinition:
    id: str
    name: str
    faction_id: str | None
    visible_by_default: bool
    galaxy_position: tuple[int, int, int]
    fields: tuple[str, ...]
    stargates: tuple[str, ...]
    stations: tuple[str, ...]
    highways: tuple[str, ...]
    definition_path: Path
    skybox_path: Path | None
    asteroids: tuple[MapAsteroidInstance, ...] = ()
    highway_instances: tuple[MapHighwayInstance, ...] = ()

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


def load_map_definition(project_root: str | Path, map_id: str) -> MapDefinition:
    """Load a versioned map and resolve its optional skybox and asteroid instances."""
    root = Path(project_root).expanduser().resolve()
    if not isinstance(map_id, str) or not _ID_PATTERN.fullmatch(map_id):
        raise AssetLoadError(f"Ungültige Map-ID: {map_id!r}")

    definition_path = root / "assets" / "sols" / map_id / "map.json"
    if not definition_path.is_file():
        raise AssetLoadError(f"Map '{map_id}' nicht gefunden: {definition_path}")
    data = _read_json(definition_path)
    common_required_fields = {
        "id", "name", "asset_type", "schema_version", "faction_id",
        "visible_by_default", "galaxy_position", "fields", "stargates",
        "stations", "highways",
    }
    if not isinstance(data, dict):
        raise AssetLoadError(f"Ungültige Map-Definition in {definition_path}: JSON-Objekt erwartet")
    schema_version = data.get("schema_version")
    if type(schema_version) is not int or schema_version not in {1, 2, 3}:
        raise AssetLoadError(f"Nicht unterstützte schema_version in {definition_path}: {schema_version!r}")
    required_fields = common_required_fields | ({"asteroids"} if schema_version >= 2 else set())
    allowed_fields = required_fields | {"skybox"}
    if not required_fields <= set(data) or set(data) - allowed_fields:
        raise AssetLoadError(f"Ungültige Map-Definition in {definition_path}: unerwartete oder fehlende Felder")
    if data["id"] != map_id:
        raise AssetLoadError(f"Map-ID in {definition_path} ist {data['id']!r}, erwartet {map_id!r}")
    if data["asset_type"] != "map":
        raise AssetLoadError(f"Ungültiger asset_type in {definition_path}: 'map' erwartet")
    if not isinstance(data["name"], str) or not data["name"].strip():
        raise AssetLoadError(f"Ungültiger Anzeigename in {definition_path}")
    faction_id = data["faction_id"]
    if faction_id is not None and (
        not isinstance(faction_id, str) or not _ID_PATTERN.fullmatch(faction_id)
    ):
        raise AssetLoadError(f"Ungültige faction_id in {definition_path}")
    if not isinstance(data["visible_by_default"], bool):
        raise AssetLoadError(f"Ungültiges visible_by_default in {definition_path}: Boolean erwartet")

    galaxy_position = data["galaxy_position"]
    if (
        not isinstance(galaxy_position, dict)
        or set(galaxy_position) not in ({"x", "y"}, {"x", "y", "z"})
        or any(type(galaxy_position[axis]) is not int for axis in ("x", "y"))
        or ("z" in galaxy_position and type(galaxy_position["z"]) is not int)
    ):
        raise AssetLoadError(
            f"Ungültige galaxy_position in {definition_path}: ganzzahlige x/y/z-Werte erwartet"
        )

    contents: dict[str, tuple[str, ...]] = {}
    for content_field in ("fields", "stargates", "stations"):
        values = data[content_field]
        if not isinstance(values, list) or any(
            not isinstance(value, str) or not _ID_PATTERN.fullmatch(value)
            for value in values
        ):
            raise AssetLoadError(f"Ungültige {content_field} in {definition_path}: Liste von Asset-IDs erwartet")
        contents[content_field] = tuple(values)

    if schema_version < 3:
        values = data["highways"]
        if not isinstance(values, list) or any(
            not isinstance(value, str) or not _ID_PATTERN.fullmatch(value) for value in values
        ):
            raise AssetLoadError(f"Ungültige highways in {definition_path}: Liste von Asset-IDs erwartet")
        contents["highways"] = tuple(values)
        highway_instances = ()
    else:
        highway_instances = _load_map_highways(root, data["highways"], definition_path)
        contents["highways"] = ()

    asteroids = (
        _load_map_asteroids(root, data["asteroids"], definition_path)
        if schema_version >= 2
        else ()
    )
    highway_target_ids = [
        gate.instance_id
        for highway in highway_instances
        for gate in highway.gates
    ]
    target_ids = (
        [item.instance_id for item in asteroids]
        + [highway.instance_id for highway in highway_instances]
        + highway_target_ids
    )
    if len(target_ids) != len(set(target_ids)):
        raise AssetLoadError(f"Doppelte map-lokale Instanz-ID in {definition_path}")
    skybox_path = (
        _resource_path(root, data["skybox"], "Skybox", definition_path)
        if "skybox" in data
        else None
    )
    return MapDefinition(
        id=map_id,
        name=data["name"],
        faction_id=faction_id,
        visible_by_default=data["visible_by_default"],
        galaxy_position=(galaxy_position["x"], galaxy_position["y"], galaxy_position.get("z", 0)),
        fields=contents["fields"],
        stargates=contents["stargates"],
        stations=contents["stations"],
        highways=contents["highways"],
        definition_path=definition_path,
        skybox_path=skybox_path,
        asteroids=asteroids,
        highway_instances=highway_instances,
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


def _load_map_highways(root: Path, values: Any, definition_path: Path) -> tuple[MapHighwayInstance, ...]:
    if not isinstance(values, list):
        raise AssetLoadError(f"Ungültige highways in {definition_path}: Instanzliste erwartet")
    instances = []
    seen_ids: set[str] = set()
    loaded_assets: set[str] = set()
    for highway_index, value in enumerate(values):
        context = f"{definition_path}: highways[{highway_index}]"
        required = {"instance_id", "gate_asset_id", "max_speed", "acceleration", "gates"}
        optional = {"gate_straight_length", "curve_strength", "additional_arcs"}
        if (not isinstance(value, dict) or not required <= set(value)
            or set(value) - required - optional):
            raise AssetLoadError(f"Ungültige Highway-Instanz in {context}")
        instance_id = value["instance_id"]
        asset_id = value["gate_asset_id"]
        if not isinstance(instance_id, str) or not _ID_PATTERN.fullmatch(instance_id) or instance_id in seen_ids:
            raise AssetLoadError(f"Ungültige oder doppelte Highway-instance_id in {context}")
        if not isinstance(asset_id, str) or not _ID_PATTERN.fullmatch(asset_id):
            raise AssetLoadError(f"Ungültige gate_asset_id in {context}")
        for field in ("max_speed", "acceleration"):
            if not _is_finite_number(value[field]) or value[field] <= 0.0:
                raise AssetLoadError(f"Ungültiger positiver Wert {field} in {context}")
        gate_straight_length = value.get("gate_straight_length", default_highway_gate_straight_length())
        curve_strength = value.get("curve_strength", 1.0)
        additional_arcs = value.get("additional_arcs", 0)
        if not _is_finite_number(gate_straight_length) or gate_straight_length <= 0.0:
            raise AssetLoadError(f"Ungültiger positiver Wert gate_straight_length in {context}")
        if not _is_finite_number(curve_strength) or curve_strength <= 0.0:
            raise AssetLoadError(f"Ungültiger positiver Wert curve_strength in {context}")
        if type(additional_arcs) is not int or additional_arcs < 0:
            raise AssetLoadError(f"Ungültiger nichtnegativer Ganzzahlwert additional_arcs in {context}")
        raw_gates = value["gates"]
        if not isinstance(raw_gates, list) or len(raw_gates) < 2:
            raise AssetLoadError(f"Highway benötigt mindestens zwei Gates in {context}")
        gates = []
        previous_position = None
        for gate_index, gate in enumerate(raw_gates):
            gate_context = f"{context}: gates[{gate_index}]"
            if not isinstance(gate, dict) or set(gate) != {"position", "rotation_degrees"}:
                raise AssetLoadError(f"Ungültige Gate-Instanz in {gate_context}")
            position = gate["position"]
            rotation = gate["rotation_degrees"]
            if not isinstance(position, dict) or set(position) != {"x", "y", "z"} or any(
                not _is_finite_number(position[axis]) for axis in ("x", "y", "z")
            ):
                raise AssetLoadError(f"Ungültige Gate-Position in {gate_context}")
            if not isinstance(rotation, dict) or set(rotation) != {"heading", "pitch", "roll"} or any(
                not _is_finite_number(rotation[axis]) for axis in ("heading", "pitch", "roll")
            ):
                raise AssetLoadError(f"Ungültige Gate-Rotation in {gate_context}")
            point = (position["x"], position["y"], position["z"])
            if previous_position is not None and point == previous_position:
                raise AssetLoadError(f"Aufeinanderfolgende Gate-Zentren müssen verschieden sein in {gate_context}")
            previous_position = point
            gates.append(MapHighwayGateInstance(
                f"{instance_id}_gate_{gate_index + 1:03d}", point,
                (rotation["heading"], rotation["pitch"], rotation["roll"]),
            ))
        if asset_id not in loaded_assets:
            load_highway_gate_definition(root, asset_id)
            loaded_assets.add(asset_id)
        seen_ids.add(instance_id)
        instances.append(MapHighwayInstance(
            instance_id, asset_id, value["max_speed"], value["acceleration"], tuple(gates),
            gate_straight_length, curve_strength, additional_arcs,
        ))
    return tuple(instances)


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


def load_asteroid_definition(project_root: str | Path, asteroid_id: str) -> AsteroidDefinition:
    """Load one immutable asteroid definition and validate its resources and target profile."""
    root = Path(project_root).expanduser().resolve()
    if not isinstance(asteroid_id, str) or not _ID_PATTERN.fullmatch(asteroid_id):
        raise AssetLoadError(f"Ungültige Asteroiden-ID: {asteroid_id!r}")

    definition_path = root / "assets" / "asteroids" / asteroid_id / "asteroid.json"
    if not definition_path.is_file():
        raise AssetLoadError(f"Asteroiden-Asset '{asteroid_id}' nicht gefunden: {definition_path}")
    data = _read_json(definition_path)
    if not isinstance(data, dict):
        raise AssetLoadError(f"Ungültige Asteroiden-Definition in {definition_path}: JSON-Objekt erwartet")
    if set(data) != _COMMON_FIELDS:
        raise AssetLoadError(f"Ungültige Asteroiden-Definition in {definition_path}: unerwartete oder fehlende Felder")
    if data["id"] != asteroid_id:
        raise AssetLoadError(f"Asteroiden-ID in {definition_path} ist {data['id']!r}, erwartet {asteroid_id!r}")
    if data["asset_type"] != "asteroid":
        raise AssetLoadError(f"Ungültiger asset_type in {definition_path}: 'asteroid' erwartet")
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise AssetLoadError(f"Nicht unterstützte schema_version in {definition_path}: {data['schema_version']!r}")
    if not isinstance(data["name"], str) or not data["name"].strip():
        raise AssetLoadError(f"Ungültiger Anzeigename in {definition_path}")

    model_path = _resource_path(root, data["model"], "Modell", definition_path)
    textures = _load_resource_map(root, data["textures"], "Textur", definition_path)
    materials = _load_resource_map(root, data["materials"], "Material", definition_path)
    configs = data["configs"]
    if (
        not isinstance(configs, dict)
        or not {"collision_radius", "damage"} <= set(configs)
        or set(configs) - {"collision_radius", "damage", "maximum_energy_units"}
    ):
        raise AssetLoadError(
            f"Ungültige configs in {definition_path}: collision_radius, damage und optional maximum_energy_units erwartet"
        )
    collision_radius = configs["collision_radius"]
    if not _is_finite_number(collision_radius) or collision_radius <= 0.0:
        raise AssetLoadError(
            f"Ungültiger configs.collision_radius in {definition_path}: positiver Meterwert erwartet"
        )
    damage = configs["damage"]
    if not isinstance(damage, dict) or set(damage) != {"maximum_shield", "maximum_hull"}:
        raise AssetLoadError(
            f"Ungültige configs.damage in {definition_path}: maximum_shield und maximum_hull erwartet"
        )
    if not _is_finite_number(damage["maximum_shield"]) or damage["maximum_shield"] != 0:
        raise AssetLoadError(f"Ungültige configs.damage.maximum_shield in {definition_path}: 0 erwartet")
    if not _is_finite_number(damage["maximum_hull"]) or damage["maximum_hull"] <= 0.0:
        raise AssetLoadError(
            f"Ungültige configs.damage.maximum_hull in {definition_path}: positiver endlicher Wert erwartet"
        )
    if "maximum_energy_units" in configs and (
        not _is_finite_number(configs["maximum_energy_units"])
        or configs["maximum_energy_units"] < 0.0
    ):
        raise AssetLoadError(
            f"Ungültige configs.maximum_energy_units in {definition_path}: muss nichtnegativ und endlich sein"
        )

    return AsteroidDefinition(
        id=asteroid_id,
        name=data["name"],
        definition_path=definition_path,
        model_path=model_path,
        textures=MappingProxyType(textures),
        materials=MappingProxyType(materials),
        configs=_freeze(configs),
    )


def _load_map_asteroids(
    root: Path,
    values: Any,
    definition_path: Path,
) -> tuple[MapAsteroidInstance, ...]:
    if not isinstance(values, list):
        raise AssetLoadError(f"Ungültige asteroids in {definition_path}: Instanzliste erwartet")
    instances: list[MapAsteroidInstance] = []
    seen_instance_ids: set[str] = set()
    loaded_assets: set[str] = set()
    for index, value in enumerate(values):
        context = f"{definition_path}: asteroids[{index}]"
        if not isinstance(value, dict) or set(value) != {"instance_id", "asset_id", "position"}:
            raise AssetLoadError(
                f"Ungültige Asteroiden-Instanz in {context}: instance_id, asset_id und position erwartet"
            )
        instance_id = value["instance_id"]
        if not isinstance(instance_id, str) or not _ID_PATTERN.fullmatch(instance_id):
            raise AssetLoadError(f"Ungültige instance_id in {context}: {instance_id!r}")
        if instance_id in seen_instance_ids:
            raise AssetLoadError(f"Doppelte Asteroiden-instance_id '{instance_id}' in {definition_path}")
        asset_id = value["asset_id"]
        if not isinstance(asset_id, str) or not _ID_PATTERN.fullmatch(asset_id):
            raise AssetLoadError(f"Ungültige asset_id in {context}: {asset_id!r}")
        position = value["position"]
        if (
            not isinstance(position, dict)
            or set(position) != {"x", "y", "z"}
            or any(not _is_finite_number(position[axis]) for axis in ("x", "y", "z"))
        ):
            raise AssetLoadError(f"Ungültige Asteroidenposition in {context}: endliche x/y/z-Meterwerte erwartet")
        if asset_id not in loaded_assets:
            load_asteroid_definition(root, asset_id)
            loaded_assets.add(asset_id)
        seen_instance_ids.add(instance_id)
        instances.append(
            MapAsteroidInstance(
                instance_id=instance_id,
                asset_id=asset_id,
                position=(position["x"], position["y"], position["z"]),
            )
        )
    return tuple(instances)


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


def _read_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8-sig") as source:
            return json.load(source, parse_constant=_reject_json_constant)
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
