from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class Cursor(BaseModel):
    id: UUID
    created_at: datetime


class UserMessageWrite(BaseModel):
    chat_id: UUID
    content: str
    reply_to_message_id: UUID | None = Field(default=None)


class UserMessageRead(UserMessageWrite):
    id: UUID
    persona_id: None
    created_at: datetime
    sender_id: UUID


class GetLastMessagesResponse(BaseModel):
    cursor: Cursor | None
    messages: list[UserMessageRead]
