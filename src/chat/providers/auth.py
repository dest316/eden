from dishka import Provider, Scope, provide
from fastapi import Request

from chat.dto import CurrentUser
from core.security.token_manager import (
    InvalidTokenError,
    TokenExpiredError,
    TokenManager,
    UnauthorizedError,
)


class ChatAuthProvider(Provider):
    scope = Scope.REQUEST

    @provide
    def get_current_user(self, request: Request, token_manager: TokenManager) -> CurrentUser:
        authorization = request.headers.get("Authorization")

        if authorization is None:
            raise UnauthorizedError

        scheme, _, token = authorization.partition(" ")

        if scheme.lower() != "bearer" or not token:
            raise UnauthorizedError

        try:
            payload = token_manager.decode_access_token(token)
        except (InvalidTokenError, TokenExpiredError) as exc:
            raise UnauthorizedError from exc

        return CurrentUser(id=payload.sub)
