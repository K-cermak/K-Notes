"""Instance limits an admin sets in the administration (SPEC 3): trash, images, sessions, note history."""

from typing import Literal, cast, get_args

from sqlalchemy.orm import Session

from app.models import Setting

TRASH_RETENTION_DAYS = "trash_retention_days"
MAX_IMAGE_MB = "max_image_mb"
SESSION_DAYS = "session_days"

HISTORY_MODE = "history_mode"
HISTORY_LIMIT = "history_limit"

DEFAULTS = {TRASH_RETENTION_DAYS: 7, MAX_IMAGE_MB: 10, SESSION_DAYS: 180, HISTORY_LIMIT: 30}

HistoryMode = Literal["off", "versions", "days", "unlimited"]
DEFAULT_HISTORY_MODE: HistoryMode = "versions"
MAX_HISTORY_VERSIONS = 1000
MAX_HISTORY_DAYS = 3650


def _get(db: Session, key: str) -> int:
    row = db.get(Setting, key)
    return int(row.value) if row is not None else DEFAULTS[key]


def set_value(db: Session, key: str, value: int) -> None:
    db.merge(Setting(key=key, value=str(value)))


def trash_retention_days(db: Session) -> int:
    """0 keeps notes in the trash until they are deleted by hand."""
    return _get(db, TRASH_RETENTION_DAYS)


def max_image_mb(db: Session) -> int:
    return _get(db, MAX_IMAGE_MB)


def session_days(db: Session) -> int:
    return _get(db, SESSION_DAYS)


def history(db: Session) -> tuple[HistoryMode, int]:
    """How note versions are kept (SPEC 5.8): the mode, and the number of versions or days it uses."""
    row = db.get(Setting, HISTORY_MODE)
    mode = row.value if row is not None and row.value in get_args(HistoryMode) else DEFAULT_HISTORY_MODE
    return cast(HistoryMode, mode), _get(db, HISTORY_LIMIT)


def set_history(db: Session, mode: HistoryMode, limit: int) -> None:
    db.merge(Setting(key=HISTORY_MODE, value=mode))
    set_value(db, HISTORY_LIMIT, limit)
