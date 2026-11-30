from typing import Protocol

from ..schemas import BaseEvent


class QueueProtocol(Protocol):
    async def publish(self, event): ...

    async def consume(self, event): ...


class EventPublisher(Protocol):
    async def publish(self, event: BaseEvent, channel: str) -> None: ...
