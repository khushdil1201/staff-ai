from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from staffai.core.logging import get_logger
from staffai.infrastructure.database.session import get_session_factory


logger = get_logger(__name__)


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    async with get_session_factory()() as session:
        try:
            yield session
        except Exception:
            try:
                await session.rollback()
            except SQLAlchemyError:
                logger.exception("Failed to roll back database session")
            raise


SessionDep = Annotated[AsyncSession, Depends(get_db_session)]
