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
    anchors_path: Path | None = None
    modules: tuple[ModuleAssignment, ...] = ()
    module_type: str | None = None
    mount_metadata_path: Path | None = None


_ID_PATTERN = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*\Z")
_COMMON_FIELDS = {
    "id", "name", "asset_type", "schema_version", "model", "textures", "materials", "configs"
}
_ASSET_FIELDS = {
    "ship": _COMMON_FIELDS | {"anchors", "modules"},
    "module": _COMMON_FIELDS | {"module_type", "mount_metadata"},
}
_WEAPON_MODULE_TYPES = {"weapon_forward", "weapon_launcher", "weapon_turret"}
_WEAPON_CONFIG_FIELDS = {
    "effect", "fire_rate", "damage", "damage_type", "projectile_speed",
    "range", "projectile_lifetime", "firing_cone_angle", "energy_cost",
    "muzzle_offset",
}
_REQUIRED_WEAPON_CONFIG_FIELDS = _WEAPON_CONFIG_FIELDS - {"energy_cost", "muzzle_offset"}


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
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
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
            schema_version=1,
            definition_path=definition_path,
            model_path=model_path,
            textures=MappingProxyType(textures),
            materials=MappingProxyType(materials),
            configs=_freeze(configs),
            anchors_path=anchors_path,
            modules=tuple(assignments),
        )

    module_type = data["module_type"]
    if not isinstance(module_type, str) or not module_type.strip():
        raise AssetLoadError(f"Ungültiger module_type in {definition_path}")
    if module_type in _WEAPON_MODULE_TYPES:
        _validate_weapon_config(configs, definition_path)
    mount_metadata_path = _resource_path(
        root, data["mount_metadata"], "Montage-Metadaten", definition_path
    )
    return AssetDefinition(
        id=asset_id,
        name=data["name"],
        asset_type=found_type,
        schema_version=1,
        definition_path=definition_path,
        model_path=model_path,
        textures=MappingProxyType(textures),
        materials=MappingProxyType(materials),
        configs=_freeze(configs),
        module_type=module_type,
        mount_metadata_path=mount_metadata_path,
    )


def _validate_weapon_config(configs: dict[str, Any], definition_path: Path) -> None:
    context = f"{definition_path}: configs"
    missing = _REQUIRED_WEAPON_CONFIG_FIELDS - set(configs)
    unknown = set(configs) - _WEAPON_CONFIG_FIELDS
    if missing:
        raise AssetLoadError(f"Waffenfelder fehlen in {context}: {', '.join(sorted(missing))}")
    if unknown:
        raise AssetLoadError(f"Unbekannte Waffenfelder in {context}: {', '.join(sorted(unknown))}")

    effect = configs["effect"]
    if not isinstance(effect, dict) or set(effect) - {"type", "visual", "impact"}:
        raise AssetLoadError(f"Ungültige effect-Definition in {context}")
    if effect.get("type") != "energy_projectile":
        raise AssetLoadError(f"Nicht unterstützter effect.type in {context}: {effect.get('type')!r}")
    for reference in ("visual", "impact"):
        if reference in effect and (
            not isinstance(effect[reference], str) or not effect[reference].strip()
        ):
            raise AssetLoadError(f"Ungültige effect.{reference}-Referenz in {context}")

    if not isinstance(configs["damage_type"], str) or not configs["damage_type"].strip():
        raise AssetLoadError(f"Ungültiger Wert in {context}.damage_type: nichtleerer Text erwartet")

    for field in ("fire_rate", "damage", "projectile_speed", "range", "projectile_lifetime"):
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

    if "energy_cost" in configs:
        energy_cost = configs["energy_cost"]
        if (
            not _is_finite_number(energy_cost)
            or energy_cost < 0
        ):
            raise AssetLoadError(f"Ungültiger Wert in {context}.energy_cost: muss nichtnegativ und endlich sein")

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
