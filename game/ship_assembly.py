"""Validated, renderer-independent assembly data for the Interceptor-Mk1."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from game.asset_loader import (
    load_asset_definition,
    load_emitter_effect_definition,
)

Vector3 = tuple[float, float, float]
Bounds3 = tuple[Vector3, Vector3]

_CLASS_SIZES = {"S": 0.5, "M": 0.8, "L": 1.2}
_EXPECTED_MOUNTS = {
    "weapon_forward": ("XZ", (0.0, -1.0, 0.0)),
    "weapon_launcher": ("XZ", (0.0, -1.0, 0.0)),
    "engine": ("XZ", (0.0, 1.0, 0.0)),
    "weapon_turret": ("XY", (0.0, 0.0, -1.0)),
}
_TOLERANCE = 1e-4


class AssemblyError(ValueError):
    """Raised when ship or module metadata cannot produce a valid assembly."""


@dataclass(frozen=True)
class ModulePose:
    """Anchor pose in ship-model coordinates, copied from anchor metadata."""

    position: Vector3
    forward: Vector3
    up: Vector3


@dataclass(frozen=True)
class MountedModule:
    """One validated module resource and the metadata needed to orient it."""

    anchor_id: str
    module_id: str
    model_path: Path
    texture_path: Path
    pose: ModulePose
    pivot: Vector3
    module_forward: Vector3
    module_up: Vector3
    module_type: str
    weapon_config: Mapping[str, Any] | None
    engine_effect: Mapping[str, Any] | None
    engine_config: Mapping[str, Any] | None
    engine_nozzle_offset: Vector3 | None
    sounds: Mapping[str, Path]


@dataclass(frozen=True)
class ShipFlightProfile:
    """Validated per-ship speed, acceleration, inertia, and strafe settings."""

    maximum_normal_speed: float
    maximum_travel_speed: float
    normal_acceleration: float
    travel_acceleration: float
    normal_deceleration: float
    travel_deceleration: float
    emergency_stop_seconds: float
    maximum_strafe_speed: float
    strafe_acceleration: float
    strafe_damping: float


@dataclass(frozen=True)
class ShipDamageProfile:
    maximum_shield: float
    maximum_hull: float


@dataclass(frozen=True)
class ShipCapacityProfile:
    maximum_energy_units: float
    maximum_cargo_units: float


@dataclass(frozen=True)
class ShipRecoveryProfile:
    energy_regeneration_rate: float | None
    shield_regeneration_rate: float | None


@dataclass(frozen=True)
class ShipAssembly:
    """Immutable description of the hull and its ordered mounted modules."""

    ship_id: str
    ship_name: str
    ship_model_path: Path
    ship_texture_path: Path
    flight_profile: ShipFlightProfile
    damage_profile: ShipDamageProfile
    capacity_profile: ShipCapacityProfile
    recovery_profile: ShipRecoveryProfile
    modules: tuple[MountedModule, ...]


def resolve_interceptor_assembly(project_root: str | Path) -> ShipAssembly:
    """Load and validate the required Interceptor-Mk1 assembly under project_root."""
    return resolve_ship_assembly(project_root, "interceptor_mk1")


def resolve_ship_assembly(project_root: str | Path, ship_asset_id: str) -> ShipAssembly:
    """Resolve one ship's game asset definition into validated mount data."""
    root = Path(project_root).expanduser().resolve()
    ship_asset = load_asset_definition(root, ship_asset_id, "ship")
    profile_path = ship_asset.definition_path
    ship_path = ship_asset.model_path
    anchors_path = ship_asset.anchors_path
    assert anchors_path is not None
    texture_path = ship_asset.textures["diffuse"]
    flight_profile = _validate_flight_profile(ship_asset.configs.get("flight"), profile_path)
    damage_profile = _validate_damage_profile(ship_asset.configs.get("damage"), profile_path)
    capacities = ship_asset.configs["capacities"]
    capacity_profile = ShipCapacityProfile(
        maximum_energy_units=float(capacities["maximum_energy_units"]),
        maximum_cargo_units=float(capacities["maximum_cargo_units"]),
    )
    recovery_profile = _validate_recovery_profile(
        ship_asset.configs.get("recovery"), profile_path
    )
    anchor_data = _read_json(anchors_path, "Ankerdefinition")
    anchors = _validate_anchor_document(anchor_data, anchors_path)
    anchor_by_id: dict[str, dict[str, Any]] = {}
    for anchor in anchors:
        anchor_id = anchor["name"]
        if anchor_id in anchor_by_id:
            raise AssemblyError(f"Doppelte Anchor-ID '{anchor_id}' in {anchors_path}")
        anchor_by_id[anchor_id] = anchor

    required_ids = {assignment.anchor_id for assignment in ship_asset.modules}
    actual_ids = set(anchor_by_id)
    missing_ids = sorted(required_ids - actual_ids)
    unexpected_ids = sorted(actual_ids - required_ids)
    if missing_ids or unexpected_ids:
        details = []
        if missing_ids:
            details.append(f"fehlend: {', '.join(missing_ids)}")
        if unexpected_ids:
            details.append(f"unerwartet: {', '.join(unexpected_ids)}")
        raise AssemblyError(f"Ankerbestand in {anchors_path} weicht vom Loadout ab ({'; '.join(details)})")

    mounted: list[MountedModule] = []
    for assignment in ship_asset.modules:
        anchor_id = assignment.anchor_id
        anchor = anchor_by_id[anchor_id]
        module_asset = load_asset_definition(root, assignment.module_id, "module")
        metadata_path = module_asset.mount_metadata_path
        assert metadata_path is not None
        metadata = _read_json(metadata_path, f"Modul '{module_asset.name}'")
        module = _validate_module_document(metadata, metadata_path, module_asset.name)
        if module["type"] != module_asset.module_type:
            raise AssemblyError(
                f"module_type in {module_asset.definition_path} stimmt nicht mit {metadata_path} überein"
            )
        _validate_compatibility(anchor, module, anchor_id, metadata_path)

        weapon_config: Mapping[str, Any] | None = None
        engine_effect: Mapping[str, Any] | None = None
        engine_config: Mapping[str, Any] | None = None
        engine_nozzle_offset: Vector3 | None = None
        if module_asset.module_type in {"weapon_forward", "weapon_launcher", "weapon_turret"}:
            effect = load_emitter_effect_definition(root, module_asset.configs["effect_id"])
            resolved_config = dict(module_asset.configs)
            resolved_config["effect"] = {
                "id": effect.id,
                "type": "vfx-wpn-shooting",
                "visual": effect.visual,
            }
            weapon_config = resolved_config
        elif module_asset.module_type == "engine":
            effect = load_emitter_effect_definition(root, module_asset.configs["effect_id"])
            engine_effect = effect.visual
            engine_config = module_asset.configs
            engine_nozzle_offset = (0.0, module["envelope"][0][1], 0.0)

        mounted.append(
            MountedModule(
                anchor_id=anchor_id,
                module_id=module_asset.id,
                model_path=module_asset.model_path,
                texture_path=module_asset.textures["diffuse"],
                pose=ModulePose(
                    position=_vector3(anchor["position"], f"Anker '{anchor_id}' position"),
                    forward=_vector3(anchor["forward"], f"Anker '{anchor_id}' forward"),
                    up=_vector3(anchor["up"], f"Anker '{anchor_id}' up"),
                ),
                pivot=module["pivot"],
                module_forward=module["forward"],
                module_up=module["up"],
                module_type=module_asset.module_type or "",
                weapon_config=weapon_config,
                engine_effect=engine_effect,
                engine_config=engine_config,
                engine_nozzle_offset=engine_nozzle_offset,
                sounds=module_asset.sounds,
            )
        )

    return ShipAssembly(
        ship_id=ship_asset.id,
        ship_name=ship_asset.name,
        ship_model_path=ship_path,
        ship_texture_path=texture_path,
        flight_profile=flight_profile,
        damage_profile=damage_profile,
        capacity_profile=capacity_profile,
        recovery_profile=recovery_profile,
        modules=tuple(mounted),
    )


