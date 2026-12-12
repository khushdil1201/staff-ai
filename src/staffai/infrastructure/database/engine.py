from functools import lru_cache

from sqlalchemy import URL
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from staffai.core.config import Settings, get_settings
from staffai.core.logging import get_logger


logger = get_logger(__name__)


def build_database_url(settings: Settings | None = None) -> URL:
    config = settings or get_settings()
    return URL.create(
        drivername="postgresql+asyncpg",
        username=config.POSTGRES_USER,
        password=config.POSTGRES_PASSWORD.get_secret_value(),
        host=config.POSTGRES_HOST,
        port=config.POSTGRES_PORT,
        database=config.POSTGRES_DB,
    )


@lru_cache
def get_engine() -> AsyncEngine:
    settings = get_settings()
    engine = create_async_engine(
        build_database_url(settings),
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT,
        pool_recycle=settings.DB_POOL_RECYCLE,
        pool_pre_ping=True,
        echo=settings.DB_ECHO,
        hide_parameters=True,
        connect_args={"timeout": settings.DB_CONNECT_TIMEOUT},
    )
    logger.info("Initialized SQLAlchemy async engine")
    return engine


async def dispose_engine() -> None:
    engine = get_engine()
    await engine.dispose()
    logger.info("Disposed SQLAlchemy async engine")
