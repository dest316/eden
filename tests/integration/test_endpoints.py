import asyncio
import json
from uuid import uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chat.repositories import UserRepository
from core.events.queue.stream_manager import StreamManager
from core.unit_of_work import UnitOfWork

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


def credentials(login: str) -> dict[str, str]:
    return {"login": login, "password": "test-password"}


async def signup(client: httpx.AsyncClient, login: str) -> dict[str, str]:
    response = await client.post("/auth/signup", json={**credentials(login), "nickname": login})
    assert response.status_code == 200, response.text
    tokens = response.json()
    assert tokens["access_token"]
    assert tokens["refresh_token"]
    return tokens


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def create_chat(client: httpx.AsyncClient, headers: dict[str, str], name="test chat") -> dict:
    response = await client.post("/chat", json={"name": name}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["chat"]


async def test_signup_login_and_credentials_errors(client):
    signup_tokens = await signup(client, "alice")
    response = await client.post("/auth/login", json=credentials("alice"))
    assert response.status_code == 200
    login_tokens = response.json()
    assert login_tokens["refresh_token"]

    for token in (signup_tokens["access_token"], login_tokens["access_token"]):
        response = await client.get("/chat", headers=bearer(token))
        assert response.status_code == 200
        assert response.json() == {"data": []}

    duplicate = await client.post("/auth/signup", json={**credentials("alice"), "nickname": "new"})
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": "Login already exists"}
    assert (await client.post("/auth/login", json=credentials("alice"))).status_code == 200

    unknown = await client.post("/auth/login", json=credentials("missing"))
    assert unknown.status_code == 404
    wrong = await client.post("/auth/login", json={**credentials("alice"), "password": "wrong"})
    assert wrong.status_code == 401
    assert wrong.headers["www-authenticate"] == "Bearer"
    refresh = await client.get("/chat", headers=bearer(login_tokens["refresh_token"]))
    assert refresh.status_code == 401


async def test_failed_transaction_rolls_back_a_flushed_write(client, app):
    session_factory = await app.state.dishka_container.get(async_sessionmaker[AsyncSession])

    class AbortTransaction(Exception):
        pass

    async with session_factory() as session:
        with pytest.raises(AbortTransaction):
            async with UnitOfWork(session).transaction():
                await UserRepository(session).add(
                    login="rolled-back", nickname="Rolled Back", hashed_password="unused"
                )
                raise AbortTransaction

    response = await client.post("/auth/login", json=credentials("rolled-back"))
    assert response.status_code == 404


async def test_chat_creation_and_membership_scoped_listing(client):
    alice = bearer((await signup(client, "alice"))["access_token"])
    bob = bearer((await signup(client, "bob"))["access_token"])
    chat = await create_chat(client, alice, "Alice's chat")
    assert chat["name"] == "Alice's chat"
    assert chat["admin_id"]
    assert chat["created_at"]
    other_chat = await create_chat(client, bob, "Bob's chat")
    assert other_chat["admin_id"] != chat["admin_id"]

    for headers, expected in ((alice, chat), (bob, other_chat)):
        response = await client.get("/chat", headers=headers)
        assert response.status_code == 200
        assert response.json() == {"data": [expected]}


async def test_invitation_lifecycle(client):
    admin = bearer((await signup(client, "admin"))["access_token"])
    guest = bearer((await signup(client, "guest"))["access_token"])
    chat = await create_chat(client, admin)
    payload = {"chat_id": chat["id"]}

    first = await client.post("/chat/issue_link", json=payload, headers=admin)
    assert first.status_code == 200
    first_link = first.json()
    assert first_link["created_by"] == chat["admin_id"]
    assert first_link["chat_id"] == chat["id"]
    assert first_link["revoked_at"] is None

    replacement = await client.post("/chat/issue_link", json=payload, headers=admin)
    assert replacement.status_code == 200
    token = replacement.json()["token"]
    assert token != first_link["token"]
    old_link = await client.post(f"/chat/invite/{first_link['token']}", headers=guest)
    assert old_link.status_code == 410

    for _ in range(2):
        joined = await client.post(f"/chat/invite/{token}", headers=guest)
        assert joined.status_code == 200
        assert joined.json() == payload
    assert (await client.get("/chat", headers=guest)).json() == {"data": [chat]}

    for route in ("/chat/issue_link", "/chat/revoke_link"):
        denied = await client.post(route, json=payload, headers=guest)
        assert denied.status_code == 403
    revoked = await client.post("/chat/revoke_link", json=payload, headers=admin)
    assert revoked.status_code == 200
    assert revoked.json() == {"status": "OK"}
    assert (await client.post(f"/chat/invite/{token}", headers=guest)).status_code == 410
    assert (await client.post("/chat/revoke_link", json=payload, headers=admin)).status_code == 404
    assert (await client.post("/chat/invite/unknown-token", headers=guest)).status_code == 404


async def test_message_history_and_posting(client):
    member = bearer((await signup(client, "member"))["access_token"])
    outsider = bearer((await signup(client, "outsider"))["access_token"])
    chat = await create_chat(client, member)
    chat_query = {"chat_id": chat["id"]}

    empty = await client.get("/message", headers=member, params=chat_query)
    assert empty.status_code == 200
    assert empty.json() == {"cursor": None, "messages": []}
    denied = await client.get("/message", headers=outsider, params=chat_query)
    assert denied.status_code == 403

    payload = {**chat_query, "content": "original", "reply_to_message_id": None}
    assert (await client.post("/message", json=payload, headers=outsider)).status_code == 403
    posted = await client.post("/message", json=payload, headers=member)
    assert posted.status_code == 200
    assert posted.json() == {"status": "ok"}
    history = await client.get("/message", headers=member, params=chat_query)
    assert history.status_code == 200
    (original,) = history.json()["messages"]

    other_chat = await create_chat(client, member, "Other chat")
    other = await client.post(
        "/message", json={**payload, "chat_id": other_chat["id"]}, headers=member
    )
    assert other.status_code == 200
    for number in range(20):
        posted = await client.post(
            "/message",
            json={**payload, "content": f"reply {number}", "reply_to_message_id": original["id"]},
            headers=member,
        )
        assert posted.status_code == 200, posted.text

    history = await client.get("/message", headers=member, params=chat_query)
    assert history.status_code == 200
    body = history.json()
    messages = body["messages"]
    assert [message["content"] for message in messages] == [
        f"reply {number}" for number in reversed(range(20))
    ]
    for message in messages:
        assert message["chat_id"] == chat["id"]
        assert message["sender_id"] == chat["admin_id"]
        assert message["reply_to_message_id"] == original["id"]
    assert body["cursor"] == {"id": messages[-1]["id"], "created_at": messages[-1]["created_at"]}


async def test_message_stream_delivers_the_chat_event_and_disconnects(client, app, monkeypatch):
    member = bearer((await signup(client, "member"))["access_token"])
    subscribed_chat = await create_chat(client, member)
    other_chat = await create_chat(client, member)
    manager = await app.state.dishka_container.get(StreamManager)
    subscribed = asyncio.Event()
    disconnected = asyncio.Event()
    connect = manager.connect
    disconnect = manager.disconnect

    def observe_connect(chat_id):
        connection = connect(chat_id)
        subscribed.set()
        return connection

    def observe_disconnect(chat_id, connection_id):
        disconnect(chat_id, connection_id)
        disconnected.set()

    monkeypatch.setattr(manager, "connect", observe_connect)
    monkeypatch.setattr(manager, "disconnect", observe_disconnect)

    async with asyncio.timeout(5):
        async with client.stream(
            "GET", "/message/stream", params={"chat_id": subscribed_chat["id"]}, headers=member
        ) as stream:
            assert stream.status_code == 200
            assert stream.headers["content-type"].startswith("text/event-stream")
            await subscribed.wait()

            for chat in (other_chat, subscribed_chat):
                response = await client.post(
                    "/message",
                    json={
                        "chat_id": chat["id"],
                        "content": chat["id"],
                        "reply_to_message_id": None,
                    },
                    headers=member,
                )
                assert response.status_code == 200, response.text

            event = {}
            async for line in stream.aiter_lines():
                if not line and event:
                    break
                if not line or line.startswith(":"):
                    continue
                field, _, value = line.partition(":")
                event[field] = value.lstrip()

            assert event["event"] == "message.created"
            payload = json.loads(event["data"])
            history = await client.get(
                "/message", headers=member, params={"chat_id": subscribed_chat["id"]}
            )
            assert history.status_code == 200
            assert [payload] == history.json()["messages"]

        await disconnected.wait()


async def test_message_stream_rejects_non_members_before_opening(client):
    member = bearer((await signup(client, "member"))["access_token"])
    outsider = bearer((await signup(client, "outsider"))["access_token"])
    chat = await create_chat(client, member)
    async with client.stream(
        "GET", "/message/stream", params={"chat_id": chat["id"]}, headers=outsider
    ) as response:
        assert response.status_code == 403
        await response.aread()
        assert response.json() == {"detail": "Forbidden"}


CHAT_ID = str(uuid4())


@pytest.mark.parametrize(
    ("method", "path", "body", "params"),
    [
        ("POST", "/chat", {"name": "chat"}, None),
        ("GET", "/chat", None, None),
        ("POST", "/chat/issue_link", {"chat_id": CHAT_ID}, None),
        ("POST", "/chat/revoke_link", {"chat_id": CHAT_ID}, None),
        ("POST", "/chat/invite/token", None, None),
        (
            "POST",
            "/message",
            {"chat_id": CHAT_ID, "content": "hi", "reply_to_message_id": None},
            None,
        ),
        ("GET", "/message", None, {"chat_id": CHAT_ID}),
        ("GET", "/message/stream", None, {"chat_id": CHAT_ID}),
    ],
)
async def test_protected_routes_require_authentication(client, method, path, body, params):
    for headers in ({}, bearer("invalid-token")):
        response = await client.request(method, path, headers=headers, json=body, params=params)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"


async def test_validation_errors_use_the_api_contract(client):
    for route in ("/auth/signup", "/auth/login"):
        response = await client.post(route, json={})
        assert response.status_code == 422

    headers = bearer((await signup(client, "member"))["access_token"])
    response = await client.get("/message", headers=headers, params={"chat_id": "not-a-uuid"})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["query", "chat_id"]
