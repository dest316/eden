from dishka import Provider, Scope, from_context

from core.config import Config


class ConfigProvider(Provider):
    config = from_context(Config, scope=Scope.APP)
