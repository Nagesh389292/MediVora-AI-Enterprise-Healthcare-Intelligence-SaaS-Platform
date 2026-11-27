"""Independent Phase 7 pytest configuration and fixtures (no imports from tests/conftest.py)."""
from __future__ import annotations

import os
import uuid
from collections.abc import AsyncGenerator
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+asyncpg://medivora:medivora_secure_pass@localhost:5433/medivora_e2e_db",
)


@pytest_asyncio.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Provide an isolated AsyncSession wrapped in a rolled-back transaction."""
    engine = create_async_engine(DATABASE_URL, echo=False)
    async with engine.connect() as conn:
        trans = await conn.begin()
        session_factory = async_sessionmaker(
            bind=conn,
            class_=AsyncSession,
            expire_on_commit=False,
        )
        async with session_factory() as session:
            # Set platform admin context by default so RLS allows test setup
            await session.execute(text("SET LOCAL app.is_platform_admin = 'true'"))
            yield session
        await trans.rollback()
    await engine.dispose()


@pytest.fixture
def unique_id() -> str:
    return str(uuid.uuid4())


@pytest_asyncio.fixture
async def seed_plan(db_session: AsyncSession) -> Any:
    """Factory fixture to insert a SubscriptionPlan."""
    from app.models.saas_models import SubscriptionPlan

    async def _create(
        name: str | None = None,
        tier: str = "PROFESSIONAL",
        price_minor_units: int = 9900,
        max_users: int = 25,
        max_patients: int = 500,
        max_api_calls_per_month: int = 10000,
        max_ai_inferences_per_month: int = 1000,
        features: dict[str, Any] | None = None,
    ) -> SubscriptionPlan:
        plan = SubscriptionPlan(
            id=str(uuid.uuid4()),
            name=name or f"plan-{uuid.uuid4().hex[:8]}",
            display_name="Phase 7 Test Plan",
            tier=tier,
            is_active=True,
            max_users=max_users,
            max_patients=max_patients,
            max_api_calls_per_month=max_api_calls_per_month,
            max_storage_gb=50,
            max_ai_inferences_per_month=max_ai_inferences_per_month,
            price_minor_units=price_minor_units,
            currency_code="INR",
            billing_interval="MONTHLY",
            trial_days=30,
            features=features if features is not None else {"AI_TRIAGE": True, "FHIR_SYNC": True},
        )
        db_session.add(plan)
        await db_session.flush()
        return plan

    return _create
