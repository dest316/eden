from uuid import UUID

from sqlalchemy import select, tuple_

from core.models import Message

from ..dto import MessageDTO
from ..schemas.message import Cursor
from .base import BaseRepository


class MessageRepository(BaseRepository):
    async def create(
        self,
        chat_id: UUID,
        content: str,
        sender_id: UUID | None = None,
        persona_id: str | None = None,
        reply_to_message_id: UUID | None = None,
        **kwargs,
    ):
        if type(sender_id) is type(persona_id):
            raise ValueError("A message should be sent by either a user or a person of Eden")

        message = Message(
            chat_id=chat_id,
            sender_id=sender_id,
            content=content,
            persona_id=persona_id,
            reply_to_message_id=reply_to_message_id,
        )

        self.session.add(message)
        await self.session.flush()

        return MessageDTO.from_orm_object(message)

    async def get(
        self, page_size: int, chat_id: UUID, cursor: Cursor | None = None
    ) -> list[MessageDTO]:
        conditions = [Message.chat_id == chat_id]
        if cursor:
            conditions.append(
                tuple_(Message.created_at, Message.id) < (cursor.created_at, cursor.id)
            )

        query = (
            select(Message)
            .where(*conditions)
            .order_by(Message.created_at.desc(), Message.id)
            .limit(page_size)
        )
        messages = (await self.session.execute(query)).scalars().all()
        return [MessageDTO.from_orm_object(message) for message in messages]
