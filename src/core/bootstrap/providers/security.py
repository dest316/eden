from datetime import timedelta

from dishka import Provider, Scope, provide

from core.config import Config
from core.security.password_hasher import PasswordHasher
from core.security.token_manager import TokenManager


class SecurityProvider(Provider):
    scope = Scope.APP

    password_hasher = provide(PasswordHasher)

    @provide
    def get_token_manager(self, config: Config) -> TokenManager:
        return TokenManager(
            config.chat.secret_key.get_secret_value(),
            timedelta(seconds=config.chat.jwt_access_ttl),
            timedelta(seconds=config.chat.jwt_refresh_ttl),
        )
