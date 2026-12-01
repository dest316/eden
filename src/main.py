import asyncio
from contextlib import asynccontextmanager, suppress

from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI

from chat.exception_handlers import register_exception_handlers
from chat.routers import auth_router, chat_router, message_router
from core.bootstrap.provider import container
from core.events.queue.redis.publisher import RedisListener


@asynccontextmanager
async def lifespan(app: FastAPI):
    container = app.state.dishka_container

    try:
        listener: RedisListener = await container.get(RedisListener)

        task = asyncio.create_task(
            listener.listen(),
            name="redis-listener",
        )

        try:
            yield
        finally:
            task.cancel()

            with suppress(asyncio.CancelledError):
                await task
    finally:
        await container.close()


app = FastAPI(lifespan=lifespan)
register_exception_handlers(app)

app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(message_router)

setup_dishka(container=container, app=app)
