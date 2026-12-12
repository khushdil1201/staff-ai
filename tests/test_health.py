import asyncio
from collections.abc import Callable
from unittest.mock import AsyncMock

import httpx
import pytest
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

import staffai.api.routes.health as health
import staffai.infrastructure.redis as redis_infrastructure
import staffai.main as main
from staffai.core.config import get_settings


@pytest.fixture
def client() -> Callable[[str], httpx.Response]:
    def get(path: str) -> httpx.Response:
        async def make_request() -> httpx.Response:
            transport = httpx.ASGITransport(app=main.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as api:
                return await api.get(path)

        return asyncio.run(make_request())

    return get


def test_health_is_independent_of_dependencies(
    client: Callable[[str], httpx.Response], monkeypatch: pytest.MonkeyPatch
) -> None:
    database_check = AsyncMock(side_effect=AssertionError("database probe must not run"))
    redis_check = AsyncMock(side_effect=AssertionError("Redis probe must not run"))
    monkeypatch.setattr(health, "check_database", database_check)
    monkeypatch.setattr(health, "check_redis", redis_check)

    response = client("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    database_check.assert_not_awaited()
    redis_check.assert_not_awaited()


@pytest.mark.parametrize(
    ("database_ready", "redis_ready", "status_code", "status"),
    [
        (True, True, 200, "ready"),
        (False, True, 503, "not_ready"),
        (True, False, 503, "not_ready"),
        (False, False, 503, "not_ready"),
    ],
)
def test_readiness_requires_both_dependencies(
    client: Callable[[str], httpx.Response],
    monkeypatch: pytest.MonkeyPatch,
    database_ready: bool,
    redis_ready: bool,
    status_code: int,
    status: str,
) -> None:
    monkeypatch.setattr(health, "check_database", AsyncMock(return_value=database_ready))
    monkeypatch.setattr(health, "check_redis", AsyncMock(return_value=redis_ready))

    response = client("/ready")

    assert response.status_code == status_code
    assert response.json() == {
        "status": status,
        "checks": {
            "database": "ok" if database_ready else "unavailable",
            "redis": "ok" if redis_ready else "unavailable",
        },
    }


@pytest.mark.parametrize("dependency", ["database", "redis"])
def test_readiness_does_not_expose_dependency_errors(
    client: Callable[[str], httpx.Response],
    monkeypatch: pytest.MonkeyPatch,
    dependency: str,
) -> None:
    database_check = health.check_database
    redis_check = health.check_redis

    if dependency == "database":
        monkeypatch.setattr(health, "check_database", database_check)
        monkeypatch.setattr(health, "check_redis", AsyncMock(return_value=True))

        def raise_database_error() -> None:
            raise SQLAlchemyError("postgres-secret")

        monkeypatch.setattr(health, "get_engine", raise_database_error)
    else:

        class FailedRedis:
            async def ping(self) -> None:
                raise RedisError("redis-secret")

        monkeypatch.setattr(health, "check_database", AsyncMock(return_value=True))
        monkeypatch.setattr(health, "check_redis", redis_check)
        monkeypatch.setattr(health, "get_redis_client", lambda: FailedRedis())

    response = client("/ready")

    assert response.status_code == 503
    assert "secret" not in response.text


class ReadyConnection:
    def __init__(self, slow: bool) -> None:
        self.slow = slow

    async def __aenter__(self) -> "ReadyConnection":
        if self.slow:
            await asyncio.sleep(0.05)
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def execute(self, _statement: object) -> "ReadyResult":
        return ReadyResult()


class ReadyResult:
    def scalar_one(self) -> int:
        return 1


class ReadyEngine:
    def __init__(self, slow: bool) -> None:
        self.slow = slow

    def connect(self) -> ReadyConnection:
        return ReadyConnection(self.slow)


class ReadyRedis:
    def __init__(self, slow: bool) -> None:
        self.slow = slow

    async def ping(self) -> bool:
        if self.slow:
            await asyncio.sleep(0.05)
        return True


@pytest.mark.parametrize("dependency", ["database", "redis"])
def test_readiness_times_out_a_slow_dependency(
    client: Callable[[str], httpx.Response],
    monkeypatch: pytest.MonkeyPatch,
    dependency: str,
) -> None:
    monkeypatch.setattr(get_settings(), "HEALTH_CHECK_TIMEOUT", 0.01)
    monkeypatch.setattr(health, "get_engine", lambda: ReadyEngine(dependency == "database"))
    monkeypatch.setattr(health, "get_redis_client", lambda: ReadyRedis(dependency == "redis"))

    response = client("/ready")

    assert response.status_code == 503
    assert response.json()["checks"][dependency] == "unavailable"


def test_database_engine_is_disposed_if_redis_shutdown_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(main, "get_engine", lambda: object())
    monkeypatch.setattr(main, "get_redis_client", lambda: object())

    async def fail_to_close_redis() -> None:
        calls.append("redis")
        raise RuntimeError("Redis shutdown failed")

    async def dispose_database() -> None:
        calls.append("database")

    monkeypatch.setattr(main, "close_redis_client", fail_to_close_redis)
    monkeypatch.setattr(main, "dispose_engine", dispose_database)

    async def run_lifespan() -> None:
        async with main.app.router.lifespan_context(main.app):
            pass

    with pytest.raises(RuntimeError, match="Redis shutdown failed"):
        asyncio.run(run_lifespan())

    assert calls == ["redis", "database"]


def test_redis_client_is_closed_and_removed_from_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeRedis:
        closed = False

        async def aclose(self) -> None:
            self.closed = True

    client = FakeRedis()
    redis_infrastructure.get_redis_client.cache_clear()
    monkeypatch.setattr(redis_infrastructure, "Redis", lambda **_kwargs: client)

    cached_client = redis_infrastructure.get_redis_client()
    asyncio.run(redis_infrastructure.close_redis_client())

    assert cached_client.closed
    assert redis_infrastructure.get_redis_client.cache_info().currsize == 0
