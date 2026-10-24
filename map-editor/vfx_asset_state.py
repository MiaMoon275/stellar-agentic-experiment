"""Validated discovery and reference-aware persistence for weapon VFX assets."""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from game.asset_loader import (
    AssetLoadError,
    load_weapon_effect_definition,
    validate_weapon_effect_data,
)


_ID_PATTERN = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*\Z")


def discover_weapon_effect_assets(
    project_root: str | Path,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    root = Path(project_root).expanduser().resolve()
    asset_root = root / "assets" / "weapon_effects"
    if not asset_root.is_dir():
        return (), ()
    identifiers: list[str] = []
    errors: list[str] = []
    for path in sorted(asset_root.iterdir()):
        if not path.is_dir() or not (path / "effect.json").is_file():
            continue
        try:
            definition = load_weapon_effect_definition(root, path.name)
        except AssetLoadError as error:
            errors.append(str(error))
        else:
            identifiers.append(definition.id)
    return tuple(identifiers), tuple(errors)


def validate_weapon_effect_asset_data(
    project_root: str | Path,
    asset_id: str,
    name: str,
    visual: Any,
) -> dict[str, Any]:
    root = Path(project_root).expanduser().resolve()
    if not isinstance(asset_id, str) or not _ID_PATTERN.fullmatch(asset_id):
        raise ValueError("Effect-ID must contain lowercase letters, digits, and underscores")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Effect name cannot be empty")
    value = {
        "id": asset_id,
        "name": name.strip(),
        "asset_type": "weapon_effect",
        "schema_version": 1,
        "effect_type": "vfx-wpn-shooting",
        "visual": visual,
    }
    validate_weapon_effect_data(
        root,
        value,
        expected_id=asset_id,
        context=str(root / "assets" / "weapon_effects" / asset_id / "effect.json"),
    )
    return value


def save_weapon_effect_asset_atomic(
    project_root: str | Path,
    asset_id: str,
    name: str,
    visual: Any,
    *,
    previous_id: str | None = None,
) -> Path:
    root = Path(project_root).expanduser().resolve()
    value = validate_weapon_effect_asset_data(root, asset_id, name, visual)
    destination = root / "assets" / "weapon_effects" / asset_id / "effect.json"
    previous_path: Path | None = None

    if destination.parent.exists() and asset_id != previous_id:
        raise ValueError(f"Weapon effect ID already exists: {asset_id}")
    if previous_id is not None:
        if not _ID_PATTERN.fullmatch(previous_id):
            raise ValueError(f"Invalid previous effect ID: {previous_id!r}")
        previous_path = root / "assets" / "weapon_effects" / previous_id / "effect.json"
        if not previous_path.is_file():
            raise FileNotFoundError(f"Weapon effect '{previous_id}' does not exist")
        if previous_id != asset_id:
            references = weapon_effect_references(root, previous_id)
            if references:
                raise ValueError(
                    f"Cannot change the ID of weapon effect '{previous_id}'; "
                    "referenced by modules: " + ", ".join(references)
                )
    elif destination.parent.exists():
        raise ValueError(f"Weapon effect ID already exists: {asset_id}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    replaced = False
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=destination.parent,
            prefix=".effect-",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            json.dump(value, temporary, indent=2)
            temporary.write("\n")
        os.replace(temporary_path, destination)
        replaced = True
        if previous_path is not None and previous_path != destination:
            try:
                previous_path.unlink()
            except OSError as error:
                try:
                    destination.unlink()
                except OSError as rollback_error:
                    raise OSError(
                        f"Renamed effect was saved to {destination}, but the old file "
                        f"could not be removed ({error}) and rollback failed "
                        f"({rollback_error})"
                    ) from rollback_error
                raise OSError(
                    f"Weapon effect '{previous_id}' could not be renamed atomically: {error}"
                ) from error
    except OSError as error:
        if replaced and previous_path is not None and previous_path != destination:
            if destination.exists():
                destination.unlink()
        raise OSError(f"Weapon effect '{asset_id}' could not be saved atomically: {error}") from error
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    return destination


def weapon_effect_references(
    project_root: str | Path,
    asset_id: str,
) -> tuple[str, ...]:
    root = Path(project_root).expanduser().resolve()
    modules_root = root / "assets" / "ships" / "modules"
    if not modules_root.is_dir():
        return ()
    references: list[str] = []
    for path in sorted(modules_root.rglob("module.json")):
        try:
            with path.open("r", encoding="utf-8") as source:
                data = json.load(source)
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(f"Could not inspect weapon module '{path}': {error}") from error
        if not isinstance(data, dict):
            raise ValueError(f"Invalid module definition in {path}: expected a JSON object")
        module_type = data.get("module_type")
        if not isinstance(module_type, str):
            raise ValueError(f"Invalid module_type in {path}")
        if not module_type.startswith("weapon_"):
            continue
        configs = data.get("configs")
        if not isinstance(configs, dict) or not isinstance(configs.get("effect_id"), str):
            raise ValueError(f"Invalid weapon effect reference in {path}")
        if configs["effect_id"] == asset_id:
            references.append(str(data.get("id", path.parent.name)))
    return tuple(sorted(references))


def delete_weapon_effect_asset(project_root: str | Path, asset_id: str) -> None:
    root = Path(project_root).expanduser().resolve()
    if not isinstance(asset_id, str) or not _ID_PATTERN.fullmatch(asset_id):
        raise ValueError(f"Invalid weapon effect ID: {asset_id!r}")
    references = weapon_effect_references(root, asset_id)
    if references:
        raise ValueError(
            f"Weapon effect '{asset_id}' is referenced by modules: "
            + ", ".join(references)
        )
    path = root / "assets" / "weapon_effects" / asset_id / "effect.json"
    if not path.is_file():
        raise FileNotFoundError(f"Weapon effect '{asset_id}' does not exist")
    try:
        path.unlink()
    except OSError as error:
        raise OSError(f"Weapon effect '{asset_id}' could not be deleted: {error}") from error
