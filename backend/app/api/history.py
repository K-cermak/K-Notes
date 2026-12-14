from fastapi import APIRouter, Request

from app.api.deps import CurrentAuth
from app.db import DbSession
from app.schemas.history import HistoryVersion, HistoryVersionSummary, RestoreRequest, RestoreResponse
from app.services import history, merge
from app.services.events import EventHub

router = APIRouter(prefix="/history", tags=["history"])


@router.get("/{note_id}")
def list_versions(note_id: str, auth: CurrentAuth, db: DbSession) -> list[HistoryVersionSummary]:
    """Earlier versions of a note, newest first (SPEC 5.8)."""
    return history.list_versions(db, auth.user, note_id)


@router.get("/{note_id}/{version_id}")
def get_version(note_id: str, version_id: str, auth: CurrentAuth, db: DbSession) -> HistoryVersion:
    return history.get_version(db, auth.user, note_id, version_id)


@router.post("/{note_id}/{version_id}/restore")
def restore_version(
    note_id: str, version_id: str, body: RestoreRequest, request: Request, auth: CurrentAuth, db: DbSession
) -> RestoreResponse:
    """Makes the version the note's text; the text it replaces is kept as a version too."""
    note, version = history.get(db, auth.user, note_id, version_id)
    merge.restore_version(db, auth.user, note, version.data, body.device_id)
    hub: EventHub = request.app.state.events
    hub.publish(auth.user.id, auth.user.seq)
    return RestoreResponse(seq=auth.user.seq)
