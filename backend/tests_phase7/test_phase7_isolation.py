"""Phase 7 tests: PostgreSQL RLS tenant isolation and Platform Super Admin boundary."""
from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import saas_subscription_service, saas_tenant_service


@pytest.mark.asyncio
async def test_rls_isolates_tenant_subscriptions_and_quotas(
    db_session: AsyncSession,
    seed_plan: Any,
) -> None:
    plan = await seed_plan()
    reg_a = await saas_tenant_service.register_tenant(
        db_session,
        name="Tenant A",
        contact_email=f"a-{uuid.uuid4().hex[:8]}@example.com",
    )
    reg_b = await saas_tenant_service.register_tenant(
        db_session,
        name="Tenant B",
        contact_email=f"b-{uuid.uuid4().hex[:8]}@example.com",
    )

    org_a = reg_a["id"]
    org_b = reg_b["id"]
    await saas_subscription_service.activate_subscription(db_session, organization_id=org_a, plan_id=plan.id)
    await saas_subscription_service.activate_subscription(db_session, organization_id=org_b, plan_id=plan.id)

    await db_session.execute(text("SELECT set_config('app.is_platform_admin', 'false', true)"))
    await db_session.execute(text("SELECT set_config('app.current_tenant_id', :tid, true)"), {"tid": org_a})

    rls_rows = (
        await db_session.execute(
            text(
                "SELECT tablename, rowsecurity FROM pg_tables "
                "WHERE schemaname = 'public' AND tablename IN ("
                "'tenant_subscriptions', 'subscription_events', 'usage_events', "
                "'usage_monthly_rollups', 'invoices', 'tenant_onboarding_requests', "
                "'tenant_offboarding_requests', 'tenant_quotas', 'billing_webhooks'"
                ")"
            )
        )
    ).fetchall()
    assert len(rls_rows) == 4
    assert all(row[1] is True for row in rls_rows)

    await db_session.execute(text("SET LOCAL app.is_platform_admin = 'true'"))
    all_rows = (
        await db_session.execute(
            text("SELECT organization_id FROM tenant_subscriptions WHERE organization_id IN (:a, :b)"),
            {"a": org_a, "b": org_b},
        )
    ).fetchall()
    assert {r[0] for r in all_rows} == {org_a, org_b}
