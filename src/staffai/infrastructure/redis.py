from functools import lru_cache

from redis.asyncio import Redis

from staffai.core.config import get_settings


@lru_cache
def get_redis_client() -> Redis:
    settings = get_settings()
    return Redis(
        host=settings.REDIS_HOST,
        port=settings.REDIS_PORT,
        db=settings.REDIS_DB,
        socket_connect_timeout=settings.HEALTH_CHECK_TIMEOUT,
        socket_timeout=settings.HEALTH_CHECK_TIMEOUT,
    )


async def close_redis_client() -> None:
    if not get_redis_client.cache_info().currsize:
        return

    client = get_redis_client()
    try:
        await client.aclose()
    finally:
        get_redis_client.cache_clear()