def _validate_damage_profile(value: Any, profile_path: Path) -> ShipDamageProfile:
    damage = _mapping(value, f"{profile_path}: damage")
    if set(damage) != {"maximum_shield", "maximum_hull"}:
        raise AssemblyError(
            f"Ungültiges Schadensprofil in {profile_path}: maximum_shield und maximum_hull erwartet"
        )

    def finite_number(name: str) -> float:
        number = damage[name]
        try:
            numeric_value = float(number)
        except (OverflowError, TypeError, ValueError):
            numeric_value = math.nan
        if isinstance(number, bool) or not isinstance(number, (int, float)) or not math.isfinite(numeric_value):
            raise AssemblyError(
                f"Ungültiger Wert in {profile_path}: damage.{name} muss endlich und numerisch sein"
            )
        return numeric_value

    maximum_shield = finite_number("maximum_shield")
    maximum_hull = finite_number("maximum_hull")
    if maximum_shield < 0.0 or maximum_hull <= 0.0:
        raise AssemblyError(
            f"Ungültiges Schadensprofil in {profile_path}: Schild >= 0 und Hülle > 0 erforderlich"
        )
    return ShipDamageProfile(maximum_shield, maximum_hull)


def _validate_recovery_profile(value: Any, profile_path: Path) -> ShipRecoveryProfile:
    if value is None:
        return ShipRecoveryProfile(None, None)
    recovery = _mapping(value, f"{profile_path}: recovery")
    allowed_fields = {"energy_regeneration_rate", "shield_regeneration_rate"}
    if set(recovery) - allowed_fields:
        raise AssemblyError(f"Ungültige Wiederherstellungskonfiguration in {profile_path}")

    def optional_rate(name: str) -> float | None:
        if name not in recovery:
            return None
        rate = recovery[name]
        if (
            isinstance(rate, bool)
            or not isinstance(rate, (int, float))
            or not math.isfinite(float(rate))
            or rate < 0.0
        ):
            raise AssemblyError(
                f"Ungültiger Wert in {profile_path}: recovery.{name} muss nichtnegativ und endlich sein"
            )
        return float(rate)

    return ShipRecoveryProfile(
        energy_regeneration_rate=optional_rate("energy_regeneration_rate"),
        shield_regeneration_rate=optional_rate("shield_regeneration_rate"),
    )


