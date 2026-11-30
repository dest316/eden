from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from .base import BaseDTO


@dataclass(frozen=True)
class MessageDTO(BaseDTO):
    id: UUID
    chat_id: UUID
    sender_id: UUID | None
    content: str
    reply_to_message_id: UUID | None
    persona_id: str | None
    created_at: datetime
