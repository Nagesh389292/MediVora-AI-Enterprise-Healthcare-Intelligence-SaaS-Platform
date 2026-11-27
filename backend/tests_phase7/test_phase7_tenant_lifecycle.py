"""Phase 7 tests: Tenant registration, approval, suspension, reinstatement, subscription lifecycle, and offboarding."""
from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import (
    saas_offboarding_service,
    saas_subscription_service,
    saas_tenant_service,
)


@pytest.mark.asyncio
async def test_tenant_registration_idempotency_and_approval(
    db_session: AsyncSession,
    seed_plan: Any,
) -> None:
    await seed_plan()
    email = f"admin-{uuid.uuid4().hex[:8]}@example.com"

    first = await saas_tenant_service.register_tenant(
        db_session,
        name="Apollo Synthetic Clinic",
        contact_email=email,
    )
    second = await saas_tenant_service.register_tenant(
        db_session,
        name="Apollo Synthetic Clinic",
        contact_email=email,
    )
    assert first["id"] == second["id"]
    assert second["idempotent_replay"] is True

    approved = await saas_tenant_service.approve_tenant(
        db_session,
        first["id"],
        actor_id=str(uuid.uuid4()),
    )
    assert approved["lifecycle_state"] in ("ACTIVE", "TRIAL")


@pytest.mark.asyncio
async def test_tenant_suspension_preserves_records_and_reinstatement(
    db_session: AsyncSession,
    seed_plan: Any,
) -> None:
    await seed_plan()
    reg = await saas_tenant_service.register_tenant(
        db_session,
        name="Suspension Test Hospital",
        contact_email=f"susp-{uuid.uuid4().hex[:8]}@example.com",
    )
    org_id = reg["id"]
    await saas_tenant_service.approve_tenant(db_session, org_id, actor_id=str(uuid.uuid4()))

    suspended = await saas_tenant_service.suspend_tenant(
        db_session,
        org_id,
        actor_id=str(uuid.uuid4()),
        reason="Non-payment",
    )
    assert suspended["lifecycle_state"] == "SUSPENDED"

    row = (
        await db_session.execute(
            text("SELECT id FROM organizations WHERE id = :oid"),
            {"oid": org_id},
        )
    ).fetchone()
    assert row is not None

    reinstated = await saas_tenant_service.reinstate_tenant(
        db_session,
        org_id,
        actor_id=str(uuid.uuid4()),
    )
    assert reinstated["lifecycle_state"] == "ACTIVE"


@pytest.mark.asyncio
async def test_subscription_transitions_and_cancellation(
    db_session: AsyncSession,
    seed_plan: Any,
) -> None:
    plan = await seed_plan()
    reg = await saas_tenant_service.register_tenant(
        db_session,
        name="Sub Lifecycle Clinic",
        contact_email=f"sub-{uuid.uuid4().hex[:8]}@example.com",
    )
    org_id = reg["id"]

    sub = await saas_subscription_service.activate_subscription(
        db_session,
        organization_id=org_id,
        plan_id=plan.id,
        actor_id=str(uuid.uuid4()),
    )
    assert sub.status == "ACTIVE"

    past_due = await saas_subscription_service.mark_past_due(
        db_session, sub.id, actor_id=str(uuid.uuid4())
    )
    assert past_due.status == "PAST_DUE"

    cancelled = await saas_subscription_service.cancel_subscription(
        db_session, sub.id, actor_id=str(uuid.uuid4()), reason="Customer request"
    )
    assert cancelled.status == "CANCELLED"

    details = await saas_tenant_service.get_tenant_details(db_session, org_id)
    assert details is not None
    assert details["id"] == org_id


@pytest.mark.asyncio
async def test_offboarding_dual_approval_and_legal_hold(
    db_session: AsyncSession,
    seed_plan: Any,
) -> None:
    await seed_plan()
    reg = await saas_tenant_service.register_tenant(
        db_session,
        name="Offboard Clinic",
        contact_email=f"offb-{uuid.uuid4().hex[:8]}@example.com",
    )
    org_id = reg["id"]

    req = await saas_offboarding_service.request_offboarding(
        db_session,
        organization_id=org_id,
        requested_by=None,
        reason="Contract ended",
        legal_hold=True,
    )
    assert req.metadata_["legal_hold"] is True

    with pytest.raises(ValueError, match="(?i)legal|hold"):
        await saas_offboarding_service.complete_offboarding(
            db_session,
            req.id,
            primary_admin_id=str(uuid.uuid4()),
            secondary_admin_id=str(uuid.uuid4()),
            delete_clinical_records=True,
        )
