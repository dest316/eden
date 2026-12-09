from core.events.schemas import BaseEvent
from redis.asyncio import Redis

from ..publisher import EventPublisher


class RedisPublisher(EventPublisher):
    def __init__(self, client: Redis) -> None:
        self._client = client

    async def publish(self, event: BaseEvent, channel: str) -> None:
        await self._client.publish(channel, event.model_dump_json())
