import asyncio

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from staffai.core.config import get_settings
from staffai.core.logging import get_logger
from staffai.infrastructure.database.engine import get_engine
from staffai.infrastructure.redis import get_redis_client


logger = get_logger(__name__)
router = APIRouter(tags=["health"])


async def check_database() -> bool:
    try:
        async with asyncio.timeout(get_settings().HEALTH_CHECK_TIMEOUT):
            async with get_engine().connect() as connection:
                result = await connection.execute(text("SELECT 1"))
                return result.scalar_one() == 1
    except (SQLAlchemyError, TimeoutError, OSError) as exc:
        logger.warning("Readiness check failed for PostgreSQL: %s", type(exc).__name__)
        return False


async def check_redis() -> bool:
    try:
        async with asyncio.timeout(get_settings().HEALTH_CHECK_TIMEOUT):
            return await get_redis_client().ping() is True
    except (RedisError, TimeoutError, OSError) as exc:
        logger.warning("Readiness check failed for Redis: %s", type(exc).__name__)
        return False


@router.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def readiness_check() -> JSONResponse:
    database_ready, redis_ready = await asyncio.gather(check_database(), check_redis())
    checks = {
        "database": "ok" if database_ready else "unavailable",
        "redis": "ok" if redis_ready else "unavailable",
    }
    is_ready = database_ready and redis_ready
    return JSONResponse(
        status_code=200 if is_ready else 503,
        content={
            "status": "ready" if is_ready else "not_ready",
            "checks": checks,
        },
    )
