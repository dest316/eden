from dishka import Provider, Scope, provide

from chat.services import (
    AuthService,
    ChatService,
    InvitationLinkService,
    MessageService,
)


class ChatServiceProvider(Provider):
    scope = Scope.REQUEST

    auth_service = provide(AuthService)
    chat_service = provide(ChatService)
    invitation_link_service = provide(InvitationLinkService)
    message_service = provide(MessageService)
