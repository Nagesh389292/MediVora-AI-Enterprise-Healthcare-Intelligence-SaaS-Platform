"""Phase 7 full SaaS HTTP route coverage tests."""
from __future__ import annotations

import json
import uuid
from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.provider_factory import get_billing_provider
from app.core.database import get_db
from app.core.security import create_access_token
from app.main import app
from app.models.all_models import User
from app.services import saas_tenant_service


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


async def _create_org(db_session: AsyncSession, name: str | None = None) -> str:
    reg = await saas_tenant_service.register_tenant(
        db_session,
        name=name or f"Org-{uuid.uuid4().hex[:8]}",
        contact_email=f"org-{uuid.uuid4().hex[:8]}@medivora.test",
    )
    return reg["id"]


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


@pytest.mark.asyncio
async def test_mock_billing_webhook_valid_invalid_and_duplicate(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    provider = get_billing_provider("mock")
    org_id = await _create_org(db_session, "Webhook Org")
    event_id = f"evt_mock_{uuid.uuid4().hex[:10]}"
    payload = {
        "id": event_id,
        "type": "invoice.paid",
        "data": {
            "object": {
                "amount_paid": 9900,
                "currency": "inr",
                "metadata": {"organization_id": org_id},
            }
        },
    }
    raw_body = json.dumps(payload).encode("utf-8")
    valid_sig = provider.sign_payload(raw_body)

    # 1. Invalid signature -> 401
    bad_resp = await api_client.post(
        "/api/v1/saas/webhooks/billing/mock",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Mock-Signature": "deadbeef_invalid_signature",
        },
    )
    assert bad_resp.status_code == 401

    # 2. Missing organization_id -> 400
    missing_org_body = json.dumps({"id": f"evt_no_org_{uuid.uuid4().hex[:6]}", "type": "invoice.paid"}).encode("utf-8")
    missing_org_resp = await api_client.post(
        "/api/v1/saas/webhooks/billing/mock",
        content=missing_org_body,
        headers={
            "Content-Type": "application/json",
            "X-Mock-Signature": provider.sign_payload(missing_org_body),
        },
    )
    assert missing_org_resp.status_code == 400

    # 3. Valid signature on mounted /api/v1/saas/webhooks/billing/mock -> 200 processed
    ok_resp = await api_client.post(
        "/api/v1/saas/webhooks/billing/mock",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Mock-Signature": valid_sig,
        },
    )
    assert ok_resp.status_code == 200
    ok_data = ok_resp.json()
    assert ok_data["external_event_id"] == event_id
    assert ok_data["provider"] == "mock"
    assert ok_data["status"] == "processed"

    # 4. Duplicate event -> 200 duplicate (idempotent)
    dup_resp = await api_client.post(
        "/api/v1/saas/webhooks/billing/mock",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Mock-Signature": valid_sig,
        },
    )
    assert dup_resp.status_code == 200
    assert dup_resp.json()["status"] == "duplicate"


