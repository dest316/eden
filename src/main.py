import logging
from contextlib import asynccontextmanager

from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI

from chat.exception_handlers import register_exception_handlers
from chat.routers import auth_router, chat_router, message_router
from core.bootstrap.container import create_container
from core.config import Config
from core.events.queue.redis.publisher import RedisListener


@asynccontextmanager
async def lifespan(app: FastAPI):
    container = app.state.dishka_container

    try:
        listener: RedisListener = await container.get(RedisListener)
        await listener.start()

        try:
            yield
        finally:
            await listener.stop()
    finally:
        await container.close()


def create_app(config: Config | None = None) -> FastAPI:
    if config is None:
        config = Config()  # type: ignore[call-arg]

    logging.basicConfig(
        level=config.chat.log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    container = create_container(config)
    app = FastAPI(lifespan=lifespan)
    register_exception_handlers(app)
    app.include_router(auth_router)
    app.include_router(chat_router)
    app.include_router(message_router)
    setup_dishka(container=container, app=app)
    return app
