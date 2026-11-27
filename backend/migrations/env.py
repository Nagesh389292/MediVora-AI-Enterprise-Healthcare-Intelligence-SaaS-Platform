import asyncio
import os
import sys
from logging.config import fileConfig
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from app.core.config import settings
from app.core.database import Base
import app.models  # ensure all models are registered

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def resolve_migration_url() -> str:
    """Resolve dedicated migration URL, preventing runtime medivora_app reuse and requiring MIGRATION_DATABASE_URL in production."""
    mig_url = (os.environ.get("MIGRATION_DATABASE_URL") or settings.MIGRATION_DATABASE_URL or "").strip()
    if not mig_url:
        if settings.ENVIRONMENT.strip().lower() == "production":
            raise RuntimeError(
                "MIGRATION_DATABASE_URL must be explicitly set for production Alembic migrations "
                "(runtime DATABASE_URL must not be used for privileged DDL)."
            )
        mig_url = settings.DATABASE_URL
    parsed = urlparse(mig_url)
    if (parsed.username or "").strip().lower() == "medivora_app":
        raise RuntimeError(
            "Invalid migration credential: least-privilege runtime role 'medivora_app' cannot execute Alembic DDL migrations."
        )
    return mig_url


def run_migrations_offline() -> None:
    url = resolve_migration_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    cfg_section = config.get_section(config.config_ini_section, {})
    cfg_section["sqlalchemy.url"] = resolve_migration_url()

    connectable = async_engine_from_config(
        cfg_section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
