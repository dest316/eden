from datetime import datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class BaseEvent(BaseModel):
    id: UUID = Field(default_factory=uuid4)


class MessageSentEvent(BaseEvent):
    content: str
    chat_id: UUID
    sender_id: UUID | None
    persona_id: str | None
    reply_to_message_id: UUID | None
    created_at: datetime
