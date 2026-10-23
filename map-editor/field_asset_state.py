"""Validated field-asset discovery and safe, reference-aware persistence."""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Iterable

from game.asset_loader import (
    AssetLoadError,
    load_field_definition,
    load_object_definition,
)
from game.field_functions import serialize_field_functions
from game.map_repository import MapRepositoryError, load_map_catalog
from game.map_schema import MapDocument


_ID_PATTERN = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*\Z")


def discover_field_assets(project_root: str | Path) -> tuple[tuple[str, ...], tuple[str, ...]]:
    root = Path(project_root).expanduser().resolve()
    asset_root = root / "assets" / "fields"
    if not asset_root.is_dir():
        return (), ()
    identifiers, errors = [], []
    for path in sorted(asset_root.iterdir()):
        if not path.is_dir() or not (path / "field.json").is_file():
            continue
        try:
            definition = load_field_definition(root, path.name)
            for choice in definition.object_choices:
                load_object_definition(root, choice.asset_id)
            identifiers.append(definition.id)
        except AssetLoadError as error:
            errors.append(str(error))
    return tuple(identifiers), tuple(errors)


def validate_field_asset_data(
    project_root: str | Path, asset_id: str, name: str, functions: Any
) -> dict[str, Any]:
    root = Path(project_root).expanduser().resolve()
    if not isinstance(asset_id, str) or not _ID_PATTERN.fullmatch(asset_id):
        raise ValueError("Field-ID must contain lowercase letters, digits, and underscores")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Field name cannot be empty")
    serialized = serialize_field_functions(functions)
    value = {
        "id": asset_id,
        "name": name.strip(),
        "asset_type": "field",
        "schema_version": 2,
        "functions": serialized,
    }
    from game.field_generation import parse_field_asset

    parse_field_asset(value, asset_id)
    for payload in serialized.values():
        for choice in payload.get("assets", ()):
            load_object_definition(root, choice["asset_id"])
    return value


def save_field_asset_atomic(
    project_root: str | Path,
    asset_id: str,
    name: str,
    functions: Any,
    *,
    previous_id: str | None = None,
    additional_documents: Iterable[MapDocument] = (),
) -> Path:
    root = Path(project_root).expanduser().resolve()
    value = validate_field_asset_data(root, asset_id, name, functions)
    destination = root / "assets" / "fields" / asset_id / "field.json"
    if destination.parent.exists() and asset_id != previous_id:
        raise ValueError(f"Field-ID already exists: {asset_id}")
    if previous_id is not None and previous_id != asset_id:
        references = field_asset_references(
            root, previous_id, additional_documents=additional_documents
        )
        if references:
            raise ValueError(
                f"Cannot change the ID of field asset '{previous_id}'; referenced by maps: "
                + ", ".join(references)
            )
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=destination.parent,
            prefix=".field-", suffix=".tmp", delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            json.dump(value, temporary, indent=2)
            temporary.write("\n")
        os.replace(temporary_path, destination)
    except OSError as error:
        raise OSError(f"Field asset '{asset_id}' could not be saved atomically: {error}") from error
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    if previous_id is not None and previous_id != asset_id:
        delete_field_asset(root, previous_id)
    return destination


def field_asset_references(
    project_root: str | Path,
    asset_id: str,
    *,
    additional_documents: Iterable[MapDocument] = (),
) -> tuple[str, ...]:
    try:
        maps = load_map_catalog(project_root)
    except MapRepositoryError:
        raise
    references = {
        document.id for document in maps
        if any(field.asset_id == asset_id for field in document.fields)
    }
    references.update(
        document.id for document in additional_documents
        if any(field.asset_id == asset_id for field in document.fields)
    )
    return tuple(sorted(references))


def delete_field_asset(
    project_root: str | Path,
    asset_id: str,
    *,
    additional_documents: Iterable[MapDocument] = (),
) -> None:
    root = Path(project_root).expanduser().resolve()
    references = field_asset_references(
        root, asset_id, additional_documents=additional_documents
    )
    if references:
        raise ValueError(
            f"Field asset '{asset_id}' is referenced by maps: {', '.join(references)}"
        )
    path = root / "assets" / "fields" / asset_id / "field.json"
    if not path.is_file():
        raise FileNotFoundError(f"Field asset '{asset_id}' does not exist")
    try:
        path.unlink()
    except OSError as error:
        raise OSError(f"Field asset '{asset_id}' could not be deleted: {error}") from error
