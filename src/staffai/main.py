from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from staffai.api.routes.auth import router as auth_router
from staffai.api.routes.agents import router as agents_router
from staffai.api.routes.health import router as health_router
from staffai.api.routes.organizations import router as organizations_router
from staffai.core.config import settings
from staffai.core.logging import get_logger, setup_logging
from staffai.infrastructure.database.engine import dispose_engine, get_engine
from staffai.infrastructure.redis import close_redis_client, get_redis_client


setup_logging()
logger = get_logger("staffai.main")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    del _app
    get_engine()
    get_redis_client()
    logger.info("Starting %s", settings.APP_NAME)
    logger.info("Environment: %s", settings.APP_ENV)
    logger.info("Application started")
    try:
        yield
    finally:
        try:
            await close_redis_client()
        finally:
            await dispose_engine()


app = FastAPI(
    title=settings.APP_NAME,
    description="AI Workforce Platform for Small and Medium Businesses",
    version=settings.APP_VERSION,
    debug=settings.APP_DEBUG,
    lifespan=lifespan,
)
app.include_router(health_router)
app.include_router(auth_router, prefix=settings.API_V1_PREFIX)
app.include_router(organizations_router, prefix=settings.API_V1_PREFIX)
app.include_router(agents_router, prefix=settings.API_V1_PREFIX)


@app.get("/")
async def read_root() -> dict[str, str]:
    return {"name": "StaffAI API", "version": "0.1.0", "status": "running"}
