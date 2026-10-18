"""Project map discovery and safe persistence, separate from rendering and UI."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from collections.abc import Iterable

from game.asset_loader import AssetLoadError, validate_map_document_assets
from game.map_schema import (
    MapDocument,
    MapSchemaError,
    parse_map_document,
    serialize_map_document,
)


class MapRepositoryError(ValueError):
    """A map catalog cannot be loaded, validated, or safely persisted."""


def discover_map_ids(project_root: str | Path) -> tuple[str, ...]:
    """Return stable IDs for maps with a map.json directly under their map folder."""
    map_root = Path(project_root).expanduser().resolve() / "assets" / "sols"
    if not map_root.exists():
        return ()
    return tuple(sorted(
        path.parent.name
        for path in map_root.glob("*/map.json")
        if path.is_file()
    ))


def load_map_catalog(project_root: str | Path) -> tuple[MapDocument, ...]:
    """Load every project map, validating document and referenced asset resources."""
    root = Path(project_root).expanduser().resolve()
    map_root = root / "assets" / "sols"
    documents = []
    for map_id in discover_map_ids(root):
        path = map_root / map_id / "map.json"
        try:
            with path.open("r", encoding="utf-8") as source:
                document = parse_map_document(json.load(source), expected_id=map_id)
        except (OSError, json.JSONDecodeError, MapSchemaError, AssetLoadError) as error:
            raise MapRepositoryError(f"Map {map_id!r} konnte nicht geladen werden: {error}") from error
        documents.append(document)
    validate_map_catalog(root, documents)
    return tuple(documents)


def validate_map_catalog(
    project_root: str | Path, documents: Iterable[MapDocument]
) -> tuple[MapDocument, ...]:
    """Validate schema, references, unique IDs, and XY-only galaxy occupancy."""
    root = Path(project_root).expanduser().resolve()
    validated = []
    seen_ids: set[str] = set()
    occupied_xy: dict[tuple[int, int], str] = {}
    for document in documents:
        try:
            document = parse_map_document(serialize_map_document(document))
            validate_map_document_assets(root, document)
        except (MapSchemaError, AssetLoadError) as error:
            raise MapRepositoryError(f"Map {getattr(document, 'id', '<unbekannt>')!r} ist ungültig: {error}") from error
        if document.id in seen_ids:
            raise MapRepositoryError(f"Doppelte Map-ID: {document.id}")
        seen_ids.add(document.id)
        xy = document.galaxy_position[:2]
        if xy in occupied_xy:
            other_id = occupied_xy[xy]
            raise MapRepositoryError(
                f"Maps '{other_id}' und '{document.id}' belegen beide Galaxy-Zelle {xy}"
            )
        occupied_xy[xy] = document.id
        validated.append(document)
    return tuple(validated)


def save_map_document(
    project_root: str | Path,
    document: MapDocument,
    catalog: Iterable[MapDocument] | None = None,
) -> Path:
    """Validate a proposed catalog and atomically replace one map JSON file."""
    root = Path(project_root).expanduser().resolve()
    if catalog is None:
        existing = list(load_map_catalog(root))
        for index, current in enumerate(existing):
            if current.id == document.id:
                existing[index] = document
                break
        else:
            existing.append(document)
        candidate_catalog = existing
    else:
        candidate_catalog = list(catalog)
        if not any(candidate.id == document.id and candidate == document for candidate in candidate_catalog):
            raise MapRepositoryError("Das zu speichernde Dokument fehlt im vorgeschlagenen Map-Katalog")
    try:
        validate_map_catalog(root, candidate_catalog)
    except MapRepositoryError:
        raise

    destination = root / "assets" / "sols" / document.id / "map.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=destination.parent,
            prefix=".map-", suffix=".tmp", delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            json.dump(serialize_map_document(document), temporary, indent=2)
            temporary.write("\n")
        os.replace(temporary_path, destination)
    except OSError as error:
        raise MapRepositoryError(f"Map {document.id!r} konnte nicht atomar gespeichert werden: {error}") from error
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    return destination


def save_map_catalog_atomic(
    project_root: str | Path, documents: Iterable[MapDocument]
) -> tuple[Path, ...]:
    """Persist a complete map catalog and roll back committed files on write failure."""
    root = Path(project_root).expanduser().resolve()
    validated = validate_map_catalog(root, documents)
    desired = {document.id: document for document in validated}
    existing_ids = set(discover_map_ids(root))
    changed_ids = existing_ids | desired.keys()
    paths = {
        map_id: root / "assets" / "sols" / map_id / "map.json"
        for map_id in changed_ids
    }
    original_bytes = {
        map_id: paths[map_id].read_bytes()
        for map_id in existing_ids
    }
    staged: dict[str, Path] = {}
    committed: list[str] = []
    try:
        for map_id, document in desired.items():
            destination = paths[map_id]
            destination.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="\n", dir=destination.parent,
                prefix=".map-", suffix=".tmp", delete=False,
            ) as temporary:
                staged[map_id] = Path(temporary.name)
                json.dump(serialize_map_document(document), temporary, indent=2)
                temporary.write("\n")
        for map_id in desired:
            os.replace(staged[map_id], paths[map_id])
            committed.append(map_id)
        for map_id in existing_ids - desired.keys():
            paths[map_id].unlink()
            committed.append(map_id)
    except OSError as error:
        rollback_errors = []
        for map_id in reversed(committed):
            path = paths[map_id]
            try:
                if map_id in original_bytes:
                    with tempfile.NamedTemporaryFile(
                        mode="wb", dir=path.parent, prefix=".map-rollback-",
                        suffix=".tmp", delete=False,
                    ) as backup:
                        backup.write(original_bytes[map_id])
                        backup_path = Path(backup.name)
                    os.replace(backup_path, path)
                else:
                    path.unlink(missing_ok=True)
            except OSError as rollback_error:
                rollback_errors.append(f"{map_id}: {rollback_error}")
        suffix = f"; Rollback unvollständig: {'; '.join(rollback_errors)}" if rollback_errors else ""
        raise MapRepositoryError(f"Map-Katalog konnte nicht sicher gespeichert werden: {error}{suffix}") from error
    finally:
        for temporary_path in staged.values():
            temporary_path.unlink(missing_ok=True)

    return tuple(paths[map_id] for map_id in sorted(desired))


def delete_map_document(project_root: str | Path, map_id: str) -> None:
    """Delete one validated map file; no current map schema has cross-map references."""
    root = Path(project_root).expanduser().resolve()
    documents = load_map_catalog(root)
    if not any(document.id == map_id for document in documents):
        raise MapRepositoryError(f"Map {map_id!r} existiert nicht")
    path = root / "assets" / "sols" / map_id / "map.json"
    try:
        path.unlink()
    except OSError as error:
        raise MapRepositoryError(f"Map {map_id!r} konnte nicht gelöscht werden: {error}") from error
