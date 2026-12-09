from dishka import Provider, Scope, provide

from chat.repositories import (
    ChatRepository,
    InvitationLinkRepository,
    MessageRepository,
    RoleRepository,
    UserRepository,
)


class ChatRepositoryProvider(Provider):
    scope = Scope.REQUEST

    user_repo = provide(UserRepository)
    chat_repo = provide(ChatRepository)
    invitation_link_repo = provide(InvitationLinkRepository)
    role_repo = provide(RoleRepository)
    message_repo = provide(MessageRepository)
