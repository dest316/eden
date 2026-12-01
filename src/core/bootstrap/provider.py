from collections.abc import AsyncGenerator
from datetime import timedelta

from dishka import Provider, Scope, make_async_container, provide
from dishka.integrations.fastapi import FastapiProvider
from fastapi import Request
from redis.asyncio import Redis
from redis.asyncio.client import PubSub
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from chat.dto import CurrentUser
from chat.repositories import (
    ChatRepository,
    InvitationLinkRepository,
    MessageRepository,
    RoleRepository,
    UserRepository,
)
from chat.services import AuthService, ChatService, InvitationLinkService, MessageService
from core.config import Config
from core.events.queue.redis.publisher import RedisListener, RedisPublisher
from core.events.queue.stream_manager import StreamManager
from core.security.password_hasher import PasswordHasher
from core.security.token_manager import (
    InvalidTokenError,
    TokenExpiredError,
    TokenManager,
    UnauthorizedError,
)
from core.unit_of_work import UnitOfWork


class CustomProvider(Provider):
    @provide(scope=Scope.APP)
    def get_config(self) -> Config:
        return Config()  # type: ignore

    @provide(scope=Scope.APP)
    async def get_db_engine(self, config: Config) -> AsyncGenerator[AsyncEngine]:
        engine = create_async_engine(config.core.database_dsn.get_secret_value())
        yield engine
        await engine.dispose()

    @provide(scope=Scope.APP)
    def get_db_sessionmaker(self, engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
        return async_sessionmaker(engine, expire_on_commit=False, autobegin=False)

    @provide(scope=Scope.REQUEST)
    async def get_db_session(
        self, sessionmaker: async_sessionmaker[AsyncSession]
    ) -> AsyncGenerator[AsyncSession]:
        async with sessionmaker() as session:
            yield session

    @provide(scope=Scope.APP)
    def get_password_hasher(self) -> PasswordHasher:
        return PasswordHasher()

    @provide(scope=Scope.APP)
    def get_token_manager(self, config: Config) -> TokenManager:
        return TokenManager(
            config.chat.secret_key.get_secret_value(),
            timedelta(seconds=config.chat.jwt_access_ttl),
            timedelta(seconds=config.chat.jwt_refresh_ttl),
        )

    @provide(scope=Scope.REQUEST)
    def get_auth_repo(self, session: AsyncSession) -> UserRepository:
        return UserRepository(session)

    @provide(scope=Scope.REQUEST)
    def get_chat_repo(self, session: AsyncSession) -> ChatRepository:
        return ChatRepository(session)

    @provide(scope=Scope.REQUEST)
    def get_invitation_link_repo(self, session: AsyncSession) -> InvitationLinkRepository:
        return InvitationLinkRepository(session)

    @provide(scope=Scope.REQUEST)
    def get_role_repo(self, session: AsyncSession) -> RoleRepository:
        return RoleRepository(session)

    @provide(scope=Scope.REQUEST)
    def get_message_repo(self, session: AsyncSession) -> MessageRepository:
        return MessageRepository(session)

    @provide(scope=Scope.REQUEST)
    def get_uow(self, session: AsyncSession) -> UnitOfWork:
        return UnitOfWork(session)

    @provide(scope=Scope.REQUEST)
    async def get_auth_service(
        self,
        user_repo: UserRepository,
        password_hasher: PasswordHasher,
        token_manager: TokenManager,
        uow: UnitOfWork,
    ) -> AuthService:
        return AuthService(user_repo, password_hasher, token_manager, uow)

    @provide(scope=Scope.REQUEST)
    async def get_chat_service(
        self, chat_repo: ChatRepository, current_user: CurrentUser, uow: UnitOfWork
    ) -> ChatService:
        return ChatService(chat_repo=chat_repo, current_user=current_user, uow=uow)

    @provide(scope=Scope.REQUEST)
    async def get_invitation_link_service(
        self,
        chat_repo: ChatRepository,
        role_repo: RoleRepository,
        invitation_link_repo: InvitationLinkRepository,
        current_user: CurrentUser,
        uow: UnitOfWork,
    ) -> InvitationLinkService:
        return InvitationLinkService(
            invitation_link_repo=invitation_link_repo,
            chat_repo=chat_repo,
            role_repo=role_repo,
            current_user=current_user,
            uow=uow,
        )

    @provide(scope=Scope.REQUEST)
    async def get_current_user(self, request: Request, token_manager: TokenManager) -> CurrentUser:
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

    @provide(scope=Scope.APP)
    async def get_redis_client(self, config: Config) -> AsyncGenerator[Redis]:
        password = config.core.redis.password or None
        if password is not None:
            password = password.get_secret_value()
        client = Redis(
            **config.core.redis.model_dump(exclude={"password"}),
            password=password,
            decode_responses=True,
        )
        yield client
        await client.close()

    @provide(scope=Scope.APP)
    async def get_redis_pubsub_manager(self, redis: Redis) -> AsyncGenerator[PubSub]:
        pubsub = redis.pubsub()
        await pubsub.psubscribe("chat:*:messages")
        yield pubsub
        await pubsub.aclose()

    @provide(scope=Scope.APP)
    async def get_stream_manager(self) -> StreamManager:
        return StreamManager()

    @provide(scope=Scope.APP)
    def get_redis_listener(
        self,
        redis_consumer: PubSub,
        stream_manager: StreamManager,
    ) -> RedisListener:
        return RedisListener(redis_consumer=redis_consumer, stream_manager=stream_manager)

    @provide(scope=Scope.APP)
    async def get_redis_publisher(self, redis: Redis) -> RedisPublisher:
        return RedisPublisher(redis)

    @provide(scope=Scope.REQUEST)
    async def get_message_service(
        self,
        current_user: CurrentUser,
        role_repo: RoleRepository,
        message_repo: MessageRepository,
        event_publisher: RedisPublisher,
        stream_manager: StreamManager,
        uow: UnitOfWork,
    ) -> MessageService:
        return MessageService(
            current_user=current_user,
            role_repo=role_repo,
            message_repo=message_repo,
            event_publisher=event_publisher,
            stream_manager=stream_manager,
            uow=uow,
        )


container = make_async_container(CustomProvider(), FastapiProvider())
