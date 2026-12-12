from contextlib import asynccontextmanager
from collections.abc import AsyncGenerator

from fastapi import FastAPI

from staffai.core.config import settings
from staffai.core.logging import get_logger, setup_logging
from staffai.infrastructure.database.engine import dispose_engine, get_engine


setup_logging()
logger = get_logger("staffai.main")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    del _app
    get_engine()
    logger.info("Starting %s", settings.APP_NAME)
    logger.info("Environment: %s", settings.APP_ENV)
    logger.info("Application started")
    try:
        yield
    finally:
        await dispose_engine()


app = FastAPI(
    title=settings.APP_NAME,
    description="AI Workforce Platform for Small and Medium Businesses",
    version=settings.APP_VERSION,
    debug=settings.APP_DEBUG,
    lifespan=lifespan,
)


@app.get("/")
async def read_root() -> dict[str, str]:
	return {
        "name": "StaffAI API",
        "version": "0.1.0",
        "status": "running"
    }


@app.get("/health")
async def health_check() -> dict[str, str]:
	return {"status": "ok"}
