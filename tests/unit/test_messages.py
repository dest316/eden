import asyncio
from contextlib import aclosing
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from chat.dto import CurrentUser, MessageDTO
from chat.exceptions.common import ForbiddenError
from chat.repositories import MessageRepository, RoleRepository
from chat.services import MessageService
from core.events.queue.protocol import EventPublisher
from core.events.queue.stream_manager import StreamManager
from core.events.schemas import MessageSentEvent

pytestmark = pytest.mark.asyncio


@pytest.fixture
def messages(uow):
    user_id = uuid4()
    roles = Mock(spec=RoleRepository)
    roles.is_member.return_value = True
    repository = Mock(spec=MessageRepository)
    publisher = Mock(spec=EventPublisher)
    streams = StreamManager()
    service = MessageService(CurrentUser(id=user_id), roles, repository, publisher, streams, uow)
    return SimpleNamespace(
        service=service,
        roles=roles,
        repository=repository,
        publisher=publisher,
        streams=streams,
        user_id=user_id,
        chat_id=uuid4(),
    )


async def test_send_publishes_the_persisted_message(messages):
    stored = MessageDTO(
        id=uuid4(),
        chat_id=messages.chat_id,
        sender_id=messages.user_id,
        content="hello",
        reply_to_message_id=uuid4(),
        persona_id=None,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    messages.repository.create.return_value = stored

    await messages.service.send_message(messages.chat_id, stored.reply_to_message_id, "hello")

    messages.roles.is_member.assert_awaited_once_with(messages.user_id, messages.chat_id)
    submitted = messages.repository.create.await_args.kwargs
    assert submitted["sender_id"] == messages.user_id
    assert submitted["chat_id"] == messages.chat_id
    assert submitted["reply_to_message_id"] == stored.reply_to_message_id
    messages.publisher.publish.assert_awaited_once_with(
        MessageSentEvent.model_validate(stored, from_attributes=True),
        f"chat:{messages.chat_id}:messages",
    )


async def test_non_members_cannot_send_read_or_listen(messages):
    messages.roles.is_member.return_value = False
    with pytest.raises(ForbiddenError):
        await messages.service.send_message(messages.chat_id, None, "hello")
    with pytest.raises(ForbiddenError):
        await messages.service.get_last_messages(messages.chat_id)
    with pytest.raises(ForbiddenError):
        await messages.service.listen(messages.chat_id)

    messages.repository.create.assert_not_awaited()
    messages.repository.get.assert_not_awaited()
    messages.publisher.publish.assert_not_awaited()


async def test_failed_write_does_not_publish(messages):
    messages.repository.create.side_effect = RuntimeError("write failed")
    with pytest.raises(RuntimeError, match="write failed"):
        await messages.service.send_message(messages.chat_id, None, "hello")
    messages.publisher.publish.assert_not_awaited()


async def test_closing_listener_unsubscribes_from_the_chat(messages, monkeypatch):
    subscribed = asyncio.Event()
    connect = messages.streams.connect

    def observe_connect(chat_id):
        connection = connect(chat_id)
        subscribed.set()
        return connection

    monkeypatch.setattr(messages.streams, "connect", observe_connect)
    disconnect = Mock(wraps=messages.streams.disconnect)
    monkeypatch.setattr(messages.streams, "disconnect", disconnect)

    async with asyncio.timeout(1):
        async with aclosing(await messages.service.listen(messages.chat_id)) as stream:
            async with asyncio.TaskGroup() as task_group:
                event = task_group.create_task(anext(stream))
                await subscribed.wait()
                messages.streams.publish(messages.chat_id, "hello")
            assert event.result() == "hello"

    disconnect.assert_called_once()
    assert disconnect.call_args.args[0] == messages.chat_id