def _validate_flight_profile(value: Any, profile_path: Path) -> ShipFlightProfile:
    flight = _mapping(value, f"{profile_path}: flight")
    allowed_fields = {
        "maximum_normal_speed_mps", "maximum_travel_speed_mps",
        "normal_acceleration_mps2", "travel_acceleration_mps2",
        "normal_deceleration_mps2", "travel_deceleration_mps2",
        "emergency_stop_seconds", "maximum_strafe_speed_mps",
        "strafe_acceleration_mps2", "strafe_damping",
    }
    unknown_fields = set(flight) - allowed_fields
    if unknown_fields:
        raise AssemblyError(
            f"Unbekannte Flugkonfiguration in {profile_path}: {', '.join(sorted(unknown_fields))}"
        )

    def positive(name: str) -> float:
        number = flight.get(name)
        if (
            isinstance(number, bool)
            or not isinstance(number, (int, float))
            or not math.isfinite(float(number))
            or number <= 0
        ):
            raise AssemblyError(
                f"Ungültiger Wert in {profile_path}: flight.{name} muss positiv und endlich sein"
            )
        return float(number)

    def nonnegative(name: str) -> float:
        number = flight.get(name)
        if (
            isinstance(number, bool)
            or not isinstance(number, (int, float))
            or not math.isfinite(float(number))
            or number < 0
        ):
            raise AssemblyError(
                f"Ungültiger Wert in {profile_path}: flight.{name} muss nichtnegativ und endlich sein"
            )
        return float(number)

    maximum_normal_speed = positive("maximum_normal_speed_mps")
    maximum_travel_speed = positive("maximum_travel_speed_mps")
    if maximum_travel_speed < maximum_normal_speed:
        raise AssemblyError(
            f"Ungültiges Schiffsprofil in {profile_path}: Reisegeschwindigkeit liegt unter Normaltempo"
        )
    strafe_damping = flight.get("strafe_damping")
    if (
        isinstance(strafe_damping, bool)
        or not isinstance(strafe_damping, (int, float))
        or not math.isfinite(float(strafe_damping))
        or not 0.0 <= strafe_damping <= 1.0
    ):
        raise AssemblyError(
            f"Ungültiger Wert in {profile_path}: flight.strafe_damping muss zwischen 0 und 1 liegen"
        )
    return ShipFlightProfile(
        maximum_normal_speed=maximum_normal_speed,
        maximum_travel_speed=maximum_travel_speed,
        normal_acceleration=positive("normal_acceleration_mps2"),
        travel_acceleration=positive("travel_acceleration_mps2"),
        normal_deceleration=positive("normal_deceleration_mps2"),
        travel_deceleration=positive("travel_deceleration_mps2"),
        emergency_stop_seconds=positive("emergency_stop_seconds"),
        maximum_strafe_speed=positive("maximum_strafe_speed_mps"),
        strafe_acceleration=positive("strafe_acceleration_mps2"),
        strafe_damping=float(strafe_damping),
    )


def _read_json(path: Path, resource_label: str) -> Any:
    try:
        with path.open("r", encoding="utf-8-sig") as metadata_file:
            return json.load(metadata_file)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise AssemblyError(f"{resource_label} kann nicht gelesen werden ({path}): {error}") from error


