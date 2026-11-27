import asyncio
import os
import sys
from typing import Generator, List
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.pool import NullPool
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

# Ensure backend path is resolvable whether pytest is run from root or medivora-ai
for p in ['backend', 'medivora-ai/backend']:
    abs_p = os.path.abspath(p)
    if os.path.exists(abs_p) and abs_p not in sys.path:
        sys.path.insert(0, abs_p)

from app.main import app
from app.core.database import Base, get_db

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://medivora:medivora_secure_pass@localhost:5433/medivora_test_db"
)
test_engine = create_async_engine(TEST_DB_URL, echo=False, poolclass=NullPool)
TestSessionLocal = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)


async def override_get_db():
    async with TestSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


app.dependency_overrides[get_db] = override_get_db


async def _provision_pg_schema_once() -> List[str]:
    setup_engine = create_async_engine(TEST_DB_URL, echo=False, poolclass=NullPool)
    try:
        async with setup_engine.begin() as conn:
            await conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
            await conn.run_sync(Base.metadata.create_all)
            rows = (
                await conn.execute(
                    text(
                        "SELECT tablename FROM pg_tables "
                        "WHERE schemaname = 'public' AND tablename <> 'alembic_version' "
                        "ORDER BY tablename"
                    )
                )
            ).scalars().all()
            existing = {str(r) for r in rows}
            ordered = [t.name for t in reversed(Base.metadata.sorted_tables) if t.name in existing]
            for extra in sorted(existing - set(ordered)):
                ordered.append(extra)
            return ordered
    finally:
        await setup_engine.dispose()


async def _reset_pg_tables(table_names_rev: List[str]) -> None:
    if not table_names_rev:
        return
    union_sql = " UNION ALL ".join(
        f"SELECT '{name}' AS t WHERE EXISTS (SELECT 1 FROM \"{name}\" LIMIT 1)"
        for name in table_names_rev
    )
    async with test_engine.begin() as conn:
        dirty = set((await conn.execute(text(union_sql))).scalars().all())
        if not dirty:
            return
        try:
            for name in table_names_rev:
                if name in dirty:
                    await conn.execute(text(f'DELETE FROM "{name}"'))
                    await conn.execute(
                        text(
                            "SELECT setval(pg_get_serial_sequence(:tbl, 'id'), 1, false) "
                            "WHERE pg_get_serial_sequence(:tbl, 'id') IS NOT NULL"
                        ),
                        {"tbl": f'public."{name}"'},
                    )
        except Exception:
            quoted = ", ".join(f'"{name}"' for name in table_names_rev if name in dirty)
            await conn.execute(text(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE"))


@pytest.fixture(scope="session")
def _pg_test_tables() -> Generator[List[str], None, None]:
    """Create the PostgreSQL test schema once per pytest session and reset cleanly on exit."""
    tables = asyncio.run(_provision_pg_schema_once())
    yield tables
    asyncio.run(_reset_pg_tables(tables))


@pytest_asyncio.fixture(loop_scope="function", autouse=True)
async def init_test_db(_pg_test_tables: List[str]):
    """Ensure a clean, isolated database per test via fast dirty-table DELETE reset."""
    app.dependency_overrides[get_db] = override_get_db
    await _reset_pg_tables(_pg_test_tables)
    yield

