import asyncio
from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import uuid4

import pytest
from redis.asyncio.client import PubSub

from core.events.queue.redis.publisher import RedisListener
from core.events.queue.stream_manager import StreamManager
from core.events.schemas import MessageSentEvent


def test_stream_manager_fans_out_to_active_connections_in_the_same_chat():
    manager = StreamManager()
    chat_id = uuid4()
    first_id, first = manager.connect(chat_id)
    _, second = manager.connect(chat_id)
    _, other = manager.connect(uuid4())

    manager.publish(chat_id, "one")
    assert first.get_nowait() == second.get_nowait() == "one"
    assert other.empty()

    manager.disconnect(chat_id, first_id)
    manager.disconnect(chat_id, first_id)
    manager.publish(chat_id, "two")
    assert first.empty()
    assert second.get_nowait() == "two"


def test_full_stream_queue_does_not_block_another_subscriber():
    manager = StreamManager()
    chat_id = uuid4()
    _, slow = manager.connect(chat_id)
    _, fast = manager.connect(chat_id)

    for number in range(slow.maxsize):
        manager.publish(chat_id, str(number))
        assert fast.get_nowait() == str(number)

    manager.publish(chat_id, "overflow")
    assert fast.get_nowait() == "overflow"
    assert [slow.get_nowait() for _ in range(slow.maxsize)] == [
        str(number) for number in range(slow.maxsize)
    ]


@pytest.mark.asyncio
async def test_redis_listener_skips_bad_events_and_stops_cleanly(caplog):
    event = MessageSentEvent(
        content="hello",
        chat_id=uuid4(),
        sender_id=uuid4(),
        persona_id=None,
        reply_to_message_id=None,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    payload = event.model_dump_json()
    stopped = asyncio.Event()

    async def redis_messages():
        try:
            yield {"type": "psubscribe"}
            yield {"type": "pmessage", "data": "invalid"}
            yield {"type": "pmessage", "data": payload}
            await asyncio.Future()
        finally:
            stopped.set()

    pubsub = Mock(spec=PubSub)
    pubsub.listen.return_value = redis_messages()
    manager = StreamManager()
    _, queue = manager.connect(event.chat_id)
    listener = RedisListener(pubsub, manager)

    await listener.start()
    try:
        with pytest.raises(RuntimeError, match="already running"):
            await listener.start()
        assert await asyncio.wait_for(queue.get(), timeout=1) == payload
        assert "Invalid event received from Redis" in caplog.text
    finally:
        await asyncio.wait_for(listener.stop(), timeout=1)
    assert stopped.is_set()
    await listener.stop()
