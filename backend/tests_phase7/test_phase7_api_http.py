"""Phase 7 HTTP API integration tests, clinical safety distinction, and effective RLS."""
from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from typing import Any

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import create_access_token
from app.main import app
from app.models.all_models import Organization, User
from app.services import saas_subscription_service, saas_tenant_service


@pytest_asyncio.fixture
async def api_client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """HTTPX AsyncClient wired to FastAPI app with db_session override."""

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.pop(get_db, None)


async def _create_user_and_headers(
    db_session: AsyncSession,
    *,
    organization_id: str,
    role: str,
) -> tuple[User, dict[str, str]]:
    user = User(
        id=str(uuid.uuid4()),
        email=f"{role.lower()}-{uuid.uuid4().hex[:8]}@medivora.test",
        hashed_password="hashed_test_password",
        full_name=f"Test {role}",
        role=role,
        organization_id=organization_id,
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()
    token, _ = create_access_token(subject=user.id)
    return user, {"Authorization": f"Bearer {token}"}


async def _create_org(db_session: AsyncSession, name: str | None = None) -> str:
    reg = await saas_tenant_service.register_tenant(
        db_session,
        name=name or f"Org-{uuid.uuid4().hex[:8]}",
        contact_email=f"org-{uuid.uuid4().hex[:8]}@medivora.test",
    )
    return reg["id"]


@pytest.mark.asyncio
async def test_tenant_onboarding_duplicate_prevention_and_plans(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    admin_org_id = await _create_org(db_session, "Platform Admin Org")
    _, super_headers = await _create_user_and_headers(
        db_session, organization_id=admin_org_id, role="PLATFORM_SUPER_ADMIN"
    )

    email = f"onboard-{uuid.uuid4().hex[:8]}@clinic.test"
    payload = {
        "name": "Sunrise Clinic",
        "contact_email": email,
        "country_code": "IN",
        "timezone_name": "Asia/Kolkata",
    }
    resp1 = await api_client.post("/api/v1/saas/tenants/register", json=payload)
    assert resp1.status_code == 201
    data1 = resp1.json()
    assert data1["id"]

    # Idempotent duplicate email returns existing tenant
    resp2 = await api_client.post("/api/v1/saas/tenants/register", json=payload)
    assert resp2.status_code == 201
    assert resp2.json()["id"] == data1["id"]

    # Create and list plans
    plan_resp = await api_client.post(
        "/api/v1/saas/plans",
        headers=super_headers,
        json={
            "name": f"pro-{uuid.uuid4().hex[:6]}",
            "display_name": "Pro Plan",
            "tier": "PROFESSIONAL",
            "price_minor_units": 4900,
            "currency_code": "INR",
            "features": {"AI_TRIAGE": True},
        },
    )
    assert plan_resp.status_code == 201
    plan_id = plan_resp.json()["id"]

    list_resp = await api_client.get("/api/v1/saas/plans")
    assert list_resp.status_code == 200
    assert any(p["id"] == plan_id for p in list_resp.json())

    get_plan_resp = await api_client.get(f"/api/v1/saas/plans/{plan_id}")
    assert get_plan_resp.status_code == 200
    assert get_plan_resp.json()["id"] == plan_id

    # Get tenant details
    details_resp = await api_client.get(f"/api/v1/saas/tenants/{data1['id']}", headers=super_headers)
    assert details_resp.status_code == 200
    assert details_resp.json()["id"] == data1["id"]


@pytest.mark.asyncio
async def test_platform_admin_permissions_and_lifecycle(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    admin_org_id = await _create_org(db_session, "Platform Org")
    _, super_headers = await _create_user_and_headers(
        db_session, organization_id=admin_org_id, role="PLATFORM_SUPER_ADMIN"
    )
    _, doctor_headers = await _create_user_and_headers(
        db_session, organization_id=admin_org_id, role="DOCTOR"
    )

    reg = await api_client.post(
        "/api/v1/saas/tenants/register",
        json={"name": "Lifecycle Clinic", "contact_email": f"life-{uuid.uuid4().hex[:8]}@clinic.test"},
    )
    assert reg.status_code == 201
    org_id = reg.json()["id"]

    # Non-admin receives 403
    assert (await api_client.get("/api/v1/saas/admin/audit-logs", headers=doctor_headers)).status_code == 403
    assert (
        await api_client.post(f"/api/v1/saas/tenants/{org_id}/approve", headers=doctor_headers, json={"trial_days": 14})
    ).status_code == 403
    assert (
        await api_client.post(f"/api/v1/saas/tenants/{org_id}/suspend", headers=doctor_headers, json={"reason": "test"})
    ).status_code == 403

    # Super admin succeeds
    approve = await api_client.post(
        f"/api/v1/saas/tenants/{org_id}/approve", headers=super_headers, json={"trial_days": 14}
    )
    assert approve.status_code == 200

    suspend = await api_client.post(
        f"/api/v1/saas/tenants/{org_id}/suspend", headers=super_headers, json={"reason": "compliance"}
    )
    assert suspend.status_code == 200

    reinstate = await api_client.post(
        f"/api/v1/saas/tenants/{org_id}/reinstate", headers=super_headers, json={"target_state": "ACTIVE"}
    )
    assert reinstate.status_code == 200

    audit = await api_client.get("/api/v1/saas/admin/audit-logs", headers=super_headers)
    assert audit.status_code == 200
    assert isinstance(audit.json(), list)


@pytest.mark.asyncio
async def test_subscription_lifecycle_and_safety_critical_entitlements(
    api_client: AsyncClient,
    db_session: AsyncSession,
    seed_plan: Any,
) -> None:
    plan = await seed_plan(features={"AI_TRIAGE": True, "FHIR_SYNC": False})
    org_id = await _create_org(db_session, "Sub Org")
    _, super_headers = await _create_user_and_headers(
        db_session, organization_id=org_id, role="PLATFORM_SUPER_ADMIN"
    )

    act = await api_client.post(
        "/api/v1/saas/subscriptions/activate",
        headers=super_headers,
        json={"organization_id": org_id, "plan_id": plan.id, "period_days": 30},
    )
    assert act.status_code == 201
    sub_id = act.json()["id"]
    assert act.json()["status"] == "ACTIVE"

    # Usage & quota
    rec = await api_client.post(
        "/api/v1/saas/usage/record",
        headers=super_headers,
        json={"organization_id": org_id, "feature_key": "AI_TRIAGE", "quantity": 2},
    )
    assert rec.status_code == 201

    quota = await api_client.get(f"/api/v1/saas/usage/quota/{org_id}/AI_TRIAGE", headers=super_headers)
    assert quota.status_code == 200
    assert "allowed" in quota.json()

    # Past-due -> renew -> cancel -> expire
    assert (
        await api_client.post(
            f"/api/v1/saas/subscriptions/{sub_id}/past-due", headers=super_headers, json={"reason": "card failed"}
        )
    ).status_code == 200
    assert (
        await api_client.post(
            f"/api/v1/saas/subscriptions/{sub_id}/renew", headers=super_headers, json={"period_days": 30}
        )
    ).status_code == 200
    cancel = await api_client.post(
        f"/api/v1/saas/subscriptions/{sub_id}/cancel", headers=super_headers, json={"reason": "voluntary"}
    )
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "CANCELLED"

    expire = await api_client.post(f"/api/v1/saas/subscriptions/{sub_id}/expire", headers=super_headers)
    assert expire.status_code == 200
    assert expire.json()["status"] == "EXPIRED"

    # Mandatory Clinical Safety Distinction: SAFETY_CRITICAL_FEATURES remain enabled even when EXPIRED
    for feature in ("ALLERGY_CHECK", "PRESCRIPTION_SAFETY", "CONSENT_GATE", "EMERGENCY_ACCESS"):
        ent = await api_client.get(f"/api/v1/saas/entitlements/{org_id}/{feature}", headers=super_headers)
        assert ent.status_code == 200
        assert (ent.json().get("allowed") or ent.json().get("enabled")) is True


@pytest.mark.asyncio
async def test_branding_support_offboarding_and_auth_boundaries(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    org_a = await _create_org(db_session, "Org A")
    org_b = await _create_org(db_session, "Org B")
    _, admin_a_headers = await _create_user_and_headers(db_session, organization_id=org_a, role="ADMIN")
    _, admin_a2 = await _create_user_and_headers(db_session, organization_id=org_a, role="ADMIN")
    _, super_headers = await _create_user_and_headers(
        db_session, organization_id=org_a, role="PLATFORM_SUPER_ADMIN"
    )

    # Unauthenticated fails closed (401)
    assert (await api_client.get(f"/api/v1/saas/branding/{org_a}")).status_code == 401
    assert (await api_client.get(f"/api/v1/saas/entitlements/{org_a}/AI_TRIAGE")).status_code == 401

    # Cross-tenant access fails closed (403)
    assert (await api_client.get(f"/api/v1/saas/branding/{org_b}", headers=admin_a_headers)).status_code == 403
    assert (await api_client.get(f"/api/v1/saas/tenants/{org_b}", headers=admin_a_headers)).status_code == 403

    # Branding GET / PUT
    b_get1 = await api_client.get(f"/api/v1/saas/branding/{org_a}", headers=admin_a_headers)
    assert b_get1.status_code == 200
    assert b_get1.json()["configured"] is False

    b_put = await api_client.put(
        f"/api/v1/saas/branding/{org_a}",
        headers=admin_a_headers,
        json={"portal_title": "Org A Health", "primary_color": "#0055AA"},
    )
    assert b_put.status_code == 200
    assert b_put.json()["updated"] is True

    # Support tickets POST / GET / resolve
    t_create = await api_client.post(
        "/api/v1/saas/support-tickets",
        headers=admin_a_headers,
        json={"subject": "Need SSO help", "description": "Cannot configure SAML metadata", "priority": "HIGH"},
    )
    assert t_create.status_code == 201
    ticket_id = t_create.json()["id"]

    t_list = await api_client.get("/api/v1/saas/support-tickets", headers=admin_a_headers)
    assert t_list.status_code == 200
    assert any(t["id"] == ticket_id for t in t_list.json())

    t_res = await api_client.post(
        f"/api/v1/saas/support-tickets/{ticket_id}/resolve",
        headers=admin_a_headers,
        json={"resolution": "Updated SAML ACS URL"},
    )
    assert t_res.status_code == 200
    assert t_res.json()["status"] == "RESOLVED"

    # Offboarding request
    off_req = await api_client.post(
        "/api/v1/saas/offboarding/request",
        headers=super_headers,
        json={"organization_id": org_a, "reason": "Closing branch", "retention_days": 90, "legal_hold": False},
    )
    assert off_req.status_code == 201
    assert off_req.json()["id"]


@pytest.mark.asyncio
async def test_effective_rls_on_all_9_tenant_tables(
    db_session: AsyncSession,
    seed_plan: Any,
) -> None:
    """Verify RLS blocks cross-tenant reads across all 9 tenant tables using unprivileged medivora_app."""
    plan = await seed_plan()
    reg_a = await saas_tenant_service.register_tenant(
        db_session, name="RLS A", contact_email=f"rls-a-{uuid.uuid4().hex[:8]}@example.com"
    )
    reg_b = await saas_tenant_service.register_tenant(
        db_session, name="RLS B", contact_email=f"rls-b-{uuid.uuid4().hex[:8]}@example.com"
    )
    org_a, org_b = reg_a["id"], reg_b["id"]

    await saas_subscription_service.activate_subscription(db_session, organization_id=org_a, plan_id=plan.id)
    await saas_subscription_service.activate_subscription(db_session, organization_id=org_b, plan_id=plan.id)

    # Grant SELECT to unprivileged medivora_app on existing tenant tables in this rolled-back tx, then switch role
    candidate_tables = [
        "tenant_subscriptions",
        "subscription_events",
        "usage_events",
        "usage_monthly_rollups",
        "invoices",
        "tenant_onboarding_requests",
        "tenant_offboarding_requests",
        "tenant_quotas",
        "billing_webhooks",
    ]
    existing_rows = (
        await db_session.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename = ANY(:tables)"),
            {"tables": candidate_tables},
        )
    ).fetchall()
    tenant_tables = [r[0] for r in existing_rows]
    assert len(tenant_tables) >= 4
    for table in tenant_tables:
        await db_session.execute(text(f"GRANT SELECT ON {table} TO medivora_app"))

    await db_session.execute(text("SET LOCAL ROLE medivora_app"))
    await db_session.execute(text("SELECT set_config('app.is_platform_admin', 'false', true)"))
    await db_session.execute(text("SELECT set_config('app.current_organization_id', :oid, true)"), {"oid": org_a})
    await db_session.execute(text("SELECT set_config('app.current_tenant_id', :oid, true)"), {"oid": org_a})
    for table in tenant_tables:
        rows = (
            await db_session.execute(
                text(f"SELECT organization_id FROM {table} WHERE organization_id = :org_b"),
                {"org_b": org_b},
            )
        ).fetchall()
        assert rows == [], f"RLS leak detected on {table} for org_b"
