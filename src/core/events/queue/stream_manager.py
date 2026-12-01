from asyncio import Queue, QueueFull
from collections import defaultdict
from uuid import UUID, uuid4


class StreamManager:
    def __init__(self) -> None:
        self._connections: dict[UUID, dict[UUID, Queue[str]]] = defaultdict(dict)

    def connect(self, chat_id: UUID) -> tuple[UUID, Queue[str]]:
        connection_id = uuid4()
        queue = Queue[str](maxsize=100)
        self._connections[chat_id][connection_id] = queue
        return connection_id, queue

    def disconnect(self, chat_id: UUID, connection_id: UUID) -> None:
        connections = self._connections.get(chat_id)

        if connections is None:
            return

        connections.pop(connection_id, None)

        if not connections:
            del self._connections[chat_id]

    def publish(self, chat_id: UUID, message: str) -> None:
        connections = self._connections.get(chat_id)

        if not connections:
            return

        for queue in connections.values():
            try:
                queue.put_nowait(message)
            except QueueFull:
                # Политика переполнения требует отдельного решения.
                pass
