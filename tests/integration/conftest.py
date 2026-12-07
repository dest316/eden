import asyncio
import os
import socket
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from uuid import uuid4

import asyncpg
import httpx
import pytest
import pytest_asyncio
import uvicorn
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.engine import make_url

from core.config import Config, CoreSettings, RedisSettings
from main import create_app

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def redis_port() -> int:
    port = os.environ.get("EDEN_TEST_REDIS_PORT")
    if not port:
        pytest.fail("Set EDEN_TEST_REDIS_PORT to the loopback port of a disposable Redis server")
    return int(port)


@pytest.fixture(scope="session")
def database_dsn(redis_port: int) -> Iterator[str]:
    admin_dsn = os.environ.get("EDEN_TEST_POSTGRES_DSN")
    if not admin_dsn:
        pytest.fail("Set EDEN_TEST_POSTGRES_DSN to a disposable PostgreSQL server's admin DSN")

    database = f"eden_test_{uuid4().hex}"
    url = make_url(admin_dsn).set(database=database)
    test_dsn = url.render_as_string(hide_password=False)
    migration_dsn = url.set(drivername="postgresql+asyncpg").render_as_string(hide_password=False)

    async def execute_admin(statement: str) -> None:
        connection = await asyncpg.connect(admin_dsn, timeout=5)
        try:
            await connection.execute(statement, timeout=10)
        finally:
            await connection.close()

    asyncio.run(execute_admin(f'CREATE DATABASE "{database}"'))
    try:
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=PROJECT_ROOT,
            env={**os.environ, "CORE__DATABASE_DSN": migration_dsn},
            check=True,
            timeout=30,
        )
        yield test_dsn
    finally:
        asyncio.run(execute_admin(f'DROP DATABASE "{database}"'))


@pytest_asyncio.fixture
async def clean_database(database_dsn: str) -> AsyncIterator[str]:
    yield database_dsn
    connection = await asyncpg.connect(database_dsn, timeout=5)
    try:
        await connection.execute(
            'TRUNCATE "user", chat, chat_participants, invitation_link, message', timeout=10
        )
    finally:
        await connection.close()


@pytest.fixture
def app(test_config: Config, clean_database: str, redis_port: int) -> FastAPI:
    test_config.core = CoreSettings(
        database_dsn=SecretStr(
            make_url(clean_database)
            .set(drivername="postgresql+asyncpg")
            .render_as_string(hide_password=False)
        ),
        redis=RedisSettings(host="127.0.0.1", port=redis_port),
    )
    return create_app(test_config)


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    # A real socket lets the client consume SSE incrementally and disconnect.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(app, lifespan="on", log_config=None, access_log=False)
        )
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(5):
                while not server.started:
                    if task.done():
                        await task
                        pytest.fail("The test server exited before starting")
                    await asyncio.sleep(0.01)

            async with httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=5
            ) as http_client:
                yield http_client
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, timeout=5)
