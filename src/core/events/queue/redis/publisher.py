from redis.asyncio import Redis
from redis.asyncio.client import PubSub

from core.events.queue.stream_manager import StreamManager
from core.events.schemas import BaseEvent, MessageSentEvent

from ..protocol import EventPublisher


class RedisPublisher(EventPublisher):
    def __init__(self, client: Redis) -> None:
        self._client = client

    async def publish(self, event: BaseEvent, channel: str) -> None:
        await self._client.publish(channel, event.model_dump_json())


class RedisListener:
    def __init__(self, redis_consumer: PubSub, stream_manager: StreamManager) -> None:
        self._redis_consumer = redis_consumer
        self._stream_manager = stream_manager

    async def listen(self) -> None:
        async for message in self._redis_consumer.listen():
            if message["type"] != "pmessage":
                continue
            event = MessageSentEvent.model_validate_json(message["data"])
            self._stream_manager.publish(event.chat_id, message["data"])