def _mapping(value: Any, context: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise AssemblyError(f"Ungültiges Schema in {context}: Objekt erwartet")
    return value


def _vector3(value: Any, context: str) -> Vector3:
    if not isinstance(value, list) or len(value) != 3:
        raise AssemblyError(f"Ungültiger 3D-Vektor in {context}: drei Zahlen erwartet")
    if any(isinstance(component, bool) or not isinstance(component, (int, float)) for component in value):
        raise AssemblyError(f"Ungültiger 3D-Vektor in {context}: nur Zahlen erlaubt")
    vector = tuple(float(component) for component in value)
    if not all(math.isfinite(component) for component in vector):
        raise AssemblyError(f"Ungültiger 3D-Vektor in {context}: Werte müssen endlich sein")
    return vector  # type: ignore[return-value]


def _bounds3(value: Any, context: str) -> Bounds3:
    bounds = _mapping(value, context)
    minimum = _vector3(bounds.get("min"), f"{context}.min")
    maximum = _vector3(bounds.get("max"), f"{context}.max")
    if any(low > high for low, high in zip(minimum, maximum)):
        raise AssemblyError(f"Ungültige Grenzen in {context}: min liegt über max")
    return minimum, maximum


def _validate_anchor_document(data: Any, path: Path) -> list[dict[str, Any]]:
    document = _mapping(data, str(path))
    if document.get("schema") != "modelweaver.anchors.v1":
        raise AssemblyError(f"Nicht unterstütztes Ankerschema in {path}: {document.get('schema')!r}")
    if document.get("units") != "m" or document.get("forward") != "+Y":
        raise AssemblyError(f"Ankerdefinition {path} muss units='m' und forward='+Y' angeben")
    anchors = document.get("anchors")
    if not isinstance(anchors, list) or not anchors:
        raise AssemblyError(f"Ungültiges Schema in {path}: nichtleere anchors-Liste erwartet")

    for index, raw_anchor in enumerate(anchors):
        context = f"{path}: anchors[{index}]"
        anchor = _mapping(raw_anchor, context)
        for field in ("name", "type", "class"):
            if not isinstance(anchor.get(field), str) or not anchor[field]:
                raise AssemblyError(f"Ungültiges Schema in {context}: '{field}' muss Text sein")
        anchor_id = anchor["name"]
        _vector3(anchor.get("position"), f"Anker '{anchor_id}' position")
        forward = _vector3(anchor.get("forward"), f"Anker '{anchor_id}' forward")
        up = _vector3(anchor.get("up"), f"Anker '{anchor_id}' up")
        _validate_orientation(forward, up, f"Anker '{anchor_id}'")
        _bounds3(anchor.get("clearance"), f"Anker '{anchor_id}' clearance")
    return anchors


def _validate_module_document(data: Any, path: Path, expected_name: str) -> dict[str, Any]:
    module = _mapping(data, str(path))
    if module.get("schema") != "modelweaver.module.v1":
        raise AssemblyError(f"Nicht unterstütztes Modulschema in {path}: {module.get('schema')!r}")
    if module.get("name") != expected_name:
        raise AssemblyError(
            f"Modulname in {path} ist {module.get('name')!r}, erwartet wird {expected_name!r}"
        )
    for field in ("type", "class"):
        if not isinstance(module.get(field), str) or not module[field]:
            raise AssemblyError(f"Ungültiges Schema in {path}: '{field}' muss Text sein")

    module["pivot"] = _vector3(module.get("pivot"), f"Modul '{expected_name}' pivot")
    module["forward"] = _vector3(module.get("forward"), f"Modul '{expected_name}' forward")
    module["up"] = _vector3(module.get("up"), f"Modul '{expected_name}' up")
    _validate_orientation(module["forward"], module["up"], f"Modul '{expected_name}'")
    module["envelope"] = _bounds3(module.get("envelope"), f"Modul '{expected_name}' envelope")

    mount_face = _mapping(module.get("mount_face"), f"Modul '{expected_name}' mount_face")
    if not isinstance(mount_face.get("plane"), str):
        raise AssemblyError(f"Ungültiges mount_face in {path}: 'plane' muss Text sein")
    size = mount_face.get("size")
    if not isinstance(size, list) or len(size) != 2:
        raise AssemblyError(f"Ungültiges mount_face in {path}: 'size' muss zwei Zahlen enthalten")
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in size):
        raise AssemblyError(f"Ungültiges mount_face in {path}: 'size' muss zwei Zahlen enthalten")
    if not all(math.isfinite(float(value)) and float(value) > 0 for value in size):
        raise AssemblyError(f"Ungültiges mount_face in {path}: Größen müssen positiv und endlich sein")
    mount_face["normal"] = _vector3(mount_face.get("normal"), f"Modul '{expected_name}' mount_face.normal")

    if "swept_radius" in module:
        swept_radius = module["swept_radius"]
        if (
            isinstance(swept_radius, bool)
            or not isinstance(swept_radius, (int, float))
            or not math.isfinite(float(swept_radius))
            or swept_radius < 0
        ):
            raise AssemblyError(f"Ungültiger swept_radius in Modul '{expected_name}' ({path})")
    return module


