from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock, call
from uuid import uuid4

import pytest

from chat.dto import CurrentUser
from chat.exceptions.common import EntityNotFoundError, ForbiddenError, LinkExpiredError
from chat.repositories import ChatRepository, InvitationLinkRepository, RoleRepository
from chat.services import InvitationLinkService

pytestmark = pytest.mark.asyncio


@pytest.fixture
def invitations(uow):
    user_id = uuid4()
    links = Mock(spec=InvitationLinkRepository)
    chats = Mock(spec=ChatRepository)
    roles = Mock(spec=RoleRepository)
    service = InvitationLinkService(links, chats, roles, CurrentUser(id=user_id), uow)
    return SimpleNamespace(
        service=service, links=links, chats=chats, roles=roles, user_id=user_id, chat_id=uuid4()
    )


async def test_issue_revokes_previous_link_before_adding_new_link(invitations, monkeypatch):
    monkeypatch.setattr(
        "chat.services.invitation_link.secrets.token_urlsafe", lambda _: "new-token"
    )
    invitations.roles.is_admin.return_value = True
    invitations.links.set_revoked.return_value = False

    link = await invitations.service.issue(invitations.chat_id)
    assert link is invitations.links.add.return_value
    invitations.roles.is_admin.assert_awaited_once_with(invitations.user_id, invitations.chat_id)
    assert invitations.links.method_calls == [
        call.set_revoked(invitations.chat_id),
        call.add(user_id=invitations.user_id, chat_id=invitations.chat_id, token="new-token"),
    ]


@pytest.mark.parametrize("operation", ["issue", "revoke"])
async def test_only_admins_can_change_links(invitations, operation):
    invitations.roles.is_admin.return_value = False

    with pytest.raises(ForbiddenError):
        await getattr(invitations.service, operation)(invitations.chat_id)
    assert invitations.links.method_calls == []


@pytest.mark.parametrize("active_link", [True, False])
async def test_revoke_reports_when_there_is_no_active_link(invitations, active_link):
    invitations.roles.is_admin.return_value = True
    invitations.links.set_revoked.return_value = active_link

    if active_link:
        await invitations.service.revoke(invitations.chat_id)
    else:
        with pytest.raises(EntityNotFoundError):
            await invitations.service.revoke(invitations.chat_id)
    invitations.links.set_revoked.assert_awaited_once_with(invitations.chat_id)


async def test_follow_adds_user_to_the_invited_chat(invitations):
    invitations.links.get_by.return_value = [
        SimpleNamespace(chat_id=invitations.chat_id, revoked_at=None)
    ]
    assert await invitations.service.follow("token") == invitations.chat_id
    invitations.links.get_by.assert_awaited_once_with("token", "token")
    invitations.chats.add_user.assert_awaited_once_with(invitations.user_id, invitations.chat_id)


@pytest.mark.parametrize("revoked", [True, False])
async def test_follow_rejects_missing_or_revoked_tokens(invitations, revoked):
    invitations.links.get_by.return_value = (
        [SimpleNamespace(revoked_at=datetime(2026, 1, 1, tzinfo=UTC))] if revoked else []
    )
    with pytest.raises(LinkExpiredError if revoked else EntityNotFoundError):
        await invitations.service.follow("token")
    invitations.chats.add_user.assert_not_awaited()
