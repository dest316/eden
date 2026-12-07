import pytest
from pydantic import SecretStr

from core.config import ChatSettings, Config, CoreSettings, EdenSettings, RedisSettings


@pytest.fixture
def test_config() -> Config:
    return Config(
        _env_file=None,  # type: ignore
        chat=ChatSettings(
            secret_key=SecretStr("test-key-used-only-for-testing-123456"),
            jwt_access_ttl=300,
            jwt_refresh_ttl=600,
        ),
        core=CoreSettings(
            database_dsn=SecretStr("postgresql+asyncpg://unused@127.0.0.1/unused"),
            redis=RedisSettings(),
        ),
        eden=EdenSettings(),
    )
