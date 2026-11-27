"""Phase 7 tests: Concurrent quota increment safety."""
from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.metering.metering_service import MeteringService
from app.services import saas_tenant_service


@pytest.mark.asyncio
async def test_concurrent_usage_increments_with_asyncio_gather(
    db_session: AsyncSession,
    seed_plan: Any,
) -> None:
    await seed_plan(max_api_calls_per_month=100)
    reg = await saas_tenant_service.register_tenant(
        db_session,
        name="Concurrent Clinic",
        contact_email=f"conc-{uuid.uuid4().hex[:8]}@example.com",
    )
    org_id = reg["id"]
    metering = MeteringService()

    results = await asyncio.gather(
        *[
            metering.record_usage(
                db=db_session,
                organization_id=org_id,
                feature_key="api_calls",
                quantity=1,
                idempotency_key=f"conc-{uuid.uuid4().hex}",
            )
            for _ in range(5)
        ]
    )
    assert len(results) == 5
    assert len({r.usage_event_id for r in results}) == 5
