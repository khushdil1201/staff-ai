import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context
from staffai.core.config import get_settings
from staffai.infrastructure.database.base import Base
from staffai.infrastructure.database.engine import build_database_url
from staffai.modules.identity import (  # noqa: F401
    EmailVerification,
    Membership,
    Organization,
    PasswordReset,
    Permission,
    RefreshSession,
    Role,
    RolePermission,
    User,
)
from staffai.modules.organizations import Branch, Invitation, MemberBranch  # noqa: F401
from staffai.modules.agents import (  # noqa: F401
    Agent,
    AgentConfiguration,
    AgentLifecycleEvent,
    AgentPermission,
    AgentVersion,
)

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata
settings = get_settings()
database_url = build_database_url(settings)

# Import mapped model modules here before autogenerate as the model set grows.


def run_migrations_offline() -> None:
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = create_async_engine(
        database_url,
        poolclass=pool.NullPool,
        connect_args={"timeout": settings.DB_CONNECT_TIMEOUT},
        hide_parameters=True,
    )
    try:
        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""

    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
