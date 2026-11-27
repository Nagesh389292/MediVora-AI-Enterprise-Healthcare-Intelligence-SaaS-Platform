"""Phase 7 tests: Entitlements (fail-closed commercial, fail-open safety), quotas, and usage idempotency."""
from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.metering.metering_service import MeteringService
from app.metering.quota_enforcer import QuotaEnforcer, QuotaExceededError
from app.models.saas_models import SAFETY_CRITICAL_FEATURES
from app.services import saas_entitlement_service, saas_subscription_service, saas_tenant_service


@pytest.mark.asyncio
async def test_safety_critical_features_always_enabled_even_when_expired(
    db_session: AsyncSession,
    seed_plan: Any,
) -> None:
    plan = await seed_plan(features={"AI_TRIAGE": True})
    reg = await saas_tenant_service.register_tenant(
        db_session,
        name="Safety Gate Clinic",
        contact_email=f"ent-{uuid.uuid4().hex[:8]}@example.com",
    )
    org_id = reg["id"]
    sub = await saas_subscription_service.activate_subscription(
        db_session, organization_id=org_id, plan_id=plan.id
    )
    await saas_subscription_service.expire_subscription(
        db_session, sub.id, actor_id=str(uuid.uuid4())
    )

    commercial = await saas_entitlement_service.check_entitlement(
        db_session, org_id, "AI_TRIAGE"
    )
    assert commercial["allowed"] is False

    for safety_feat in SAFETY_CRITICAL_FEATURES:
        res = await saas_entitlement_service.check_entitlement(
            db_session, org_id, safety_feat
        )
        assert res["allowed"] is True, f"{safety_feat} must remain enabled"


@pytest.mark.asyncio
async def test_quota_enforcement_and_usage_event_idempotency(
    db_session: AsyncSession,
    seed_plan: Any,
) -> None:
    plan = await seed_plan(max_api_calls_per_month=2)
    reg = await saas_tenant_service.register_tenant(
        db_session,
        name="Quota Clinic",
        contact_email=f"quota-{uuid.uuid4().hex[:8]}@example.com",
    )
    org_id = reg["id"]
    await saas_subscription_service.activate_subscription(
        db_session, organization_id=org_id, plan_id=plan.id
    )

    metering = MeteringService()
    enforcer = QuotaEnforcer()
    idem = f"evt-{uuid.uuid4().hex}"

    r1 = await metering.record_usage(
        db=db_session,
        organization_id=org_id,
        feature_key="api_calls",
        quantity=1,
        idempotency_key=idem,
    )
    r2 = await metering.record_usage(
        db=db_session,
        organization_id=org_id,
        feature_key="api_calls",
        quantity=1,
        idempotency_key=idem,
    )
    assert r1.usage_event_id == r2.usage_event_id

    res = await enforcer.check_and_consume(
        db=db_session, organization_id=org_id, feature_key="API_CALL", quantity=1
    )
    assert res.allowed is True
