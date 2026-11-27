"""Live production-container SaaS workflow verification script (SYNTHETIC_WORKFLOW_VALIDATION_ONLY)."""
import asyncio
import json
import uuid
from datetime import datetime, timedelta, timezone

from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.billing.provider_factory import get_billing_provider
from app.billing.webhook_processor import WebhookProcessor
from app.core.database import AsyncSessionLocal
from app.core.security import create_access_token
from app.main import app
from app.models.all_models import Organization, Patient, User
from app.models.saas_models import FeatureEntitlement, SubscriptionPlan
from app.services import saas_entitlement_service, saas_offboarding_service, saas_subscription_service, saas_tenant_service


async def main() -> None:
    suffix = uuid.uuid4().hex[:8]
    plan_id = f"plan-{suffix}"
    admin_id = f"padmin-{suffix}"
    doc_a_id = f"doca-{suffix}"
    doc_b_id = f"docb-{suffix}"
    org_b_id = f"orgb-{suffix}"

    async with AsyncSessionLocal() as db:
        await db.execute(text("SET LOCAL app.bypass_rls = 'true'"))
        # Seed plan + entitlement + platform admin + second org
        plan = SubscriptionPlan(
            id=plan_id, name=f"pro-{suffix}", display_name="Pro Test", tier="PROFESSIONAL",
            max_users=50, max_patients=500, max_api_calls_per_month=1000,
            price_minor_units=19900, currency_code="USD", billing_interval="MONTHLY", trial_days=14,
            features={"ai_clinical_copilot": True},
        )
        db.add(plan)
        await db.flush()
        db.add(FeatureEntitlement(id=f"fe-{suffix}", plan_id=plan_id, feature_key="ai_clinical_copilot", is_enabled=True, quota_value=5, quota_period="MONTHLY"))

        # Platform super admin org + user
        p_org = Organization(id=f"porg-{suffix}", name=f"Platform Org {suffix}")
        org_b = Organization(id=org_b_id, name=f"Tenant B {suffix}")
        db.add_all([p_org, org_b])
        await db.flush()

        p_admin = User(id=admin_id, organization_id=p_org.id, email=f"super-{suffix}@medivora.test", hashed_password="x", full_name="Super Admin", role="PLATFORM_SUPER_ADMIN", is_active=True)
        doc_b = User(id=doc_b_id, organization_id=org_b_id, email=f"docb-{suffix}@medivora.test", hashed_password="x", full_name="Doc B", role="DOCTOR", is_active=True)
        pat_b = Patient(id=f"patb-{suffix}", organization_id=org_b_id, mrn=f"MRN-{suffix}", first_name="Test", last_name="PatientB", date_of_birth="1980-01-01", gender="OTHER")
        db.add_all([p_admin, doc_b, pat_b])
        admin_id2 = f"padmin2-{suffix}"
        p_admin2 = User(id=admin_id2, organization_id=p_org.id, email=f"super2-{suffix}@medivora.test", hashed_password="x", full_name="Super Admin 2", role="PLATFORM_SUPER_ADMIN", is_active=True)
        db.add(p_admin2)
        await db.commit()

        admin_tok, _ = create_access_token(subject=admin_id)
        doc_b_tok, _ = create_access_token(subject=doc_b_id)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://container-verify") as client:
            # 1. Tenant onboarding (public)
            r_reg = await client.post("/api/v1/saas/tenants/register", json={
                "name": f"Hospital A {suffix}", "contact_email": f"hospa-{suffix}@medivora.test", "plan_id": plan_id
            })
            assert r_reg.status_code in (200, 201), r_reg.text
            org_a_id = r_reg.json()["id"]

            # 2. Platform admin approves tenant
            r_app = await client.post(f"/api/v1/saas/tenants/{org_a_id}/approve", json={"trial_days": 14}, headers={"Authorization": f"Bearer {admin_tok}"})
            assert r_app.status_code == 200, r_app.text

            # 3. Platform admin CANNOT read Tenant B clinical patient records
            r_pat = await client.get(f"/api/v1/patients/{pat_b.id}", headers={"Authorization": f"Bearer {admin_tok}"})
            assert r_pat.status_code in (401, 403, 404), f"Platform admin leaked patient: {r_pat.status_code}"

            # 4. Cross-tenant SaaS access denial (Doc B cannot suspend Org A)
            r_xtenant = await client.post(f"/api/v1/saas/tenants/{org_a_id}/suspend", json={"reason": "hijack"}, headers={"Authorization": f"Bearer {doc_b_tok}"})
            assert r_xtenant.status_code == 403, r_xtenant.text

            # 5. Subscription activation + commercial & safety entitlements
            r_act = await client.post("/api/v1/saas/subscriptions/activate", json={"organization_id": org_a_id, "plan_id": plan_id, "billing_provider": "MOCK"}, headers={"Authorization": f"Bearer {admin_tok}"})
            assert r_act.status_code == 201, r_act.text
            sub_id = r_act.json()["id"]

            r_ent_comm = await client.get(f"/api/v1/saas/entitlements/{org_a_id}/ai_clinical_copilot", headers={"Authorization": f"Bearer {admin_tok}"})
            assert r_ent_comm.status_code == 200 and r_ent_comm.json()["allowed"] is True, r_ent_comm.text

            # 6. Cancel subscription -> commercial blocked, safety fail-open
            r_can = await client.post(f"/api/v1/saas/subscriptions/{sub_id}/cancel", json={"reason": "test"}, headers={"Authorization": f"Bearer {admin_tok}"})
            assert r_can.status_code == 200, r_can.text

            r_ent_blocked = await client.get(f"/api/v1/saas/entitlements/{org_a_id}/ai_clinical_copilot", headers={"Authorization": f"Bearer {admin_tok}"})
            assert r_ent_blocked.json()["allowed"] is False, r_ent_blocked.text

            r_ent_safe = await client.get(f"/api/v1/saas/entitlements/{org_a_id}/PRESCRIPTION_SAFETY", headers={"Authorization": f"Bearer {admin_tok}"})
            assert r_ent_safe.json()["allowed"] is True, r_ent_safe.text

            # 7. Usage metering & quota enforcement
            r_use = await client.post("/api/v1/saas/usage/record", json={
                "organization_id": org_a_id, "feature_key": "ai_clinical_copilot", "quantity": 2, "unit": "INFERENCE", "idempotency_key": f"use-{suffix}"
            }, headers={"Authorization": f"Bearer {admin_tok}"})
            assert r_use.status_code == 201, r_use.text

            r_q = await client.get(f"/api/v1/saas/usage/quota/{org_a_id}/ai_clinical_copilot", headers={"Authorization": f"Bearer {admin_tok}"})
            assert r_q.status_code == 200, r_q.text

            # 8. Mock billing + idempotent webhook processing
            provider = get_billing_provider("mock")
            cust = await provider.create_customer(organization_id=org_a_id, email=f"hospa-{suffix}@medivora.test", name=f"Hospital A {suffix}")
            sub_res = await provider.create_subscription(external_customer_id=cust.external_customer_id, plan_code=f"pro-{suffix}", trial_days=14)
            assert sub_res.external_subscription_id.startswith("mock_sub_")

            raw_body = json.dumps({
                "event_type": "payment.succeeded",
                "external_event_id": f"evt-{suffix}",
                "organization_id": org_a_id,
                "amount_minor_units": 19900,
                "currency_code": "USD",
            }).encode("utf-8")
            sig = provider.sign_payload(raw_body)
            wp = WebhookProcessor(provider)
            res1 = await wp.process_webhook(db=db, raw_body=raw_body, signature_header=sig)
            res2 = await wp.process_webhook(db=db, raw_body=raw_body, signature_header=sig)
            assert res1.status == "processed" and res2.status == "duplicate", (res1, res2)

            # 9. Offboarding dual-approval, retention & legal hold
            r_off_hold = await client.post("/api/v1/saas/offboarding/request", json={"organization_id": org_a_id, "reason": "end", "retention_days": 0, "legal_hold": True}, headers={"Authorization": f"Bearer {admin_tok}"})
            assert r_off_hold.status_code in (200, 201), r_off_hold.text
            off_id = r_off_hold.json()["id"]
            r_fail_hold = await client.post(f"/api/v1/saas/offboarding/{off_id}/complete", json={"secondary_admin_id": admin_id2, "delete_clinical_records": True}, headers={"Authorization": f"Bearer {admin_tok}"})
            assert r_fail_hold.status_code == 400, r_fail_hold.text

            # 10. Retention block + dual-approval non-destructive completion on second org
            r_reg2 = await client.post("/api/v1/saas/tenants/register", json={"name": f"Hospital C {suffix}", "contact_email": f"hospc-{suffix}@medivora.test", "plan_id": plan_id})
            assert r_reg2.status_code in (200, 201), r_reg2.text
            org_c_id = r_reg2.json()["id"]
            r_off_ret = await client.post("/api/v1/saas/offboarding/request", json={"organization_id": org_c_id, "reason": "retention check", "retention_days": 90, "legal_hold": False}, headers={"Authorization": f"Bearer {admin_tok}"})
            assert r_off_ret.status_code in (200, 201), r_off_ret.text
            off_c_id = r_off_ret.json()["id"]
            r_fail_ret = await client.post(f"/api/v1/saas/offboarding/{off_c_id}/complete", json={"secondary_admin_id": admin_id2, "delete_clinical_records": True}, headers={"Authorization": f"Bearer {admin_tok}"})
            assert r_fail_ret.status_code == 400, r_fail_ret.text
            r_fail_same = await client.post(f"/api/v1/saas/offboarding/{off_c_id}/complete", json={"secondary_admin_id": admin_id, "delete_clinical_records": True}, headers={"Authorization": f"Bearer {admin_tok}"})
            assert r_fail_same.status_code == 400, r_fail_same.text
            r_ok_dual = await client.post(f"/api/v1/saas/offboarding/{off_c_id}/complete", json={"secondary_admin_id": admin_id2, "delete_clinical_records": False}, headers={"Authorization": f"Bearer {admin_tok}"})
            assert r_ok_dual.status_code == 200 and r_ok_dual.json()["status"] == "COMPLETED" and r_ok_dual.json()["clinical_records_deleted"] is False, r_ok_dual.text

        print("CONTAINER_SAAS_E2E_OK", json.dumps({
            "org_a_id": org_a_id,
            "platform_admin_clinical_status": r_pat.status_code,
            "cross_tenant_status": r_xtenant.status_code,
            "commercial_active": True,
            "commercial_cancelled": False,
            "safety_cancelled": True,
            "usage_recorded_qty": r_use.json()["quantity"],
            "webhook_first": res1.status,
            "webhook_dup": res2.status,
            "legal_hold_blocked_status": r_fail_hold.status_code,
            "retention_blocked_status": r_fail_ret.status_code,
            "single_admin_blocked_status": r_fail_same.status_code,
            "dual_approval_completed": r_ok_dual.json()["status"],
            "clinical_records_deleted": r_ok_dual.json()["clinical_records_deleted"],
        }))

asyncio.run(main())