def _validate_orientation(forward: Vector3, up: Vector3, context: str) -> None:
    forward_length = math.sqrt(sum(component * component for component in forward))
    up_length = math.sqrt(sum(component * component for component in up))
    cross = (
        forward[1] * up[2] - forward[2] * up[1],
        forward[2] * up[0] - forward[0] * up[2],
        forward[0] * up[1] - forward[1] * up[0],
    )
    cross_length = math.sqrt(sum(component * component for component in cross))
    if forward_length == 0 or up_length == 0 or cross_length <= _TOLERANCE * forward_length * up_length:
        raise AssemblyError(f"Ungültige Orientierung in {context}: forward/up müssen unabhängig sein")


def _validate_compatibility(
    anchor: dict[str, Any], module: dict[str, Any], anchor_id: str, metadata_path: Path
) -> None:
    module_name = module["name"]
    context = f"Anker '{anchor_id}' / Modul '{module_name}' ({metadata_path})"
    if module["type"] != anchor["type"] or module["class"] != anchor["class"]:
        raise AssemblyError(
            f"Typ-/Klassenkonflikt bei {context}: Anker {anchor['type']}/{anchor['class']}, "
            f"Modul {module['type']}/{module['class']}"
        )

    class_size = _CLASS_SIZES.get(module["class"])
    expected_mount = _EXPECTED_MOUNTS.get(module["type"])
    if class_size is None or expected_mount is None:
        raise AssemblyError(f"Nicht unterstützter Typ oder Klasse bei {context}")
    mount_face = module["mount_face"]
    expected_plane, expected_normal = expected_mount
    if mount_face["plane"] != expected_plane:
        raise AssemblyError(f"Mount-Fläche bei {context}: Ebene {expected_plane} erwartet")
    if any(abs(float(value) - class_size) > _TOLERANCE for value in mount_face["size"]):
        raise AssemblyError(f"Mount-Fläche bei {context}: Größe {class_size} für Klasse {module['class']} erwartet")
    if any(abs(value - expected) > _TOLERANCE for value, expected in zip(mount_face["normal"], expected_normal)):
        raise AssemblyError(f"Mount-Fläche bei {context}: inkompatible Normalenrichtung")

    minimum, maximum = module["envelope"]
    clear_minimum, clear_maximum = _bounds3(anchor["clearance"], f"Anker '{anchor_id}' clearance")
    if any(value < bound - _TOLERANCE for value, bound in zip(minimum, clear_minimum)):
        raise AssemblyError(f"Envelope von Modul '{module_name}' unterschreitet Clearance bei Anker '{anchor_id}'")
    if any(value > bound + _TOLERANCE for value, bound in zip(maximum, clear_maximum)):
        raise AssemblyError(f"Envelope von Modul '{module_name}' überschreitet Clearance bei Anker '{anchor_id}'")

    module_type = module["type"]
    if module_type in {"weapon_forward", "weapon_launcher"} and minimum[1] < 0:
        raise AssemblyError(f"Vorwärtsmodul '{module_name}' reicht hinter die Mount-Ebene bei Anker '{anchor_id}'")
    if module_type == "engine" and maximum[1] > 0:
        raise AssemblyError(f"Engine '{module_name}' reicht vor die Mount-Ebene bei Anker '{anchor_id}'")
    if module_type == "weapon_turret":
        if minimum[2] < 0:
            raise AssemblyError(f"Turret '{module_name}' reicht unter die Mount-Ebene bei Anker '{anchor_id}'")
        if "sweep" not in anchor:
            half_clearance = min(
                clear_maximum[0],
                -clear_minimum[0],
                clear_maximum[1],
                -clear_minimum[1],
            )
            if module.get("swept_radius", 0) > half_clearance + _TOLERANCE:
                raise AssemblyError(
                    f"Turret '{module_name}' swept_radius passt nicht in Clearance bei Anker '{anchor_id}'"
                )
