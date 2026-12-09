from dishka import AsyncContainer, make_async_container
from dishka.integrations.fastapi import FastapiProvider

from chat.providers import ChatAuthProvider, ChatRepositoryProvider, ChatServiceProvider
from core.bootstrap.providers import (
    ConfigProvider,
    DatabaseProvider,
    EventProvider,
    SecurityProvider,
)
from core.config import Config


def create_container(config: Config) -> AsyncContainer:
    return make_async_container(
        ConfigProvider(),
        DatabaseProvider(),
        SecurityProvider(),
        EventProvider(),
        ChatRepositoryProvider(),
        ChatServiceProvider(),
        ChatAuthProvider(),
        FastapiProvider(),
        context={Config: config},
    )
