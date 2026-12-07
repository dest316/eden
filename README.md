# Eden

## Development checks

Install development dependencies and the Git pre-commit hook:

```sh
uv sync --locked
uv run pre-commit install
```

The hook runs Ruff lint fixes, formatting, and the tests that don't need services,
using the versions in `uv.lock`.
If a hook changes files, review and stage the changes before retrying the commit.
Run checks manually with:

```sh
uv run ruff check .
uv run ruff format --check .
uv run pre-commit run --all-files
uv run pytest
```

### Endpoint integration tests

The integration suite starts its own app server on a loopback port. It needs
disposable PostgreSQL 17 and Redis 8 instances; it does not use the development
app or its `.env`. Let Docker assign available loopback ports:

```sh
docker run --rm -d --name eden-test-postgres -p 127.0.0.1::5432 \
  -e POSTGRES_PASSWORD=eden_test_only postgres:17
docker run --rm -d --name eden-test-redis -p 127.0.0.1::6379 redis:8-alpine
```

Check that PostgreSQL reports `accepting connections` before running the tests:

```sh
docker exec eden-test-postgres pg_isready -h 127.0.0.1 -U postgres
```

In the same shell, read the assigned ports and run the suite:

```sh
postgres_address=$(docker port eden-test-postgres 5432/tcp)
redis_address=$(docker port eden-test-redis 6379/tcp)
export EDEN_TEST_POSTGRES_DSN="postgresql://postgres:eden_test_only@${postgres_address}/postgres"
export EDEN_TEST_REDIS_PORT="${redis_address##*:}"
uv run pytest -m integration
# Or run both the fast tests and integration tests:
uv run pytest -m ""
docker stop eden-test-postgres eden-test-redis
```

The PostgreSQL role needs permission to create a database. The suite creates a
uniquely named database, applies `alembic upgrade head`, and drops it on teardown.

## API errors

Service and authentication exceptions are translated to HTTP responses by the
explicit mapping in `src/chat/exception_handlers.py`, registered in `src/main.py`.
Responses use `{"detail": "..."}` with a fixed public message. Authentication
errors return 401 with `WWW-Authenticate: Bearer`; forbidden actions return 403,
missing entities 404, existing logins 409, and revoked invitations 410.
Unexpected exceptions retain the default server-error behavior.

## Run with Docker Compose

Copy `example.env` to `.env` and set `POSTGRES_PASSWORD` and
`CHAT__SECRET_KEY` to your own values. If you already have a `.env`, add the
`POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_DB` settings from the example.
Use a URL-safe database password (for example, a random hexadecimal string),
because Compose includes it in the database connection URL.

```sh
docker compose up --build -d
```

The app is available at `http://localhost:8000` (API documentation at `/docs`).
Set `APP_PORT` in `.env` to change the host port. Both services join the explicitly
defined `eden` bridge network. PostgreSQL is reachable as `database:5432` within
the network, and its data is stored in the `postgres_data` volume.

Compose builds the app, waits for PostgreSQL to be healthy, and runs
`alembic upgrade head` before starting Uvicorn. The container's database URL is
derived from the `POSTGRES_*` settings and overrides `CORE__DATABASE_DSN` in `.env`.

```sh
docker compose logs -f app
docker compose down
```

`docker compose down` preserves the database volume. Adding `--volumes` deletes
the database data.

## Database migrations

Alembic configuration is in `alembic.ini`, and all migrations live in the root
`migrations/` directory. The initial revision creates the tables defined by the
SQLAlchemy models.

After changing the models, generate a migration against a running development
database using the project source mounted into a temporary app container:

```sh
docker compose run --rm --user "$(id -u):$(id -g)" \
  -v "$PWD/migrations:/app/migrations" \
  -v "$PWD/src:/app/src:ro" \
  app alembic revision --autogenerate -m "describe the schema change"
```

Review the generated migration before applying it:

```sh
docker compose run --rm app alembic upgrade head
```

Rebuild the image after creating migrations so they are included in deployments.
For local Alembic commands, run `uv sync`, set `CORE__DATABASE_DSN` to a reachable
PostgreSQL URL with the `postgresql+asyncpg` driver, and use
`uv run alembic upgrade head` or `uv run alembic revision --autogenerate -m "..."`.
Local migration commands only require the database setting.