@pytest.mark.asyncio
async def test_admin_audit_logs_and_unimplemented_admin_routes(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    org_id = await _create_org(db_session, "Admin Route Org")
    _, super_headers = await _create_user_and_headers(
        db_session, organization_id=org_id, role="PLATFORM_SUPER_ADMIN"
    )
    _, admin_headers = await _create_user_and_headers(
        db_session, organization_id=org_id, role="ADMIN"
    )

    # Non-super-admin denied
    forbidden = await api_client.get("/api/v1/saas/admin/audit-logs", headers=admin_headers)
    assert forbidden.status_code == 403

    # Super admin allowed
    allowed = await api_client.get("/api/v1/saas/admin/audit-logs", headers=super_headers)
    assert allowed.status_code == 200
    assert isinstance(allowed.json(), list)

    # /admin/tenants and /admin/analytics are not registered in admin.py
    tenants_resp = await api_client.get("/api/v1/saas/admin/tenants", headers=super_headers)
    assert tenants_resp.status_code == 404

    analytics_resp = await api_client.get("/api/v1/saas/admin/analytics", headers=super_headers)
    assert analytics_resp.status_code == 404


@pytest.mark.asyncio
async def test_offboarding_export_legal_hold_and_dual_approval(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    org_id = await _create_org(db_session, "Offboard Full Org")
    primary_admin, primary_headers = await _create_user_and_headers(
        db_session, organization_id=org_id, role="PLATFORM_SUPER_ADMIN"
    )
    secondary_admin, _ = await _create_user_and_headers(
        db_session, organization_id=org_id, role="ADMIN"
    )

    # 1. Legal-hold offboarding cannot be completed
    hold_req = await api_client.post(
        "/api/v1/saas/offboarding/request",
        headers=primary_headers,
        json={
            "organization_id": org_id,
            "reason": "Audit hold",
            "retention_days": 0,
            "legal_hold": True,
        },
    )
    assert hold_req.status_code == 201
    hold_id = hold_req.json()["id"]

    hold_complete = await api_client.post(
        f"/api/v1/saas/offboarding/{hold_id}/complete",
        headers=primary_headers,
        json={
            "secondary_admin_id": secondary_admin.id,
            "delete_clinical_records": True,
        },
    )
    assert hold_complete.status_code == 400

    # 2. Non-hold offboarding (separate org due to unique organization_id constraint): export + dual-approval completion
    org_id_2 = await _create_org(db_session, "Offboard Full Org 2")
    req = await api_client.post(
        "/api/v1/saas/offboarding/request",
        headers=primary_headers,
        json={
            "organization_id": org_id_2,
            "reason": "Tenant churn",
            "retention_days": 0,
            "legal_hold": False,
        },
    )
    assert req.status_code == 201
    offboard_id = req.json()["id"]

    # Export unknown id -> 404
    missing_export = await api_client.post(
        f"/api/v1/saas/offboarding/{uuid.uuid4()}/export",
        headers=primary_headers,
        json={"export_file_ref": "s3://exports/missing.zip"},
    )
    assert missing_export.status_code == 404

    # Complete with delete_clinical_records=True but missing secondary_admin_id -> 400
    no_dual = await api_client.post(
        f"/api/v1/saas/offboarding/{offboard_id}/complete",
        headers=primary_headers,
        json={"delete_clinical_records": True},
    )
    assert no_dual.status_code == 400

    # Complete with distinct secondary_admin_id -> 200
    dual_ok = await api_client.post(
        f"/api/v1/saas/offboarding/{offboard_id}/complete",
        headers=primary_headers,
        json={
            "secondary_admin_id": secondary_admin.id,
            "delete_clinical_records": True,
        },
    )
    assert dual_ok.status_code == 200
    assert dual_ok.json()["status"] == "COMPLETED"
    assert dual_ok.json()["clinical_records_deleted"] is True


@pytest.mark.asyncio
async def test_plans_crud_and_put_method_not_allowed(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    org_id = await _create_org(db_session, "Plans Route Org")
    _, super_headers = await _create_user_and_headers(
        db_session, organization_id=org_id, role="PLATFORM_SUPER_ADMIN"
    )

    create_resp = await api_client.post(
        "/api/v1/saas/plans",
        headers=super_headers,
        json={
            "name": f"enterprise-{uuid.uuid4().hex[:6]}",
            "display_name": "Enterprise Plan",
            "tier": "ENTERPRISE",
            "price_minor_units": 19900,
            "currency_code": "USD",
        },
    )
    assert create_resp.status_code == 201
    plan_id = create_resp.json()["id"]

    get_resp = await api_client.get(f"/api/v1/saas/plans/{plan_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["tier"] == "ENTERPRISE"

    # PUT /plans/{id} is not implemented -> 405
    put_resp = await api_client.put(
        f"/api/v1/saas/plans/{plan_id}",
        headers=super_headers,
        json={"display_name": "Updated"},
    )
    assert put_resp.status_code == 405
