import asyncio
import logging
from contextlib import suppress

from pydantic import ValidationError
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
        self._logger = logging.getLogger(f"{__name__}.{type(self).__name__}")
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._task is not None:
            raise RuntimeError("Redis listener is already running")
        self._task = asyncio.create_task(self._listen(), name="redis-listener")
        self._task.add_done_callback(self._on_task_done)

    async def stop(self) -> None:
        if self._task is None:
            return
        try:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
        finally:
            self._task = None

    async def _listen(self) -> None:
        self._logger.info("Redis listener started")

        try:
            async for message in self._redis_consumer.listen():
                if message["type"] != "pmessage":
                    continue

                try:
                    event = MessageSentEvent.model_validate_json(message["data"])
                except ValidationError:
                    self._logger.exception("Invalid event received from Redis")
                    continue

                self._stream_manager.publish(event.chat_id, message["data"])
        finally:
            self._logger.info("Redis listener stopped")

    def _on_task_done(self, task: asyncio.Task[None]) -> None:
        if task.cancelled():
            return

        if (exc := task.exception()) is not None:
            self._logger.error("Redis listener crashed", exc_info=exc)
        else:
            self._logger.warning("Redis listener exited unexpectedly")
