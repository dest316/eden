from collections.abc import AsyncGenerator

from dishka import Provider, Scope, alias, provide
from redis.asyncio import Redis
from redis.asyncio.client import PubSub

from core.config import Config
from core.events.queue.protocol import EventPublisher
from core.events.queue.redis.publisher import (
    RedisListener,
    RedisPublisher,
)
from core.events.queue.stream_manager import StreamManager


class EventProvider(Provider):
    scope = Scope.APP

    stream_manager = provide(StreamManager)
    redis_listener = provide(RedisListener)
    redis_publisher = provide(RedisPublisher)

    event_publisher = alias(
        source=RedisPublisher,
        provides=EventPublisher,
    )

    @provide
    async def get_redis_client(self, config: Config) -> AsyncGenerator[Redis]:
        password = config.core.redis.password

        client = Redis(
            **config.core.redis.model_dump(exclude={"password"}),
            password=password.get_secret_value() if password else None,
            decode_responses=True,
        )

        try:
            yield client
        finally:
            await client.aclose()

    @provide
    async def get_pubsub(self, redis: Redis) -> AsyncGenerator[PubSub]:
        async with redis.pubsub() as pubsub:
            await pubsub.psubscribe("chat:*:messages")
            yield pubsub
