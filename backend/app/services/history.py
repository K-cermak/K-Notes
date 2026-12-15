"""Note history (SPEC 5.8): earlier states of a note's text, recorded by the merge service.

Versions are written only from merge.Batch, so they follow every change whichever way it came in;
this module decides when a state is worth keeping, keeps the number of versions in bounds, and reads
them for the history endpoints.
"""

import uuid
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.errors import AppError, NotFoundError
from app.models import Note, NoteVersion, User
from app.schemas.history import HistoryVersion, HistoryVersionSummary
from app.schemas.richtext import RichDoc, plain_text
from app.services import clock, limits
from app.services.clock import DAY_MS

# A stretch of typing on one device is kept as one version per this interval at most.
SESSION_MS = 10 * 60_000
PREVIEW_CHARS = 200
_TEXT_FIELDS = ("type", "title", "content")


class HistoryOffError(AppError):
    def __init__(self) -> None:
        super().__init__(404, "history_off", "Note history is turned off on this server")


def state(note: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, Any]:
    """The part of a note a version keeps, from column dicts of the note and its live items."""
    ordered = sorted(items, key=lambda item: (item["position"], item["id"]))
    return {
        "type": note["type"],
        "title": note["title"],
        "content": note["content"],
        "items": [{"text": item["text"], "checked": item["checked"]} for item in ordered],
    }


def _newest(db: Session, user_id: str, note_id: str) -> NoteVersion | None:
    return db.scalars(
        select(NoteVersion)
        .where(NoteVersion.user_id == user_id, NoteVersion.note_id == note_id)
        .order_by(NoteVersion.saved_at.desc(), NoteVersion.id.desc())
        .limit(1)
    ).first()


def _last_text_edit(note: dict[str, Any]) -> tuple[str | None, int]:
    meta: dict[str, dict[str, Any]] = note["field_meta"]
    edits = [meta[name] for name in _TEXT_FIELDS if name in meta]
    last = max(edits, key=lambda m: m["seq"], default=None)
    return (last["dev"], last["at"]) if last else (None, 0)


def record(
    db: Session,
    user_id: str,
    note: dict[str, Any],
    previous: dict[str, Any],
    device: str,
    now: int,
    *,
    force: bool = False,
) -> None:
    """Keep `previous`, the state of `note` before `device` changed it, when SPEC 5.8 says so.

    `note` is the column dict of the note before the change. `force` skips the 10-minute rule, as a
    restore does, but a state equal to the newest version is still not recorded twice.
    """
    mode, limit = limits.history(db)
    if mode == "off":
        return
    newest = _newest(db, user_id, note["id"])
    if newest is not None and newest.data == previous:
        return
    if not force:
        last_device, last_at = (
            (newest.device, newest.saved_at) if newest is not None else _last_text_edit(note)
        )
        if last_device == device and now - last_at < SESSION_MS:
            return
    db.add(
        NoteVersion(
            id=str(uuid.uuid4()),
            user_id=user_id,
            note_id=note["id"],
            saved_at=now,
            edited_at=note["updated_at"],
            device=device,
            data=previous,
        )
    )
    db.flush()
    _prune(db, mode, limit, now, user_id=user_id, note_id=note["id"])


def _prune(
    db: Session,
    mode: limits.HistoryMode,
    limit: int,
    now: int,
    *,
    user_id: str | None = None,
    note_id: str | None = None,
) -> None:
    scope = [NoteVersion.user_id == user_id, NoteVersion.note_id == note_id] if note_id else []
    if mode == "off":
        db.execute(delete(NoteVersion).where(*scope))
    elif mode == "days":
        db.execute(delete(NoteVersion).where(*scope, NoteVersion.saved_at < now - limit * DAY_MS))
    elif mode == "versions":
        rank = (
            select(
                NoteVersion.id,
                func.row_number()
                .over(
                    partition_by=(NoteVersion.user_id, NoteVersion.note_id),
                    order_by=(NoteVersion.saved_at.desc(), NoteVersion.id.desc()),
                )
                .label("rank"),
            )
            .where(*scope)
            .subquery()
        )
        beyond = select(rank.c.id).where(rank.c.rank > limit)
        db.execute(delete(NoteVersion).where(NoteVersion.id.in_(beyond)))


def prune_all(db: Session) -> None:
    """Apply the current setting to every note: after it changes, and hourly for the day limit."""
    mode, limit = limits.history(db)
    _prune(db, mode, limit, clock.now_ms())


def forget(db: Session, user_id: str, note_id: str) -> None:
    db.execute(delete(NoteVersion).where(NoteVersion.user_id == user_id, NoteVersion.note_id == note_id))


def _live_note(db: Session, user: User, note_id: str) -> Note:
    if limits.history(db)[0] == "off":
        raise HistoryOffError()
    note = db.get(Note, (user.id, note_id))
    if note is None or note.deleted:
        raise NotFoundError()
    return note


def get(db: Session, user: User, note_id: str, version_id: str) -> tuple[Note, NoteVersion]:
    """A note and one of its versions, both the user's own; anything else is 404."""
    note = _live_note(db, user, note_id)
    version = db.get(NoteVersion, version_id)
    if version is None or version.user_id != user.id or version.note_id != note_id:
        raise NotFoundError()
    return note, version


def _preview(data: dict[str, Any]) -> str:
    if data["type"] == "checklist":
        text = "\n".join(item["text"] for item in data["items"])
    else:
        text = plain_text(RichDoc.model_validate(data["content"]))
    return text[:PREVIEW_CHARS]


def list_versions(db: Session, user: User, note_id: str) -> list[HistoryVersionSummary]:
    _live_note(db, user, note_id)
    versions = db.scalars(
        select(NoteVersion)
        .where(NoteVersion.user_id == user.id, NoteVersion.note_id == note_id)
        .order_by(NoteVersion.saved_at.desc(), NoteVersion.id.desc())
    )
    return [
        HistoryVersionSummary(
            id=v.id,
            edited_at=v.edited_at,
            saved_at=v.saved_at,
            type=v.data["type"],
            title=v.data["title"],
            preview=_preview(v.data),
        )
        for v in versions
    ]


def get_version(db: Session, user: User, note_id: str, version_id: str) -> HistoryVersion:
    _, version = get(db, user, note_id, version_id)
    data = version.data
    return HistoryVersion.model_validate(
        {
            "id": version.id,
            "edited_at": version.edited_at,
            "saved_at": version.saved_at,
            **data,
        }
    )
