from contextlib import aclosing
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter
from sse_starlette.event import ServerSentEvent
from sse_starlette.sse import EventSourceResponse

from chat.schemas.message import Cursor, GetLastMessagesResponse, UserMessageRead, UserMessageWrite
from chat.services.message import MessageService

router = APIRouter(prefix="/message", route_class=DishkaRoute)


@router.post("")
async def new_message(message: UserMessageWrite, message_service: FromDishka[MessageService]):
    await message_service.send_message(**message.model_dump())
    return {"status": "ok"}  # Возвращать более информативное тело


@router.get("")
async def get_n_last(
    chat_id: UUID, message_service: FromDishka[MessageService]
) -> GetLastMessagesResponse:
    messages = await message_service.get_last_messages(chat_id)
    cursor = Cursor(id=messages[-1].id, created_at=messages[-1].created_at) if messages else None
    return GetLastMessagesResponse(
        cursor=cursor,
        messages=[UserMessageRead.model_validate(m, from_attributes=True) for m in messages],
    )


@router.get(
    "/stream",
    response_class=EventSourceResponse,
    responses={
        200: {
            "description": "Real-time chat message events",
            "content": {
                "text/event-stream": {
                    "schema": {"type": "string"},
                },
            },
        },
    },
)
async def stream(chat_id: UUID, message_service: FromDishka[MessageService]) -> EventSourceResponse:
    events = await message_service.listen(chat_id)

    async def event_generator():
        async with aclosing(events):
            async for event in events:
                yield ServerSentEvent(event="message.created", data=event)

    return EventSourceResponse(event_generator(), ping=15)
