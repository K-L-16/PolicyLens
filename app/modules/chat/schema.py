from uuid import UUID

from pydantic import Field

from app.common.schemas import BaseSchema


class ChatRequest(BaseSchema):
    thread_id: UUID
    message: str = Field(min_length=1, max_length=900, pattern=r"\S")
    document_ids: list[UUID] = Field(default_factory=list, max_length=4)
    draft_requested: bool = False


class Decision(BaseSchema):
    thread_id: UUID
    action_id: UUID
    approved: bool = Field(strict=True)
