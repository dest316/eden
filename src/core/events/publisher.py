from typing import Protocol

from .schemas import BaseEvent


class EventPublisher(Protocol):
    async def publish(self, event: BaseEvent, channel: str) -> None: ...
