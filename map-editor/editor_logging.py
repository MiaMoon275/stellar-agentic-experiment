"""Session-scoped structured logging for Map Editor input and workflow events."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import os
import traceback
from typing import Any

ENABLE_LOGGING = True

def create_session_logger(project_root: str | Path) -> tuple[logging.Logger, Path]:
    if not ENABLE_LOGGING:
        return logging.getLogger("dummy"), Path("/dev/null")
    
    root = Path(project_root).expanduser().resolve()
    log_directory = root / "state" / "map-editor-logs"
    log_directory.mkdir(parents=True, exist_ok=True)
    session_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    log_path = log_directory / f"editor-{session_id}-{os.getpid()}.jsonl"
    logger = logging.getLogger(f"spacegame.map_editor.{session_id}.{os.getpid()}")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    handler = logging.FileHandler(log_path, mode="x", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    return logger, log_path


def log_event(
    logger: logging.Logger,
    event: str,
    *,
    level: int = logging.INFO,
    **details: Any,
) -> None:
    if not ENABLE_LOGGING:
        return
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "event": event,
        **details,
    }
    logger.log(
        level,
        json.dumps(record, ensure_ascii=False, sort_keys=True, default=str),
    )


def log_exception(
    logger: logging.Logger,
    event: str,
    error: BaseException,
    **details: Any,
) -> None:
    log_event(
        logger,
        event,
        level=logging.ERROR,
        error=repr(error),
        traceback="".join(
            traceback.format_exception(type(error), error, error.__traceback__)
        ),
        **details,
    )
