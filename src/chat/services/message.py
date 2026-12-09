import logging
from collections.abc import AsyncGenerator
from dataclasses import asdict
from datetime import UTC, datetime
from uuid import UUID, uuid4

from chat.dto import CurrentUser, MessageDTO
from chat.exceptions.common import EventPublicationError, ForbiddenError
from chat.repositories import MessageRepository, RoleRepository
from core.events.publisher import EventPublisher
from core.events.schemas import MessageSentEvent
from core.events.stream_manager import StreamManager
from core.unit_of_work.core import UnitOfWork
from core.unit_of_work.decorator import transactional


class MessageService:
    def __init__(
        self,
        current_user: CurrentUser,
        role_repo: RoleRepository,
        message_repo: MessageRepository,
        event_publisher: EventPublisher,
        stream_manager: StreamManager,
        uow: UnitOfWork,
    ) -> None:
        self._current_user_id = current_user.id
        self._role_repo = role_repo
        self._message_repo = message_repo
        self._event_publisher = event_publisher
        self._stream_manager = stream_manager
        self._uow = uow

    async def send_message(
        self, chat_id: UUID, reply_to_message_id: UUID | None, content: str
    ) -> None:
        async with self._uow.transaction():
            if not (await self._role_repo.is_member(self._current_user_id, chat_id)):
                raise ForbiddenError

            message_dto = MessageDTO(
                id=uuid4(),
                chat_id=chat_id,
                sender_id=self._current_user_id,
                content=content,
                reply_to_message_id=reply_to_message_id,
                persona_id=None,
                created_at=datetime.now(tz=UTC),
            )

            message = await self._message_repo.create(**asdict(message_dto))
            event = MessageSentEvent.model_validate(message, from_attributes=True)
        try:
            await self._event_publisher.publish(event, f"chat:{str(event.chat_id)}:messages")
        except EventPublicationError:
            logging.getLogger(str(self.__class__)).exception(
                "Failed to publish message event: %s", message.id
            )

    @transactional
    async def get_last_messages(self, chat_id: UUID) -> list[MessageDTO]:
        if not (await self._role_repo.is_member(self._current_user_id, chat_id)):
            raise ForbiddenError

        last_messages = await self._message_repo.get(
            chat_id=chat_id, page_size=20
        )  # Вынести page_size в env vars
        return last_messages

    async def listen(self, chat_id: UUID) -> AsyncGenerator[str, None]:
        async with self._uow.transaction():
            if not (await self._role_repo.is_member(self._current_user_id, chat_id)):
                raise ForbiddenError

        return self._listen(chat_id)

    async def _listen(self, chat_id: UUID) -> AsyncGenerator[str, None]:
        connection_id, queue = self._stream_manager.connect(chat_id)
        try:
            while True:
                message = await queue.get()
                yield message
        finally:
            self._stream_manager.disconnect(chat_id, connection_id)
