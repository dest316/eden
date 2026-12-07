from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import jwt
import pytest

from chat.exceptions.common import (
    EntityNotFoundError,
    LoginAlreadyExistsError,
    UniqueConstraintError,
    WrongCredentialsError,
)
from chat.repositories import UserRepository
from chat.services import AuthService
from core.security.password_hasher import PasswordHasher
from core.security.token_manager import (
    InvalidTokenError,
    TokenExpiredError,
    TokenManager,
    TokenPair,
)
from core.types.common import TokenType

TEST_SECRET = "test-key-used-only-for-testing-123456"


@pytest.fixture
def auth(uow):
    user_id = uuid4()
    users = Mock(spec=UserRepository)
    users.add.return_value = user_id
    hasher = Mock(spec=PasswordHasher)
    hasher.hash.return_value = "hashed-password"
    tokens = Mock(spec=TokenManager)
    tokens.create_access_token.return_value = "access"
    tokens.create_refresh_token.return_value = "refresh"
    service = AuthService(users, hasher, tokens, uow)
    return SimpleNamespace(service=service, users=users, hasher=hasher, tokens=tokens, id=user_id)


@pytest.mark.asyncio
async def test_signup_hashes_password_and_issues_tokens(auth):
    assert await auth.service.signup("login", "nickname", "secret") == TokenPair(
        "access", "refresh"
    )
    auth.hasher.hash.assert_called_once_with("secret")
    auth.users.add.assert_awaited_once_with(
        login="login", nickname="nickname", hashed_password="hashed-password"
    )
    auth.tokens.create_access_token.assert_called_once_with(auth.id)
    auth.tokens.create_refresh_token.assert_called_once_with(auth.id)


@pytest.mark.asyncio
async def test_signup_translates_a_duplicate_login(auth):
    auth.users.add.side_effect = UniqueConstraintError
    with pytest.raises(LoginAlreadyExistsError):
        await auth.service.signup("login", "nickname", "secret")
    assert auth.tokens.method_calls == []


@pytest.mark.asyncio
async def test_login_verifies_password_and_issues_tokens_for_the_user(auth):
    auth.users.get_by.return_value = SimpleNamespace(id=auth.id, hashed_pass="hashed-password")
    auth.hasher.verify.return_value = True
    assert await auth.service.login("login", "secret") == TokenPair("access", "refresh")
    auth.users.get_by.assert_awaited_once_with("login", "login")
    auth.hasher.verify.assert_called_once_with("secret", "hashed-password")
    auth.tokens.create_access_token.assert_called_once_with(auth.id)
    auth.tokens.create_refresh_token.assert_called_once_with(auth.id)


@pytest.mark.asyncio
async def test_login_rejects_an_unknown_user(auth):
    auth.users.get_by.return_value = None
    with pytest.raises(EntityNotFoundError):
        await auth.service.login("unknown", "secret")
    auth.hasher.verify.assert_not_called()
    assert auth.tokens.method_calls == []


@pytest.mark.asyncio
async def test_login_rejects_the_wrong_password(auth):
    auth.users.get_by.return_value = SimpleNamespace(id=auth.id, hashed_pass="hashed-password")
    auth.hasher.verify.return_value = False
    with pytest.raises(WrongCredentialsError):
        await auth.service.login("login", "incorrect")
    assert auth.tokens.method_calls == []


@pytest.fixture
def token_manager():
    return TokenManager(TEST_SECRET, timedelta(minutes=5), timedelta(days=1))


@pytest.mark.parametrize(
    ("token_type", "expected_ttl"),
    [(TokenType.ACCESS, timedelta(minutes=5)), (TokenType.REFRESH, timedelta(days=1))],
)
def test_tokens_preserve_the_subject_type_and_lifetime(token_manager, token_type, expected_ttl):
    user_id = uuid4()
    if token_type is TokenType.ACCESS:
        token = token_manager.create_access_token(user_id)
        payload = token_manager.decode_access_token(token)
    else:
        token = token_manager.create_refresh_token(user_id)
        payload = token_manager.decode_refresh_token(token)

    assert payload.sub == user_id
    assert payload.type == token_type
    assert payload.expires_at - payload.issued_at == expected_ttl


def test_tokens_cannot_be_used_as_the_other_token_type(token_manager):
    user_id = uuid4()
    with pytest.raises(InvalidTokenError):
        token_manager.decode_access_token(token_manager.create_refresh_token(user_id))
    with pytest.raises(InvalidTokenError):
        token_manager.decode_refresh_token(token_manager.create_access_token(user_id))


def test_expired_tokens_get_the_domain_error():
    manager = TokenManager(TEST_SECRET, timedelta(seconds=-10), timedelta(days=1))
    with pytest.raises(TokenExpiredError):
        manager.decode_access_token(manager.create_access_token(uuid4()))


@pytest.mark.parametrize("defect", ["format", "signature", "missing claim", "invalid subject"])
def test_invalid_tokens_get_the_domain_error(token_manager, defect):
    valid_token = token_manager.create_access_token(uuid4())
    claims = jwt.decode(valid_token, TEST_SECRET, algorithms=["HS256"])
    secret = TEST_SECRET
    if defect == "signature":
        secret = "different-key-used-only-for-testing"
    elif defect == "missing claim":
        del claims["iat"]
    elif defect == "invalid subject":
        claims["sub"] = "not-a-uuid"
    token = "not-a-jwt" if defect == "format" else jwt.encode(claims, secret, algorithm="HS256")
    with pytest.raises(InvalidTokenError):
        token_manager.decode_access_token(token)
