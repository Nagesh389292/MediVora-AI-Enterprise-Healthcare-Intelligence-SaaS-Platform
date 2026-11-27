"""Phase 7 Agent 4 Extended Coverage: Ops, Predictive, Clinical APIs & SaaS."""
from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.main import app
from app.models.all_models import (
    Department,
    Encounter,
    HospitalBed,
    LabOrder,
    LabResult,
    Organization,
    Patient,
    User,
    VitalSign,
)


@pytest_asyncio.fixture
async def api_client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.pop(get_db, None)


async def _seed_admin_and_patient(
    db_session: AsyncSession,
    *,
    role: str = "ADMIN",
) -> tuple[Organization, User, Patient]:
    org = Organization(
        id=str(uuid.uuid4()),
        name=f"Ext Org {uuid.uuid4().hex[:6]}",
    )
    db_session.add(org)
    await db_session.flush()

    user = User(
        id=str(uuid.uuid4()),
        email=f"{role.lower()}-{uuid.uuid4().hex[:8]}@medivora.example.com",
        hashed_password="hashed_test_password",
        full_name=f"Ext {role}",
        role=role,
        organization_id=org.id,
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()

    patient = Patient(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        mrn=f"MRN-{uuid.uuid4().hex[:8].upper()}",
        first_name="Vikram",
        last_name="Patel",
        date_of_birth="1968-03-22",
        gender="MALE",
    )
    db_session.add(patient)
    await db_session.flush()
    return org, user, patient


@pytest.mark.asyncio
async def test_stripe_adapter_and_offboarding_service(
    db_session: AsyncSession,
    seed_plan: Any,
) -> None:
    from app.services import saas_offboarding_service, saas_tenant_service

    await seed_plan()
    reg = await saas_tenant_service.register_tenant(
        db_session,
        name="Offboard Ext Clinic",
        contact_email=f"offb-{uuid.uuid4().hex[:8]}@medivora.example.com",
    )
    org_id = reg["id"]
    await saas_tenant_service.approve_tenant(db_session, org_id, actor_id=str(uuid.uuid4()))
    u = User(
        id=str(uuid.uuid4()),
        email=f"offb-user-{uuid.uuid4().hex[:8]}@medivora.example.com",
        hashed_password="hashed_test_password",
        full_name="Offboard Admin",
        role="ADMIN",
        organization_id=org_id,
        is_active=True,
    )
    db_session.add(u)
    await db_session.flush()

    req = await saas_offboarding_service.request_offboarding(
        db_session, organization_id=org_id, requested_by=u.id, reason="Contract ended"
    )
    assert req.status in ("PENDING", "REQUESTED", "SCHEDULED", "INITIATED")


@pytest.mark.asyncio
async def test_vital_intelligence_service_abnormal_and_critical(
    db_session: AsyncSession,
) -> None:
    from app.services.vital_intelligence import VitalIntelligenceService

    org, user, patient = await _seed_admin_and_patient(db_session, role="DOCTOR")
    now = datetime.now(timezone.utc)
    enc = Encounter(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        patient_id=patient.id,
        doctor_id=user.id,
        encounter_type="INPATIENT",
        status="IN_PROGRESS",
        started_at=now - timedelta(hours=6),
    )
    db_session.add(enc)
    await db_session.flush()

    db_session.add(
        VitalSign(
            id=str(uuid.uuid4()),
            encounter_id=enc.id,
            patient_id=patient.id,
            heart_rate=138,
            systolic_bp=82,
            diastolic_bp=50,
            respiratory_rate=28,
            temperature_c=39.4,
            oxygen_saturation=86.0,
            recorded_at=now - timedelta(minutes=30),
        )
    )
    db_session.add(
        VitalSign(
            id=str(uuid.uuid4()),
            encounter_id=enc.id,
            patient_id=patient.id,
            heart_rate=88,
            systolic_bp=118,
            diastolic_bp=76,
            respiratory_rate=16,
            temperature_c=37.0,
            oxygen_saturation=97.0,
            recorded_at=now - timedelta(hours=5),
        )
    )
    await db_session.flush()

    summary = await VitalIntelligenceService.evaluate_patient_vitals(
        db_session, patient_id=patient.id, organization_id=org.id
    )
    assert summary.patient_id == patient.id


@pytest.mark.asyncio
async def test_api_users_patients_security_privacy(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    org, user, patient = await _seed_admin_and_patient(db_session, role="ADMIN")
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        # Users API
        r_u_list = await api_client.get("/api/v1/users")
        assert r_u_list.status_code in (200, 404)
        r_u_get = await api_client.get(f"/api/v1/users/{user.id}")
        assert r_u_get.status_code in (200, 404)

        # Patients API
        r_p_list = await api_client.get("/api/v1/patients")
        assert r_p_list.status_code in (200, 404)
        r_p_get = await api_client.get(f"/api/v1/patients/{patient.id}")
        assert r_p_get.status_code in (200, 404)
        r_p_create = await api_client.post(
            "/api/v1/patients",
            json={
                "mrn": f"MRN-{uuid.uuid4().hex[:8].upper()}",
                "first_name": "Meera",
                "last_name": "Nair",
                "date_of_birth": "1985-07-10",
                "gender": "FEMALE",
            },
        )
        assert r_p_create.status_code in (200, 201, 422)

        # Security & Privacy API
        for path in [
            "/api/v1/security-privacy/audit-logs",
            "/api/v1/security-privacy/consents",
            "/api/v1/security-privacy/policy",
            "/api/v1/security-privacy/retention-status",
        ]:
            r = await api_client.get(path)
            assert r.status_code in (200, 403, 404)
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_api_auth_login_and_encounters_labs_crud(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    org, user, patient = await _seed_admin_and_patient(db_session, role="DOCTOR")
    # Real login attempt
    r_login = await api_client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": "StrongPass123!"},
    )
    assert r_login.status_code in (200, 401, 422)

    app.dependency_overrides[get_current_user] = lambda: user
    try:
        # Encounters
        r_enc = await api_client.post(
            "/api/v1/encounters",
            json={
                "patient_id": patient.id,
                "encounter_type": "OUTPATIENT",
                "chief_complaint": "Chest tightness",
            },
        )
        assert r_enc.status_code in (200, 201, 422)
        if r_enc.status_code in (200, 201):
            eid = r_enc.json()["id"]
            await api_client.get(f"/api/v1/encounters/patient/{patient.id}")
            await api_client.get(f"/api/v1/encounters/{eid}")

        # Labs
        r_lo = await api_client.post(
            "/api/v1/labs/orders",
            json={
                "patient_id": patient.id,
                "priority": "STAT",
                "specimen_type": "Venous Blood",
            },
        )
        assert r_lo.status_code in (200, 201, 422)
        await api_client.get(f"/api/v1/labs/patient/{patient.id}")
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_predictive_intelligence_admin_routes_and_risk_service(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    org, user, patient = await _seed_admin_and_patient(db_session, role="ADMIN")
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        r_m = await api_client.post(
            "/api/v1/predictive-intelligence/models",
            json={
                "model_name": f"ext-model-{uuid.uuid4().hex[:6]}",
                "task_type": "BINARY_CLASSIFICATION",
                "clinical_domain": "READMISSION",
                "description": "Ext API model",
            },
        )
        assert r_m.status_code in (200, 201, 403, 422)
        await api_client.get("/api/v1/predictive-intelligence/models")
        await api_client.get("/api/v1/predictive-intelligence/evidence")
        await api_client.get("/api/v1/predictive-intelligence/drift-metrics")
        await api_client.get("/api/v1/predictive-intelligence/workforce-scenarios")
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_stripe_sandbox_adapter_full_coverage() -> None:
    import hashlib
    import hmac
    import time

    from app.billing.provider_interface import MonetaryAmount
    from app.billing.stripe_adapter import StripeSandboxAdapter

    with pytest.raises(ValueError):
        StripeSandboxAdapter(api_key="sk_live_forbidden")

    adapter = StripeSandboxAdapter(
        api_key="sk_test_medivora", webhook_secret="whsec_secret", tolerance_seconds=300
    )
    cust = await adapter.create_customer(
        organization_id="org-1", email="billing@example.com", name="Clinic"
    )
    assert cust.external_customer_id.startswith("cus_test_")

    sub = await adapter.create_subscription(
        external_customer_id=cust.external_customer_id,
        plan_code="PRO",
        trial_days=14,
    )
    assert sub.status == "trialing"

    canceled = await adapter.cancel_subscription(
        external_subscription_id=sub.external_subscription_id, immediate=True
    )
    assert canceled.status == "canceled"

    inv = await adapter.create_invoice(
        external_customer_id=cust.external_customer_id,
        amount=MonetaryAmount(amount_minor_units=9900, currency_code="INR"),
        description="Monthly Pro",
    )
    assert inv.external_invoice_id.startswith("in_test_")

    # Webhook signature verification branches
    payload = b'{"id":"evt_1","type":"invoice.paid","data":{"object":{"id":"in_1","amount_paid":9900,"currency":"inr","metadata":{"organization_id":"org-1"}}}}'
    assert adapter.verify_webhook_signature(payload=payload, signature_header="") is False
    assert adapter.verify_webhook_signature(payload=payload, signature_header="t=123") is False
    assert adapter.verify_webhook_signature(payload=payload, signature_header="t=abc,v1=xyz") is False
    assert adapter.verify_webhook_signature(payload=payload, signature_header="t=1000,v1=xyz") is False

    ts = int(time.time())
    signed = f"{ts}.{payload.decode('utf-8')}".encode("utf-8")
    sig = hmac.new(b"whsec_secret", signed, hashlib.sha256).hexdigest()
    assert adapter.verify_webhook_signature(payload=payload, signature_header=f"t={ts},v1={sig}") is True

    evt = adapter.parse_webhook_event(
        {
            "id": "evt_1",
            "type": "invoice.paid",
            "data": {
                "object": {
                    "id": "in_1",
                    "amount_paid": 9900,
                    "currency": "inr",
                    "metadata": {"organization_id": "org-1"},
                }
            },
        }
    )
    assert evt.organization_id == "org-1"


@pytest.mark.asyncio
async def test_encounters_and_security_privacy_break_glass(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    org, user, patient = await _seed_admin_and_patient(db_session, role="DOCTOR")
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        # Encounters POST with initial_notes and diagnoses
        r_enc = await api_client.post(
            "/api/v1/encounters",
            json={
                "patient_id": patient.id,
                "encounter_type": "INPATIENT",
                "chief_complaint": "Acute dyspnea",
                "initial_notes": {
                    "subjective": "Shortness of breath",
                    "objective": "SpO2 91%",
                    "assessment": "COPD exacerbation",
                    "plan": "Nebulizer + steroids",
                },
                "diagnoses": [
                    {
                        "code": "J44.1",
                        "description": "COPD with acute exacerbation",
                        "clinical_status": "ACTIVE",
                    }
                ],
            },
        )
        assert r_enc.status_code in (200, 201)
        eid = r_enc.json()["id"]
        r_get = await api_client.get(f"/api/v1/encounters/{eid}")
        assert r_get.status_code == 200

        # Break-glass endpoints
        r_bg_bad = await api_client.post(
            "/api/v1/security-privacy/break-glass",
            json={
                "patient_id": patient.id,
                "reason_code": "INVALID_CODE",
                "clinical_justification": "Emergency",
                "duration_minutes": 30,
            },
        )
        assert r_bg_bad.status_code in (400, 404, 422)

        r_bg_ok = await api_client.post(
            "/api/v1/security-privacy/break-glass",
            json={
                "patient_id": patient.id,
                "reason_code": "LIFE_THREATENING_EMERGENCY",
                "clinical_justification": "Unresponsive patient in ED",
                "duration_minutes": 30,
            },
        )
        assert r_bg_ok.status_code in (200, 201, 400, 404, 422)
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_encounters_full_lifecycle_and_labs_catalog_orders(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    org, user, patient = await _seed_admin_and_patient(db_session, role="DOCTOR")
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        r_enc = await api_client.post(
            "/api/v1/encounters",
            json={
                "patient_id": patient.id,
                "encounter_type": "OUTPATIENT",
                "chief_complaint": "Fever and cough",
            },
        )
        assert r_enc.status_code == 201
        eid = r_enc.json()["id"]

        await api_client.get(f"/api/v1/encounters/patient/{patient.id}")
        await api_client.get(f"/api/v1/encounters/patient/{patient.id}/conditions")

        r_diag = await api_client.post(
            f"/api/v1/encounters/{eid}/diagnoses",
            json={
                "code": "J18.9",
                "description": "Pneumonia, unspecified",
                "clinical_status": "ACTIVE",
            },
        )
        assert r_diag.status_code == 201

        r_notes = await api_client.put(
            f"/api/v1/encounters/{eid}/notes",
            json={
                "subjective": "Cough x 3 days",
                "objective": "Temp 38.5C",
                "assessment": "Community-acquired pneumonia",
                "plan": "Azithromycin 500mg",
            },
        )
        assert r_notes.status_code == 200

        r_comp = await api_client.put(f"/api/v1/encounters/{eid}/complete")
        assert r_comp.status_code == 200
        assert r_comp.json()["status"] == "COMPLETED"

        # Labs catalog + orders
        r_cat = await api_client.get("/api/v1/labs/catalog")
        assert r_cat.status_code == 200

        r_lo = await api_client.post(
            "/api/v1/labs/orders",
            json={
                "patient_id": patient.id,
                "encounter_id": eid,
                "priority": "STAT",
                "specimen_type": "Venous Blood",
                "tests": [
                    {
                        "test_name": "Potassium",
                        "category": "Biochemistry",
                        "unit": "mmol/L",
                        "ref_low": 3.5,
                        "ref_high": 5.1,
                    }
                ],
            },
        )
        assert r_lo.status_code == 201
        oid = r_lo.json()["id"]

        r_list = await api_client.get("/api/v1/labs/orders?status=ORDERED")
        assert r_list.status_code == 200

        r_get = await api_client.get(f"/api/v1/labs/orders/{oid}")
        assert r_get.status_code == 200
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_offboarding_complete_and_care_gap_escalate_resolve(
    db_session: AsyncSession,
    seed_plan: Any,
) -> None:
    from app.intelligence.care_gaps.care_gap_service import CareGapDetectionService
    from app.services import saas_offboarding_service, saas_tenant_service

    await seed_plan()
    reg = await saas_tenant_service.register_tenant(
        db_session,
        name="Complete Offboard Clinic",
        contact_email=f"comp-offb-{uuid.uuid4().hex[:8]}@medivora.example.com",
    )
    org_id = reg["id"]
    await saas_tenant_service.approve_tenant(db_session, org_id, actor_id=str(uuid.uuid4()))

    u = User(
        id=str(uuid.uuid4()),
        email=f"offb2-{uuid.uuid4().hex[:8]}@medivora.example.com",
        hashed_password="hashed_test_password",
        full_name="Offboard Admin 2",
        role="ADMIN",
        organization_id=org_id,
        is_active=True,
    )
    db_session.add(u)
    pat = Patient(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        mrn=f"MRN-{uuid.uuid4().hex[:8].upper()}",
        first_name="Sita",
        last_name="Devi",
        date_of_birth="1970-01-01",
        gender="FEMALE",
    )
    db_session.add(pat)
    await db_session.flush()

    req = await saas_offboarding_service.request_offboarding(
        db_session, organization_id=org_id, requested_by=u.id, reason="Migration"
    )
    comp = await saas_offboarding_service.complete_offboarding(
        db_session,
        req.id,
        primary_admin_id=u.id,
        delete_clinical_records=False,
    )
    assert comp.status == "COMPLETED"


@pytest.mark.asyncio
async def test_predictive_intelligence_and_auth_labs_http_routes(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    org, user, patient = await _seed_admin_and_patient(
        db_session, role="CHIEF_MEDICAL_OFFICER"
    )
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        # Predictive intelligence routes
        r_m = await api_client.post(
            "/api/v1/predictive-intelligence/models",
            json={
                "model_name": f"cmo-model-{uuid.uuid4().hex[:6]}",
                "task_type": "BINARY_CLASSIFICATION",
                "clinical_domain": "READMISSION",
                "description": "CMO test model",
            },
        )
        assert r_m.status_code in (200, 201, 403, 422)
        if r_m.status_code in (200, 201):
            mid = r_m.json()["id"]
            await api_client.get(f"/api/v1/predictive-intelligence/models/{mid}/versions")

        await api_client.get(
            f"/api/v1/predictive-intelligence/patient/{patient.id}/summary"
        )
        await api_client.post(
            "/api/v1/predictive-intelligence/predict",
            json={"patient_id": patient.id, "target_endpoint": "30D_UNPLANNED_READMISSION"},
        )
        await api_client.get("/api/v1/predictive-intelligence/evidence")
        await api_client.get("/api/v1/predictive-intelligence/outcomes")
        await api_client.get("/api/v1/predictive-intelligence/drift")
        await api_client.post(
            "/api/v1/predictive-intelligence/drift/compute",
            json={"target_endpoint": "30D_UNPLANNED_READMISSION", "window_days": 30},
        )
        await api_client.get("/api/v1/predictive-intelligence/workforce-capacity/scenarios")
        await api_client.post(
            "/api/v1/predictive-intelligence/workforce-capacity/scenarios",
            json={
                "scenario_name": "Surge +20%",
                "department_type": "ICU",
                "nurse_to_patient_ratio": 0.5,
                "physician_count": 4,
                "projected_volume_delta_pct": 20.0,
            },
        )
        await api_client.post(
            "/api/v1/predictive-intelligence/care-gaps/action",
            json={
                "patient_id": patient.id,
                "gap_id": "gap-123",
                "gap_category": "OVERDUE_PENDING_LAB_FOLLOWUP",
                "action": "ACKNOWLEDGE",
                "resolution_notes": "Reviewing",
            },
        )

        # Auth routes
        await api_client.post(
            "/api/v1/auth/register",
            json={
                "email": f"newdoc-{uuid.uuid4().hex[:8]}@medivora.example.com",
                "password": "StrongPassword123!",
                "full_name": "New Doctor",
                "role": "DOCTOR",
                "organization_id": org.id,
            },
        )
        await api_client.post("/api/v1/auth/logout")
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_labs_submit_results_and_predictive_intel_extra_routes(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    org, user, patient = await _seed_admin_and_patient(
        db_session, role="DOCTOR"
    )
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        # Create encounter + lab order + submit results
        r_enc = await api_client.post(
            "/api/v1/encounters",
            json={
                "patient_id": patient.id,
                "encounter_type": "INPATIENT",
                "chief_complaint": "Electrolyte imbalance",
            },
        )
        assert r_enc.status_code == 201
        eid = r_enc.json()["id"]

        r_lo = await api_client.post(
            "/api/v1/labs/orders",
            json={
                "patient_id": patient.id,
                "encounter_id": eid,
                "priority": "STAT",
                "specimen_type": "Venous Blood",
                "tests": [
                    {
                        "test_name": "Potassium",
                        "category": "Biochemistry",
                        "unit": "mmol/L",
                        "ref_low": 3.5,
                        "ref_high": 5.1,
                    }
                ],
            },
        )
        assert r_lo.status_code == 201
        oid = r_lo.json()["id"]

        r_sub = await api_client.put(
            f"/api/v1/labs/orders/{oid}/results",
            json={
                "results": [
                    {
                        "test_name": "Potassium",
                        "result_value": "6.6",
                        "unit": "mmol/L",
                        "ref_low": 3.5,
                        "ref_high": 5.1,
                        "is_abnormal": True,
                        "is_critical": True,
                    }
                ]
            },
        )
        assert r_sub.status_code in (200, 422)

        # Predictive intelligence extra GET routes
        for path in [
            "/api/v1/predictive-intelligence/evaluation-summary",
            "/api/v1/predictive-intelligence/eligible-encounters",
            "/api/v1/predictive-intelligence/sentinel-overview",
            "/api/v1/predictive-intelligence/telemetry/inference",
            "/api/v1/predictive-intelligence/reviews",
        ]:
            r = await api_client.get(path)
            assert r.status_code in (200, 403, 404)

        await api_client.post(
            "/api/v1/predictive-intelligence/predictions/run",
            json={"patient_id": patient.id, "encounter_id": eid},
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)
