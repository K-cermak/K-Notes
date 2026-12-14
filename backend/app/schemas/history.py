from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.richtext import RichDoc

NoteType = Literal["text", "checklist"]


class HistoryVersionSummary(BaseModel):
    id: str
    edited_at: int = Field(description="When the note was last edited in this state")
    saved_at: int = Field(description="When this state was replaced and kept")
    type: NoteType
    title: str
    preview: str = Field(description="The start of the text or items as plain text")


class HistoryItem(BaseModel):
    text: str
    checked: bool


class HistoryVersion(BaseModel):
    id: str
    edited_at: int
    saved_at: int
    type: NoteType
    title: str
    content: RichDoc
    items: list[HistoryItem]


class RestoreRequest(BaseModel):
    device_id: str = Field(min_length=1, max_length=64)


class RestoreResponse(BaseModel):
    seq: int = Field(description="The change counter after the restore; pull up to it")
