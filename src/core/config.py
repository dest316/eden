from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class EdenSettings(BaseModel):
    api_key: SecretStr = Field(default=SecretStr("sixseven"))


class ChatSettings(BaseModel):
    secret_key: SecretStr
    jwt_access_ttl: int
    jwt_refresh_ttl: int
    log_level: str = Field(default="INFO")


class RedisSettings(BaseModel):
    host: str = Field(default="localhost")
    port: int = Field(default=6379)
    username: str | None = Field(default=None)
    password: SecretStr | None = Field(default=None)


class CoreSettings(BaseModel):
    database_dsn: SecretStr
    redis: RedisSettings


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_nested_delimiter="__", extra="ignore")

    chat: ChatSettings
    core: CoreSettings
    eden: EdenSettings
