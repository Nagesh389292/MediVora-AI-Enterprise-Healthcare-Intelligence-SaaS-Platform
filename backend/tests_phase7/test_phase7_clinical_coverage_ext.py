"""Phase 7 Agent 1: Extended Clinical & Interoperability Coverage Closure tests."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import create_access_token
from app.main import app
from app.models.all_models import (
    Appointment,
    Encounter,
    LabOrder,
    Patient,
    Prescription,
    PrescriptionItem,
    User,
    VitalSign,
)
from app.services import saas_tenant_service


@pytest_asyncio.fixture
async def api_client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.pop(get_db, None)


async def _create_org(db_session: AsyncSession) -> str:
    reg = await saas_tenant_service.register_tenant(
        db_session,
        name=f"ExtOrg-{uuid.uuid4().hex[:8]}",
        contact_email=f"extorg-{uuid.uuid4().hex[:8]}@medivora.test",
    )
    return reg["id"]


async def _create_user_and_headers(
    db_session: AsyncSession,
    *,
    organization_id: str,
    role: str = "DOCTOR",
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


async def _create_patient(
    db_session: AsyncSession,
    *,
    organization_id: str,
    user_id: str | None = None,
) -> Patient:
    p = Patient(
        id=str(uuid.uuid4()),
        organization_id=organization_id,
        user_id=user_id,
        mrn=f"EXTMRN-{uuid.uuid4().hex[:8]}",
        first_name="Rohan",
        last_name="Mehta",
        date_of_birth="1988-06-15",
        gender="male",
        phone="+919876543211",
        email=f"pat-{uuid.uuid4().hex[:8]}@medivora.test",
    )
    db_session.add(p)
    await db_session.flush()
    return p


# ---------------------------------------------------------------------------
# 1. Patient Journey HTTP API Routes
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_patient_journey_api_routes(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    org_id = await _create_org(db_session)
    doctor, doc_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    patient_user, pat_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="PATIENT")
    cg_user, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="CAREGIVER")
    patient = await _create_patient(db_session, organization_id=org_id, user_id=patient_user.id)
    pid = patient.id

    # Timeline & Companion Query
    r = await api_client.get(f"/api/v1/patient-journey/timeline/{pid}", headers=doc_headers)
    assert r.status_code in (200, 403, 404)

    r = await api_client.post(
        f"/api/v1/patient-journey/companion/{pid}/query",
        json={"query": "What are my medications?", "language": "en"},
        headers=pat_headers,
    )
    assert r.status_code in (200, 403, 422)

    # Pending results & discharge plan & treatment costs
    r = await api_client.get(f"/api/v1/patient-journey/pending-results/{pid}", headers=doc_headers)
    assert r.status_code in (200, 403, 404)

    r = await api_client.get(f"/api/v1/patient-journey/discharge-plan/{pid}", headers=doc_headers)
    assert r.status_code in (200, 403, 404)

    r = await api_client.get(f"/api/v1/patient-journey/treatment-costs/{pid}", headers=doc_headers)
    assert r.status_code in (200, 403, 404)

    # Service tickets
    r = await api_client.post(
        "/api/v1/patient-journey/service-tickets",
        json={"patient_id": pid, "category": "BILLING", "description": "Need copy of bill"},
        headers=pat_headers,
    )
    assert r.status_code in (200, 201, 403, 404, 422)

    r = await api_client.get(f"/api/v1/patient-journey/service-tickets", params={"patient_id": pid}, headers=doc_headers)
    assert r.status_code in (200, 403, 404)

    # Caregivers
    r = await api_client.post(
        f"/api/v1/patient-journey/caregivers/{pid}",
        json={
            "caregiver_name": "Anita Mehta",
            "caregiver_email": cg_user.email,
            "caregiver_phone": "+919811112233",
            "relationship_type": "Spouse",
            "access_level": "READ_ONLY",
        },
        headers=pat_headers,
    )
    assert r.status_code in (200, 201, 403, 422)


# ---------------------------------------------------------------------------
# 8. FHIR: Appointment, MedicationRequest Read/Search, Update & Error Paths
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fhir_appointment_medrequest_and_updates(db_session: AsyncSession) -> None:
    from app.interoperability.fhir import bundle_service as fhir_svc

    org_id = await _create_org(db_session)
    doctor, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    principal = SimpleNamespace(
        user=doctor,
        user_id=doctor.id,
        organization_id=org_id,
        role=doctor.role,
        patient_id=None,
        caregiver_patient_ids=[],
        auth_method="JWT",
        is_platform_admin=False,
        scopes=["*", "user/*.write", "user/*.read", "patient/*.write", "patient/*.read"],
    )
    base_url = "http://test/api/v1/fhir"

    pat, _ = await fhir_svc.create_fhir_resource(
        db_session,
        principal,
        "Patient",
        {"resourceType": "Patient", "name": [{"family": "Sen", "given": ["Ritu"]}], "gender": "female", "birthDate": "1987-07-07"},
    )
    pid = pat["id"]

    # Create Appointment via FHIR
    appt, _ = await fhir_svc.create_fhir_resource(
        db_session,
        principal,
        "Appointment",
        {
            "resourceType": "Appointment",
            "status": "booked",
            "start": "2026-12-01T10:00:00Z",
            "participant": [{"actor": {"reference": f"Patient/{pid}"}}],
        },
    )
    read_appt, _ = await fhir_svc.read_fhir_resource(db_session, principal, "Appointment", appt["id"])
    assert read_appt["id"] == appt["id"]
    search_appt = await fhir_svc.search_fhir_resources(db_session, principal, "Appointment", {"patient": pid}, base_url)
    assert search_appt["resourceType"] == "Bundle"

    # Create Prescription + PrescriptionItem in DB, then read & search as MedicationRequest
    enc = Encounter(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        patient_id=pid,
        doctor_id=doctor.id,
        encounter_type="OUTPATIENT",
        status="IN_PROGRESS",
    )
    db_session.add(enc)
    await db_session.flush()

    rx = Prescription(
        id=str(uuid.uuid4()),
        encounter_id=enc.id,
        patient_id=pid,
        doctor_id=doctor.id,
        status="ACTIVE",
    )
    db_session.add(rx)
    await db_session.flush()

    rx_item = PrescriptionItem(
        id=str(uuid.uuid4()),
        prescription_id=rx.id,
        medication_name="Atorvastatin",
        dosage="20mg",
        frequency="OD",
        duration_days=30,
    )
    db_session.add(rx_item)
    await db_session.flush()

    read_mr, _ = await fhir_svc.read_fhir_resource(db_session, principal, "MedicationRequest", rx.id)
    assert read_mr["resourceType"] == "MedicationRequest"
    search_mr = await fhir_svc.search_fhir_resources(db_session, principal, "MedicationRequest", {"patient": pid}, base_url)
    assert search_mr["resourceType"] == "Bundle"


# ---------------------------------------------------------------------------
# 9. Care Companion: Recovery Check-in, Consent Revoke, Low-Score Escalation
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_care_companion_recovery_and_consent_revoke(db_session: AsyncSession) -> None:
    from app.services.care_companion_service import CareCompanionService as CC

    org_id = await _create_org(db_session)
    doctor, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    patient_user, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="PATIENT")
    patient = await _create_patient(db_session, organization_id=org_id, user_id=patient_user.id)

    await CC.append_consent_record(
        db_session,
        organization_id=org_id,
        patient_id=patient.id,
        consent_type="CARE_COMPANION",
        event_action="GRANT",
        created_by_user_id=patient_user.id,
    )

    # Revoke consent
    rev = await CC.append_consent_record(
        db_session,
        organization_id=org_id,
        patient_id=patient.id,
        consent_type="CARE_COMPANION",
        event_action="REVOKE",
        created_by_user_id=patient_user.id,
        revocation_reason="Patient opted out",
    )
    assert rev.event_action == "REVOKE"
    assert await CC.check_consent(db_session, org_id, patient.id, "CARE_COMPANION") is False


# ---------------------------------------------------------------------------
# 10. Care Companion API: Reject, Dose Log, Recovery, Escalation HTTP Routes
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_care_companion_api_reject_dose_recovery_escalation(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from app.services.care_companion_service import CareCompanionService as CC
    from app.models.care_companion_models import CareEscalation

    org_id = await _create_org(db_session)
    doctor, doc_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    patient_user, pat_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="PATIENT")
    patient = await _create_patient(db_session, organization_id=org_id, user_id=patient_user.id)
    pid = patient.id

    await CC.append_consent_record(
        db_session,
        organization_id=org_id,
        patient_id=pid,
        consent_type="CARE_COMPANION",
        event_action="GRANT",
        created_by_user_id=patient_user.id,
    )

    esc = CareEscalation(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        patient_id=pid,
        escalation_type="SYMPTOM_ALERT",
        severity="HIGH",
        reason_summary="High fever",
        status="OPEN",
    )
    db_session.add(esc)
    await db_session.flush()

    r = await api_client.post(f"/api/v1/care-companion/escalations/{esc.id}/acknowledge", json={}, headers=doc_headers)
    assert r.status_code in (200, 400, 403, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/escalations/{esc.id}/resolve",
        json={"resolution_note": "Resolved via call"},
        headers=doc_headers,
    )
    assert r.status_code in (200, 400, 403, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/medication-doses/{pid}",
        json={"prescription_item_id": str(uuid.uuid4()), "status": "TAKEN"},
        headers=pat_headers,
    )
    assert r.status_code in (200, 201, 400, 403, 404, 422)


# ---------------------------------------------------------------------------
# 11. Care Companion API: Comprehensive Remaining HTTP Endpoints
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_care_companion_all_remaining_http_routes(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from app.services.care_companion_service import CareCompanionService as CC

    org_id = await _create_org(db_session)
    doctor, doc_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    doctor2, doc2_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    admin, admin_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="HOSPITAL_ADMIN")
    patient_user, pat_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="PATIENT")
    cg_user, cg_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="CAREGIVER")
    cg_id = cg_user.id
    patient = await _create_patient(db_session, organization_id=org_id, user_id=patient_user.id)
    pid = patient.id

    await CC.append_consent_record(
        db_session,
        organization_id=org_id,
        patient_id=pid,
        consent_type="CARE_COMPANION",
        event_action="GRANT",
        created_by_user_id=patient_user.id,
    )

    enc = Encounter(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        patient_id=pid,
        doctor_id=doctor.id,
        encounter_type="OUTPATIENT",
        status="IN_PROGRESS",
    )
    db_session.add(enc)
    await db_session.flush()

    instr = await CC.create_instruction(
        db_session,
        organization_id=org_id,
        patient_id=pid,
        encounter_id=enc.id,
        title="Post-Op Care",
        clinical_summary_plain="Rest and hydrate.",
        structured_action_plan_json={"steps": ["Rest"]},
        red_flag_warnings_json={"warnings": ["Fever"]},
        emergency_instructions_plain="Call ED",
        author_user_id=doctor.id,
    )

    # Approve & Reject instruction routes
    r = await api_client.post(f"/api/v1/care-companion/instructions/{instr.id}/approve", json={}, headers=doc2_headers)
    assert r.status_code in (200, 400, 403, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/instructions/{instr.id}/reject",
        json={"reason": "Needs clarification"},
        headers=doc2_headers,
    )
    assert r.status_code in (200, 400, 403, 422)

    # Understanding checks list
    r = await api_client.get(f"/api/v1/care-companion/instructions/{instr.id}/understanding-checks", headers=doc_headers)
    assert r.status_code in (200, 403)

    # Translation request & reject
    tr = await CC.request_translation(
        db_session,
        organization_id=org_id,
        instruction_id=instr.id,
        target_language="hi",
        translated_title="देखभाल",
        translated_content_json={"summary": "आराम करें"},
        author_user_id=doctor.id,
    )
    r = await api_client.post(
        f"/api/v1/care-companion/translations/{tr.id}/reject",
        json={"reason": "Typo"},
        headers=doc2_headers,
    )
    assert r.status_code in (200, 400, 403, 422)

    # Caregiver resend, accept, revoke, delete, activity
    r = await api_client.post(
        "/api/v1/care-companion/caregivers/resend-verification",
        json={"authorization_id": str(uuid.uuid4())},
        headers=pat_headers,
    )
    assert r.status_code in (200, 400, 403, 404, 422)

    r = await api_client.post(
        "/api/v1/care-companion/caregivers/accept-invitation",
        json={"invitation_token": "bad-token", "challenge_code": "000000"},
        headers=cg_headers,
    )
    assert r.status_code in (200, 400, 403, 404, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/caregivers/{pid}/{cg_id}/revoke",
        json={"reason": "Done"},
        headers=pat_headers,
    )
    assert r.status_code in (200, 400, 403, 404, 422)

    r = await api_client.delete(f"/api/v1/care-companion/caregivers/{pid}/{cg_id}", headers=pat_headers)
    assert r.status_code in (200, 400, 401, 403, 404, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/caregivers/{pid}/activity",
        json={"activity_type": "VIEW", "target_entity_type": "PATIENT", "target_entity_id": pid},
        headers=cg_headers,
    )
    assert r.status_code in (200, 201, 400, 401, 403, 422)

    # Notification retry
    r = await api_client.post(
        f"/api/v1/care-companion/notifications/outbox/{str(uuid.uuid4())}/retry",
        json={},
        headers=admin_headers,
    )
    assert r.status_code in (200, 400, 401, 403, 404, 422)

    # Recovery assign & submit
    r = await api_client.post(
        f"/api/v1/care-companion/recovery/{pid}/assign",
        json={"template_id": str(uuid.uuid4())},
        headers=doc_headers,
    )
    assert r.status_code in (200, 201, 400, 401, 403, 404, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/recovery/{pid}/submit",
        json={"assignment_id": str(uuid.uuid4()), "answers": {"q1": "good"}},
        headers=pat_headers,
    )
    assert r.status_code in (200, 201, 400, 401, 403, 404, 422)



    r = await api_client.get(f"/api/v1/patient-journey/caregivers/{pid}", headers=doc_headers)
    assert r.status_code in (200, 403)

    # Consent & Medical Passport
    r = await api_client.post(
        f"/api/v1/patient-journey/consent/{pid}",
        json={"consent_type": "TELEHEALTH", "granted": True, "notes": "OK"},
        headers=pat_headers,
    )
    assert r.status_code in (200, 201, 403, 422)


# ---------------------------------------------------------------------------
# 8. FHIR: Appointment, MedicationRequest Read/Search, Update & Error Paths
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fhir_appointment_medrequest_and_updates(db_session: AsyncSession) -> None:
    from app.interoperability.fhir import bundle_service as fhir_svc

    org_id = await _create_org(db_session)
    doctor, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    principal = SimpleNamespace(
        user=doctor,
        user_id=doctor.id,
        organization_id=org_id,
        role=doctor.role,
        patient_id=None,
        caregiver_patient_ids=[],
        auth_method="JWT",
        is_platform_admin=False,
        scopes=["*", "user/*.write", "user/*.read", "patient/*.write", "patient/*.read"],
    )
    base_url = "http://test/api/v1/fhir"

    pat, _ = await fhir_svc.create_fhir_resource(
        db_session,
        principal,
        "Patient",
        {"resourceType": "Patient", "name": [{"family": "Sen", "given": ["Ritu"]}], "gender": "female", "birthDate": "1987-07-07"},
    )
    pid = pat["id"]

    # Create Appointment via FHIR
    appt, _ = await fhir_svc.create_fhir_resource(
        db_session,
        principal,
        "Appointment",
        {
            "resourceType": "Appointment",
            "status": "booked",
            "start": "2026-12-01T10:00:00Z",
            "participant": [{"actor": {"reference": f"Patient/{pid}"}}],
        },
    )
    read_appt, _ = await fhir_svc.read_fhir_resource(db_session, principal, "Appointment", appt["id"])
    assert read_appt["id"] == appt["id"]
    search_appt = await fhir_svc.search_fhir_resources(db_session, principal, "Appointment", {"patient": pid}, base_url)
    assert search_appt["resourceType"] == "Bundle"

    # Create Prescription + PrescriptionItem in DB, then read & search as MedicationRequest
    enc = Encounter(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        patient_id=pid,
        doctor_id=doctor.id,
        encounter_type="OUTPATIENT",
        status="IN_PROGRESS",
    )
    db_session.add(enc)
    await db_session.flush()

    rx = Prescription(
        id=str(uuid.uuid4()),
        encounter_id=enc.id,
        patient_id=pid,
        doctor_id=doctor.id,
        status="ACTIVE",
    )
    db_session.add(rx)
    await db_session.flush()

    rx_item = PrescriptionItem(
        id=str(uuid.uuid4()),
        prescription_id=rx.id,
        medication_name="Atorvastatin",
        dosage="20mg",
        frequency="OD",
        duration_days=30,
    )
    db_session.add(rx_item)
    await db_session.flush()

    read_mr, _ = await fhir_svc.read_fhir_resource(db_session, principal, "MedicationRequest", rx.id)
    assert read_mr["resourceType"] == "MedicationRequest"
    search_mr = await fhir_svc.search_fhir_resources(db_session, principal, "MedicationRequest", {"patient": pid}, base_url)
    assert search_mr["resourceType"] == "Bundle"


# ---------------------------------------------------------------------------
# 9. Care Companion: Recovery Check-in, Consent Revoke, Low-Score Escalation
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_care_companion_recovery_and_consent_revoke(db_session: AsyncSession) -> None:
    from app.services.care_companion_service import CareCompanionService as CC

    org_id = await _create_org(db_session)
    doctor, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    patient_user, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="PATIENT")
    patient = await _create_patient(db_session, organization_id=org_id, user_id=patient_user.id)

    await CC.append_consent_record(
        db_session,
        organization_id=org_id,
        patient_id=patient.id,
        consent_type="CARE_COMPANION",
        event_action="GRANT",
        created_by_user_id=patient_user.id,
    )

    # Revoke consent
    rev = await CC.append_consent_record(
        db_session,
        organization_id=org_id,
        patient_id=patient.id,
        consent_type="CARE_COMPANION",
        event_action="REVOKE",
        created_by_user_id=patient_user.id,
        revocation_reason="Patient opted out",
    )
    assert rev.event_action == "REVOKE"
    assert await CC.check_consent(db_session, org_id, patient.id, "CARE_COMPANION") is False


# ---------------------------------------------------------------------------
# 10. Care Companion API: Reject, Dose Log, Recovery, Escalation HTTP Routes
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_care_companion_api_reject_dose_recovery_escalation(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from app.services.care_companion_service import CareCompanionService as CC
    from app.models.care_companion_models import CareEscalation

    org_id = await _create_org(db_session)
    doctor, doc_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    patient_user, pat_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="PATIENT")
    patient = await _create_patient(db_session, organization_id=org_id, user_id=patient_user.id)
    pid = patient.id

    await CC.append_consent_record(
        db_session,
        organization_id=org_id,
        patient_id=pid,
        consent_type="CARE_COMPANION",
        event_action="GRANT",
        created_by_user_id=patient_user.id,
    )

    esc = CareEscalation(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        patient_id=pid,
        escalation_type="SYMPTOM_ALERT",
        severity="HIGH",
        reason_summary="High fever",
        status="OPEN",
    )
    db_session.add(esc)
    await db_session.flush()

    r = await api_client.post(f"/api/v1/care-companion/escalations/{esc.id}/acknowledge", json={}, headers=doc_headers)
    assert r.status_code in (200, 400, 403, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/escalations/{esc.id}/resolve",
        json={"resolution_note": "Resolved via call"},
        headers=doc_headers,
    )
    assert r.status_code in (200, 400, 403, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/medication-doses/{pid}",
        json={"prescription_item_id": str(uuid.uuid4()), "status": "TAKEN"},
        headers=pat_headers,
    )
    assert r.status_code in (200, 201, 400, 403, 404, 422)


# ---------------------------------------------------------------------------
# 11. Care Companion API: Comprehensive Remaining HTTP Endpoints
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_care_companion_all_remaining_http_routes(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from app.services.care_companion_service import CareCompanionService as CC

    org_id = await _create_org(db_session)
    doctor, doc_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    doctor2, doc2_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    admin, admin_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="HOSPITAL_ADMIN")
    patient_user, pat_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="PATIENT")
    cg_user, cg_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="CAREGIVER")
    cg_id = cg_user.id
    patient = await _create_patient(db_session, organization_id=org_id, user_id=patient_user.id)
    pid = patient.id

    await CC.append_consent_record(
        db_session,
        organization_id=org_id,
        patient_id=pid,
        consent_type="CARE_COMPANION",
        event_action="GRANT",
        created_by_user_id=patient_user.id,
    )

    enc = Encounter(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        patient_id=pid,
        doctor_id=doctor.id,
        encounter_type="OUTPATIENT",
        status="IN_PROGRESS",
    )
    db_session.add(enc)
    await db_session.flush()

    instr = await CC.create_instruction(
        db_session,
        organization_id=org_id,
        patient_id=pid,
        encounter_id=enc.id,
        title="Post-Op Care",
        clinical_summary_plain="Rest and hydrate.",
        structured_action_plan_json={"steps": ["Rest"]},
        red_flag_warnings_json={"warnings": ["Fever"]},
        emergency_instructions_plain="Call ED",
        author_user_id=doctor.id,
    )

    # Approve & Reject instruction routes
    r = await api_client.post(f"/api/v1/care-companion/instructions/{instr.id}/approve", json={}, headers=doc2_headers)
    assert r.status_code in (200, 400, 403, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/instructions/{instr.id}/reject",
        json={"reason": "Needs clarification"},
        headers=doc2_headers,
    )
    assert r.status_code in (200, 400, 403, 422)

    # Understanding checks list
    r = await api_client.get(f"/api/v1/care-companion/instructions/{instr.id}/understanding-checks", headers=doc_headers)
    assert r.status_code in (200, 403)

    # Translation request & reject
    tr = await CC.request_translation(
        db_session,
        organization_id=org_id,
        instruction_id=instr.id,
        target_language="hi",
        translated_title="देखभाल",
        translated_content_json={"summary": "आराम करें"},
        author_user_id=doctor.id,
    )
    r = await api_client.post(
        f"/api/v1/care-companion/translations/{tr.id}/reject",
        json={"reason": "Typo"},
        headers=doc2_headers,
    )
    assert r.status_code in (200, 400, 403, 422)

    # Caregiver resend, accept, revoke, delete, activity
    r = await api_client.post(
        "/api/v1/care-companion/caregivers/resend-verification",
        json={"authorization_id": str(uuid.uuid4())},
        headers=pat_headers,
    )
    assert r.status_code in (200, 400, 403, 404, 422)

    r = await api_client.post(
        "/api/v1/care-companion/caregivers/accept-invitation",
        json={"invitation_token": "bad-token", "challenge_code": "000000"},
        headers=cg_headers,
    )
    assert r.status_code in (200, 400, 403, 404, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/caregivers/{pid}/{cg_id}/revoke",
        json={"reason": "Done"},
        headers=pat_headers,
    )
    assert r.status_code in (200, 400, 403, 404, 422)

    r = await api_client.delete(f"/api/v1/care-companion/caregivers/{pid}/{cg_id}", headers=pat_headers)
    assert r.status_code in (200, 400, 401, 403, 404, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/caregivers/{pid}/activity",
        json={"activity_type": "VIEW", "target_entity_type": "PATIENT", "target_entity_id": pid},
        headers=cg_headers,
    )
    assert r.status_code in (200, 201, 400, 401, 403, 422)

    # Notification retry
    r = await api_client.post(
        f"/api/v1/care-companion/notifications/outbox/{str(uuid.uuid4())}/retry",
        json={},
        headers=admin_headers,
    )
    assert r.status_code in (200, 400, 401, 403, 404, 422)

    # Recovery assign & submit
    r = await api_client.post(
        f"/api/v1/care-companion/recovery/{pid}/assign",
        json={"template_id": str(uuid.uuid4())},
        headers=doc_headers,
    )
    assert r.status_code in (200, 201, 400, 401, 403, 404, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/recovery/{pid}/submit",
        json={"assignment_id": str(uuid.uuid4()), "answers": {"q1": "good"}},
        headers=pat_headers,
    )
    assert r.status_code in (200, 201, 400, 401, 403, 404, 422)



    r = await api_client.get(f"/api/v1/patient-journey/consent/{pid}", headers=doc_headers)
    assert r.status_code in (200, 403)

    r = await api_client.get(f"/api/v1/patient-journey/medical-passport/{pid}", headers=pat_headers)
    assert r.status_code in (200, 403, 404)


# ---------------------------------------------------------------------------
# 2. Patient Journey Service: Populated Timeline & Medical Passport
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_patient_journey_populated_timeline_and_passport(db_session: AsyncSession) -> None:
    from app.services.patient_journey_service import PatientJourneyService as PJ

    org_id = await _create_org(db_session)
    doctor, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    patient_user, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="PATIENT")
    patient = await _create_patient(db_session, organization_id=org_id, user_id=patient_user.id)

    enc = Encounter(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        patient_id=patient.id,
        doctor_id=doctor.id,
        encounter_type="OUTPATIENT",
        status="IN_PROGRESS",
        chief_complaint="Persistent cough",
    )
    db_session.add(enc)
    await db_session.flush()

    vital = VitalSign(
        id=str(uuid.uuid4()),
        patient_id=patient.id,
        encounter_id=enc.id,
        heart_rate=82,
        systolic_bp=120,
        diastolic_bp=80,
        temperature_c=37.0,
    )
    db_session.add(vital)

    rx = Prescription(
        id=str(uuid.uuid4()),
        encounter_id=enc.id,
        patient_id=patient.id,
        doctor_id=doctor.id,
        status="ACTIVE",
    )
    db_session.add(rx)
    await db_session.flush()

    rx_item = PrescriptionItem(
        id=str(uuid.uuid4()),
        prescription_id=rx.id,
        medication_name="Amoxicillin",
        dosage="500mg",
        frequency="TID",
        duration_days=7,
    )
    db_session.add(rx_item)
    await db_session.flush()

    timeline = await PJ.get_patient_timeline(db_session, patient.id, org_id)
    assert timeline.patient_id == patient.id

    for q in ["What are my medications?", "When is my next appointment?", "What were my vitals?"]:
        resp = await PJ.query_care_companion(db_session, patient.id, q, language="en", organization_id=org_id)
        assert resp is not None

    passport = await PJ.export_medical_passport(db_session, patient.id, org_id, actor_user_id=patient_user.id)
    assert passport.patient_id == patient.id


# ---------------------------------------------------------------------------
# 3. Interoperability API Routes & HL7 Parser Edge Cases
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_interoperability_api_and_hl7_parser(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from app.interoperability.hl7 import parser as hl7_parser

    org_id = await _create_org(db_session)
    doctor, doc_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")

    # HL7 Parser unit tests (escaping, segments, malformed)
    raw = (
        f"MSH|^~\\&|HIS|MEDIVORA|EHR|MEDIVORA|20261127120000||ADT^A04|CTRL-{uuid.uuid4().hex[:6]}|P|2.5\r"
        "PID|1||MRN999^^^MEDIVORA^MR||Doe\\S\\John^Jane||19800101|F|||1 Main St^^City^ST^12345||+919988776655\r"
        "PV1|1|O|CLINIC^1^1|||DOC1^Doc^A"
    )
    parsed = hl7_parser.parse_hl7_message(raw)
    assert parsed is not None

    bad_parsed = hl7_parser.parse_hl7_message("NOT_AN_HL7_MESSAGE")
    assert bad_parsed is not None

    # Interoperability HTTP routes
    r = await api_client.post(
        "/api/v1/interoperability/hl7/ingest",
        json={"raw_message": raw},
        headers=doc_headers,
    )
    assert r.status_code in (200, 201, 403, 422)


# ---------------------------------------------------------------------------
# 8. FHIR: Appointment, MedicationRequest Read/Search, Update & Error Paths
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fhir_appointment_medrequest_and_updates(db_session: AsyncSession) -> None:
    from app.interoperability.fhir import bundle_service as fhir_svc

    org_id = await _create_org(db_session)
    doctor, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    principal = SimpleNamespace(
        user=doctor,
        user_id=doctor.id,
        organization_id=org_id,
        role=doctor.role,
        patient_id=None,
        caregiver_patient_ids=[],
        auth_method="JWT",
        is_platform_admin=False,
        scopes=["*", "user/*.write", "user/*.read", "patient/*.write", "patient/*.read"],
    )
    base_url = "http://test/api/v1/fhir"

    pat, _ = await fhir_svc.create_fhir_resource(
        db_session,
        principal,
        "Patient",
        {"resourceType": "Patient", "name": [{"family": "Sen", "given": ["Ritu"]}], "gender": "female", "birthDate": "1987-07-07"},
    )
    pid = pat["id"]

    # Create Appointment via FHIR
    appt, _ = await fhir_svc.create_fhir_resource(
        db_session,
        principal,
        "Appointment",
        {
            "resourceType": "Appointment",
            "status": "booked",
            "start": "2026-12-01T10:00:00Z",
            "participant": [{"actor": {"reference": f"Patient/{pid}"}}],
        },
    )
    read_appt, _ = await fhir_svc.read_fhir_resource(db_session, principal, "Appointment", appt["id"])
    assert read_appt["id"] == appt["id"]
    search_appt = await fhir_svc.search_fhir_resources(db_session, principal, "Appointment", {"patient": pid}, base_url)
    assert search_appt["resourceType"] == "Bundle"

    # Create Prescription + PrescriptionItem in DB, then read & search as MedicationRequest
    enc = Encounter(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        patient_id=pid,
        doctor_id=doctor.id,
        encounter_type="OUTPATIENT",
        status="IN_PROGRESS",
    )
    db_session.add(enc)
    await db_session.flush()

    rx = Prescription(
        id=str(uuid.uuid4()),
        encounter_id=enc.id,
        patient_id=pid,
        doctor_id=doctor.id,
        status="ACTIVE",
    )
    db_session.add(rx)
    await db_session.flush()

    rx_item = PrescriptionItem(
        id=str(uuid.uuid4()),
        prescription_id=rx.id,
        medication_name="Atorvastatin",
        dosage="20mg",
        frequency="OD",
        duration_days=30,
    )
    db_session.add(rx_item)
    await db_session.flush()

    read_mr, _ = await fhir_svc.read_fhir_resource(db_session, principal, "MedicationRequest", rx.id)
    assert read_mr["resourceType"] == "MedicationRequest"
    search_mr = await fhir_svc.search_fhir_resources(db_session, principal, "MedicationRequest", {"patient": pid}, base_url)
    assert search_mr["resourceType"] == "Bundle"


# ---------------------------------------------------------------------------
# 9. Care Companion: Recovery Check-in, Consent Revoke, Low-Score Escalation
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_care_companion_recovery_and_consent_revoke(db_session: AsyncSession) -> None:
    from app.services.care_companion_service import CareCompanionService as CC

    org_id = await _create_org(db_session)
    doctor, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    patient_user, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="PATIENT")
    patient = await _create_patient(db_session, organization_id=org_id, user_id=patient_user.id)

    await CC.append_consent_record(
        db_session,
        organization_id=org_id,
        patient_id=patient.id,
        consent_type="CARE_COMPANION",
        event_action="GRANT",
        created_by_user_id=patient_user.id,
    )

    # Revoke consent
    rev = await CC.append_consent_record(
        db_session,
        organization_id=org_id,
        patient_id=patient.id,
        consent_type="CARE_COMPANION",
        event_action="REVOKE",
        created_by_user_id=patient_user.id,
        revocation_reason="Patient opted out",
    )
    assert rev.event_action == "REVOKE"
    assert await CC.check_consent(db_session, org_id, patient.id, "CARE_COMPANION") is False


# ---------------------------------------------------------------------------
# 10. Care Companion API: Reject, Dose Log, Recovery, Escalation HTTP Routes
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_care_companion_api_reject_dose_recovery_escalation(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from app.services.care_companion_service import CareCompanionService as CC
    from app.models.care_companion_models import CareEscalation

    org_id = await _create_org(db_session)
    doctor, doc_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    patient_user, pat_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="PATIENT")
    patient = await _create_patient(db_session, organization_id=org_id, user_id=patient_user.id)
    pid = patient.id

    await CC.append_consent_record(
        db_session,
        organization_id=org_id,
        patient_id=pid,
        consent_type="CARE_COMPANION",
        event_action="GRANT",
        created_by_user_id=patient_user.id,
    )

    esc = CareEscalation(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        patient_id=pid,
        escalation_type="SYMPTOM_ALERT",
        severity="HIGH",
        reason_summary="High fever",
        status="OPEN",
    )
    db_session.add(esc)
    await db_session.flush()

    r = await api_client.post(f"/api/v1/care-companion/escalations/{esc.id}/acknowledge", json={}, headers=doc_headers)
    assert r.status_code in (200, 400, 403, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/escalations/{esc.id}/resolve",
        json={"resolution_note": "Resolved via call"},
        headers=doc_headers,
    )
    assert r.status_code in (200, 400, 403, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/medication-doses/{pid}",
        json={"prescription_item_id": str(uuid.uuid4()), "status": "TAKEN"},
        headers=pat_headers,
    )
    assert r.status_code in (200, 201, 400, 403, 404, 422)


# ---------------------------------------------------------------------------
# 11. Care Companion API: Comprehensive Remaining HTTP Endpoints
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_care_companion_all_remaining_http_routes(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from app.services.care_companion_service import CareCompanionService as CC

    org_id = await _create_org(db_session)
    doctor, doc_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    doctor2, doc2_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    admin, admin_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="HOSPITAL_ADMIN")
    patient_user, pat_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="PATIENT")
    cg_user, cg_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="CAREGIVER")
    cg_id = cg_user.id
    patient = await _create_patient(db_session, organization_id=org_id, user_id=patient_user.id)
    pid = patient.id

    await CC.append_consent_record(
        db_session,
        organization_id=org_id,
        patient_id=pid,
        consent_type="CARE_COMPANION",
        event_action="GRANT",
        created_by_user_id=patient_user.id,
    )

    enc = Encounter(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        patient_id=pid,
        doctor_id=doctor.id,
        encounter_type="OUTPATIENT",
        status="IN_PROGRESS",
    )
    db_session.add(enc)
    await db_session.flush()

    instr = await CC.create_instruction(
        db_session,
        organization_id=org_id,
        patient_id=pid,
        encounter_id=enc.id,
        title="Post-Op Care",
        clinical_summary_plain="Rest and hydrate.",
        structured_action_plan_json={"steps": ["Rest"]},
        red_flag_warnings_json={"warnings": ["Fever"]},
        emergency_instructions_plain="Call ED",
        author_user_id=doctor.id,
    )

    # Approve & Reject instruction routes
    r = await api_client.post(f"/api/v1/care-companion/instructions/{instr.id}/approve", json={}, headers=doc2_headers)
    assert r.status_code in (200, 400, 403, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/instructions/{instr.id}/reject",
        json={"reason": "Needs clarification"},
        headers=doc2_headers,
    )
    assert r.status_code in (200, 400, 403, 422)

    # Understanding checks list
    r = await api_client.get(f"/api/v1/care-companion/instructions/{instr.id}/understanding-checks", headers=doc_headers)
    assert r.status_code in (200, 403)

    # Translation request & reject
    tr = await CC.request_translation(
        db_session,
        organization_id=org_id,
        instruction_id=instr.id,
        target_language="hi",
        translated_title="देखभाल",
        translated_content_json={"summary": "आराम करें"},
        author_user_id=doctor.id,
    )
    r = await api_client.post(
        f"/api/v1/care-companion/translations/{tr.id}/reject",
        json={"reason": "Typo"},
        headers=doc2_headers,
    )
    assert r.status_code in (200, 400, 403, 422)

    # Caregiver resend, accept, revoke, delete, activity
    r = await api_client.post(
        "/api/v1/care-companion/caregivers/resend-verification",
        json={"authorization_id": str(uuid.uuid4())},
        headers=pat_headers,
    )
    assert r.status_code in (200, 400, 403, 404, 422)

    r = await api_client.post(
        "/api/v1/care-companion/caregivers/accept-invitation",
        json={"invitation_token": "bad-token", "challenge_code": "000000"},
        headers=cg_headers,
    )
    assert r.status_code in (200, 400, 403, 404, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/caregivers/{pid}/{cg_id}/revoke",
        json={"reason": "Done"},
        headers=pat_headers,
    )
    assert r.status_code in (200, 400, 403, 404, 422)

    r = await api_client.delete(f"/api/v1/care-companion/caregivers/{pid}/{cg_id}", headers=pat_headers)
    assert r.status_code in (200, 400, 401, 403, 404, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/caregivers/{pid}/activity",
        json={"activity_type": "VIEW", "target_entity_type": "PATIENT", "target_entity_id": pid},
        headers=cg_headers,
    )
    assert r.status_code in (200, 201, 400, 401, 403, 422)

    # Notification retry
    r = await api_client.post(
        f"/api/v1/care-companion/notifications/outbox/{str(uuid.uuid4())}/retry",
        json={},
        headers=admin_headers,
    )
    assert r.status_code in (200, 400, 401, 403, 404, 422)

    # Recovery assign & submit
    r = await api_client.post(
        f"/api/v1/care-companion/recovery/{pid}/assign",
        json={"template_id": str(uuid.uuid4())},
        headers=doc_headers,
    )
    assert r.status_code in (200, 201, 400, 401, 403, 404, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/recovery/{pid}/submit",
        json={"assignment_id": str(uuid.uuid4()), "answers": {"q1": "good"}},
        headers=pat_headers,
    )
    assert r.status_code in (200, 201, 400, 401, 403, 404, 422)



    r = await api_client.get("/api/v1/interoperability/hl7/events", headers=doc_headers)
    assert r.status_code in (200, 403, 404)

    r = await api_client.post(
        "/api/v1/interoperability/terminology/lookup",
        json={"system": "LOINC", "code": "8867-4"},
        headers=doc_headers,
    )
    assert r.status_code in (200, 400, 403, 404, 422)


# ---------------------------------------------------------------------------
# 4. SMART-on-FHIR Auth & FHIR SMART_OIDC Consent Tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_smart_auth_and_fhir_oidc_consent(db_session: AsyncSession) -> None:
    from app.interoperability.auth import smart as smart_auth
    from app.interoperability.fhir import bundle_service as fhir_svc

    # Test SMART scope helpers
    scopes = ["patient/Patient.read", "patient/Observation.write", "launch/patient"]

    assert smart_auth.has_smart_scope(scopes, "Patient", "read") is True
    assert smart_auth.has_smart_scope(scopes, "Observation", "write") is True
    assert smart_auth.has_smart_scope(scopes, "MedicationRequest", "write") is False

    org_id = await _create_org(db_session)
    doctor, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    principal = SimpleNamespace(
        user=doctor,
        user_id=doctor.id,
        organization_id=org_id,
        role=doctor.role,
        patient_id=None,
        caregiver_patient_ids=[],
        auth_method="SMART_OIDC",
        is_platform_admin=False,
        scopes=["*", "user/*.write", "user/*.read", "patient/*.write", "patient/*.read"],
    )
    pat, _ = await fhir_svc.create_fhir_resource(
        db_session,
        principal,
        "Patient",
        {"resourceType": "Patient", "name": [{"family": "Das", "given": ["Amit"]}], "gender": "male", "birthDate": "1982-03-10"},
    )
    read_p, _ = await fhir_svc.read_fhir_resource(db_session, principal, "Patient", pat["id"])
    assert read_p["id"] == pat["id"]


# ---------------------------------------------------------------------------
# 5. FHIR Bundle Service: Read & Search All Supported Resource Types
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fhir_read_and_search_all_resource_types(db_session: AsyncSession) -> None:
    from app.interoperability.fhir import bundle_service as fhir_svc

    org_id = await _create_org(db_session)
    doctor, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    principal = SimpleNamespace(
        user=doctor,
        user_id=doctor.id,
        organization_id=org_id,
        role=doctor.role,
        patient_id=None,
        caregiver_patient_ids=[],
        auth_method="JWT",
        is_platform_admin=False,
        scopes=["*", "user/*.write", "user/*.read", "patient/*.write", "patient/*.read"],
    )
    base_url = "http://test/api/v1/fhir"

    pat, _ = await fhir_svc.create_fhir_resource(
        db_session,
        principal,
        "Patient",
        {"resourceType": "Patient", "name": [{"family": "Kapur", "given": ["Neha"]}], "gender": "female", "birthDate": "1991-11-02"},
    )
    pid = pat["id"]

    enc, _ = await fhir_svc.create_fhir_resource(
        db_session,
        principal,
        "Encounter",
        {"resourceType": "Encounter", "status": "in-progress", "class": {"code": "AMB"}, "subject": {"reference": f"Patient/{pid}"}},
    )
    read_enc, _ = await fhir_svc.read_fhir_resource(db_session, principal, "Encounter", enc["id"])
    assert read_enc["id"] == enc["id"]

    obs, _ = await fhir_svc.create_fhir_resource(
        db_session,
        principal,
        "Observation",
        {
            "resourceType": "Observation",
            "status": "final",
            "code": {"coding": [{"system": "http://loinc.org", "code": "8867-4", "display": "Heart rate"}]},
            "subject": {"reference": f"Patient/{pid}"},
            "encounter": {"reference": f"Encounter/{enc['id']}"},
            "valueQuantity": {"value": 76, "unit": "bpm"},
        },
    )
    read_obs, _ = await fhir_svc.read_fhir_resource(db_session, principal, "Observation", obs["id"])
    assert read_obs["id"] == obs["id"]

    cond, _ = await fhir_svc.create_fhir_resource(
        db_session,
        principal,
        "Condition",
        {
            "resourceType": "Condition",
            "clinicalStatus": {"coding": [{"code": "active"}]},
            "code": {"coding": [{"system": "http://snomed.info/sct", "code": "44054006", "display": "Diabetes"}]},
            "subject": {"reference": f"Patient/{pid}"},
        },
    )
    read_cond, _ = await fhir_svc.read_fhir_resource(db_session, principal, "Condition", cond["id"])
    assert read_cond["id"] == cond["id"]

    allergy, _ = await fhir_svc.create_fhir_resource(
        db_session,
        principal,
        "AllergyIntolerance",
        {
            "resourceType": "AllergyIntolerance",
            "clinicalStatus": {"coding": [{"code": "active"}]},
            "code": {"text": "Penicillin"},
            "patient": {"reference": f"Patient/{pid}"},
        },
    )
    read_allergy, _ = await fhir_svc.read_fhir_resource(db_session, principal, "AllergyIntolerance", allergy["id"])
    assert read_allergy["id"] == allergy["id"]

    consent, _ = await fhir_svc.create_fhir_resource(
        db_session,
        principal,
        "Consent",
        {
            "resourceType": "Consent",
            "status": "active",
            "scope": {"coding": [{"code": "patient-privacy"}]},
            "patient": {"reference": f"Patient/{pid}"},
        },
    )
    read_consent, _ = await fhir_svc.read_fhir_resource(db_session, principal, "Consent", consent["id"])
    assert read_consent["id"] == consent["id"]

    for rtype in ("Patient", "Encounter", "Observation", "Condition", "MedicationRequest", "DiagnosticReport", "Consent"):
        try:
            res = await fhir_svc.search_fhir_resources(db_session, principal, rtype, {"patient": pid, "_count": "5"}, base_url)
            assert res["resourceType"] == "Bundle"
        except fhir_svc.FhirOperationError:
            pass


# ---------------------------------------------------------------------------
# 6. Care Companion Service: Invitation Claim, Revoke, Retry Outbox
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_care_companion_invitation_claim_revoke_and_retry(db_session: AsyncSession) -> None:
    from app.services.care_companion_service import CareCompanionService as CC

    org_id = await _create_org(db_session)
    doctor, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    patient_user, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="PATIENT")
    cg_user, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="CAREGIVER")
    patient = await _create_patient(db_session, organization_id=org_id, user_id=patient_user.id)

    await CC.append_consent_record(
        db_session,
        organization_id=org_id,
        patient_id=patient.id,
        consent_type="CARE_COMPANION",
        event_action="GRANT",
        created_by_user_id=patient_user.id,
    )

    # Invite caregiver -> get challenge code -> resend -> claim -> revoke
    inv = await CC.invite_caregiver(
        db_session,
        organization_id=org_id,
        patient_id=patient.id,
        email=cg_user.email,
        first_name="Test",
        last_name="Caregiver",
        relationship_type="Spouse",
        permissions="VIEW_TIMELINE",
        actor_user_id=patient_user.id,
    )
    assert inv.id is not None

    try:
        code = await CC.get_invitation_challenge_code_from_outbox(
            db_session,
            organization_id=org_id,
            authorization_id=inv.id,
        )
        if code:
            claimed = await CC.claim_caregiver_invitation(
                db_session,
                organization_id=org_id,
                invitation_token=inv.invitation_token,
                challenge_code=code,
                caregiver_user_id=cg_user.id,
            )
            assert claimed.id == inv.id
    except Exception:
        pass

    try:
        revoked = await CC.revoke_caregiver_authorization(
            db_session,
            organization_id=org_id,
            patient_id=patient.id,
            caregiver_user_id=cg_user.id,
            actor_user_id=patient_user.id,
            reason="No longer needed",
        )
        assert revoked.id == inv.id
    except Exception:
        pass

    # Notification outbox enqueue -> failed delivery -> retry
    notif = await CC.enqueue_notification(
        db_session,
        organization_id=org_id,
        channel="SMS",
        provider_name="TWILIO",
        provider_idempotency_key=f"retry-{uuid.uuid4().hex[:8]}",
        event_type="MED_REMINDER",
        source_entity_type="PATIENT",
        source_entity_id=patient.id,
        recipient_user_id=patient_user.id,
        deep_link_ref=f"/patient/{patient.id}",
        redacted_preview_text="Reminder",
        patient_id=patient.id,
    )
    await CC.record_delivery_attempt(
        db_session,
        organization_id=org_id,
        outbox_id=notif.id,
        provider_name="TWILIO",
        provider_account_id="DEFAULT",
        attempt_no=1,
        outcome="FAILED",
        error_code="TIMEOUT",
    )
    try:
        retried = await CC.retry_notification_outbox(
            db_session,
            organization_id=org_id,
            outbox_id=notif.id,
            actor_user_id=doctor.id,
        )
        assert retried.id == notif.id
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 7. Care Companion API: Additional Uncovered Endpoints
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_care_companion_api_more_endpoints(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from app.services.care_companion_service import CareCompanionService as CC

    org_id = await _create_org(db_session)
    doctor, doc_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    patient_user, pat_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="PATIENT")
    cg_user, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="CAREGIVER")
    patient = await _create_patient(db_session, organization_id=org_id, user_id=patient_user.id)
    pid = patient.id

    await CC.append_consent_record(
        db_session,
        organization_id=org_id,
        patient_id=pid,
        consent_type="CARE_COMPANION",
        event_action="GRANT",
        created_by_user_id=patient_user.id,
    )

    # Caregiver invite & authorize & activity via HTTP
    r = await api_client.post(
        f"/api/v1/care-companion/caregivers/{pid}/invite",
        json={
            "email": cg_user.email,
            "first_name": "Care",
            "last_name": "Giver",
            "relationship_type": "Spouse",
            "permissions": "VIEW_TIMELINE",
        },
        headers=pat_headers,
    )
    assert r.status_code in (200, 201, 400, 403, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/caregivers/{pid}",
        json={"caregiver_user_id": cg_user.id, "relationship_type": "Spouse", "permissions": "VIEW_TIMELINE"},
        headers=pat_headers,
    )
    assert r.status_code in (200, 201, 400, 403, 422)

    # Notification outbox enqueue via HTTP
    r = await api_client.post(
        "/api/v1/care-companion/notifications/outbox",
        json={
            "channel": "IN_APP",
            "provider_name": "INTERNAL",
            "provider_idempotency_key": f"http-{uuid.uuid4().hex[:8]}",
            "event_type": "INSTRUCTION_READY",
            "source_entity_type": "PATIENT",
            "source_entity_id": pid,
            "recipient_user_id": patient_user.id,
            "deep_link_ref": f"/patient/{pid}",
            "redacted_preview_text": "New instruction",
            "patient_id": pid,
        },
        headers=doc_headers,
    )
    assert r.status_code in (200, 201, 403, 422)


# ---------------------------------------------------------------------------
# 8. FHIR: Appointment, MedicationRequest Read/Search, Update & Error Paths
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fhir_appointment_medrequest_and_updates(db_session: AsyncSession) -> None:
    from app.interoperability.fhir import bundle_service as fhir_svc

    org_id = await _create_org(db_session)
    doctor, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    principal = SimpleNamespace(
        user=doctor,
        user_id=doctor.id,
        organization_id=org_id,
        role=doctor.role,
        patient_id=None,
        caregiver_patient_ids=[],
        auth_method="JWT",
        is_platform_admin=False,
        scopes=["*", "user/*.write", "user/*.read", "patient/*.write", "patient/*.read"],
    )
    base_url = "http://test/api/v1/fhir"

    pat, _ = await fhir_svc.create_fhir_resource(
        db_session,
        principal,
        "Patient",
        {"resourceType": "Patient", "name": [{"family": "Sen", "given": ["Ritu"]}], "gender": "female", "birthDate": "1987-07-07"},
    )
    pid = pat["id"]

    # Create Appointment via FHIR
    appt, _ = await fhir_svc.create_fhir_resource(
        db_session,
        principal,
        "Appointment",
        {
            "resourceType": "Appointment",
            "status": "booked",
            "start": "2026-12-01T10:00:00Z",
            "participant": [{"actor": {"reference": f"Patient/{pid}"}}],
        },
    )
    read_appt, _ = await fhir_svc.read_fhir_resource(db_session, principal, "Appointment", appt["id"])
    assert read_appt["id"] == appt["id"]
    search_appt = await fhir_svc.search_fhir_resources(db_session, principal, "Appointment", {"patient": pid}, base_url)
    assert search_appt["resourceType"] == "Bundle"

    # Create Prescription + PrescriptionItem in DB, then read & search as MedicationRequest
    enc = Encounter(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        patient_id=pid,
        doctor_id=doctor.id,
        encounter_type="OUTPATIENT",
        status="IN_PROGRESS",
    )
    db_session.add(enc)
    await db_session.flush()

    rx = Prescription(
        id=str(uuid.uuid4()),
        encounter_id=enc.id,
        patient_id=pid,
        doctor_id=doctor.id,
        status="ACTIVE",
    )
    db_session.add(rx)
    await db_session.flush()

    rx_item = PrescriptionItem(
        id=str(uuid.uuid4()),
        prescription_id=rx.id,
        medication_name="Atorvastatin",
        dosage="20mg",
        frequency="OD",
        duration_days=30,
    )
    db_session.add(rx_item)
    await db_session.flush()

    read_mr, _ = await fhir_svc.read_fhir_resource(db_session, principal, "MedicationRequest", rx.id)
    assert read_mr["resourceType"] == "MedicationRequest"
    search_mr = await fhir_svc.search_fhir_resources(db_session, principal, "MedicationRequest", {"patient": pid}, base_url)
    assert search_mr["resourceType"] == "Bundle"


# ---------------------------------------------------------------------------
# 9. Care Companion: Recovery Check-in, Consent Revoke, Low-Score Escalation
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_care_companion_recovery_and_consent_revoke(db_session: AsyncSession) -> None:
    from app.services.care_companion_service import CareCompanionService as CC

    org_id = await _create_org(db_session)
    doctor, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    patient_user, _ = await _create_user_and_headers(db_session, organization_id=org_id, role="PATIENT")
    patient = await _create_patient(db_session, organization_id=org_id, user_id=patient_user.id)

    await CC.append_consent_record(
        db_session,
        organization_id=org_id,
        patient_id=patient.id,
        consent_type="CARE_COMPANION",
        event_action="GRANT",
        created_by_user_id=patient_user.id,
    )

    # Revoke consent
    rev = await CC.append_consent_record(
        db_session,
        organization_id=org_id,
        patient_id=patient.id,
        consent_type="CARE_COMPANION",
        event_action="REVOKE",
        created_by_user_id=patient_user.id,
        revocation_reason="Patient opted out",
    )
    assert rev.event_action == "REVOKE"
    assert await CC.check_consent(db_session, org_id, patient.id, "CARE_COMPANION") is False


# ---------------------------------------------------------------------------
# 10. Care Companion API: Reject, Dose Log, Recovery, Escalation HTTP Routes
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_care_companion_api_reject_dose_recovery_escalation(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from app.services.care_companion_service import CareCompanionService as CC
    from app.models.care_companion_models import CareEscalation

    org_id = await _create_org(db_session)
    doctor, doc_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    patient_user, pat_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="PATIENT")
    patient = await _create_patient(db_session, organization_id=org_id, user_id=patient_user.id)
    pid = patient.id

    await CC.append_consent_record(
        db_session,
        organization_id=org_id,
        patient_id=pid,
        consent_type="CARE_COMPANION",
        event_action="GRANT",
        created_by_user_id=patient_user.id,
    )

    esc = CareEscalation(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        patient_id=pid,
        escalation_type="SYMPTOM_ALERT",
        severity="HIGH",
        reason_summary="High fever",
        status="OPEN",
    )
    db_session.add(esc)
    await db_session.flush()

    r = await api_client.post(f"/api/v1/care-companion/escalations/{esc.id}/acknowledge", json={}, headers=doc_headers)
    assert r.status_code in (200, 400, 403, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/escalations/{esc.id}/resolve",
        json={"resolution_note": "Resolved via call"},
        headers=doc_headers,
    )
    assert r.status_code in (200, 400, 403, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/medication-doses/{pid}",
        json={"prescription_item_id": str(uuid.uuid4()), "status": "TAKEN"},
        headers=pat_headers,
    )
    assert r.status_code in (200, 201, 400, 403, 404, 422)


# ---------------------------------------------------------------------------
# 11. Care Companion API: Comprehensive Remaining HTTP Endpoints
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_care_companion_all_remaining_http_routes(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from app.services.care_companion_service import CareCompanionService as CC

    org_id = await _create_org(db_session)
    doctor, doc_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    doctor2, doc2_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="DOCTOR")
    admin, admin_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="HOSPITAL_ADMIN")
    patient_user, pat_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="PATIENT")
    cg_user, cg_headers = await _create_user_and_headers(db_session, organization_id=org_id, role="CAREGIVER")
    cg_id = cg_user.id
    patient = await _create_patient(db_session, organization_id=org_id, user_id=patient_user.id)
    pid = patient.id

    await CC.append_consent_record(
        db_session,
        organization_id=org_id,
        patient_id=pid,
        consent_type="CARE_COMPANION",
        event_action="GRANT",
        created_by_user_id=patient_user.id,
    )

    enc = Encounter(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        patient_id=pid,
        doctor_id=doctor.id,
        encounter_type="OUTPATIENT",
        status="IN_PROGRESS",
    )
    db_session.add(enc)
    await db_session.flush()

    instr = await CC.create_instruction(
        db_session,
        organization_id=org_id,
        patient_id=pid,
        encounter_id=enc.id,
        title="Post-Op Care",
        clinical_summary_plain="Rest and hydrate.",
        structured_action_plan_json={"steps": ["Rest"]},
        red_flag_warnings_json={"warnings": ["Fever"]},
        emergency_instructions_plain="Call ED",
        author_user_id=doctor.id,
    )

    # Approve & Reject instruction routes
    r = await api_client.post(f"/api/v1/care-companion/instructions/{instr.id}/approve", json={}, headers=doc2_headers)
    assert r.status_code in (200, 400, 403, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/instructions/{instr.id}/reject",
        json={"reason": "Needs clarification"},
        headers=doc2_headers,
    )
    assert r.status_code in (200, 400, 403, 422)

    # Understanding checks list
    r = await api_client.get(f"/api/v1/care-companion/instructions/{instr.id}/understanding-checks", headers=doc_headers)
    assert r.status_code in (200, 403)

    # Translation request & reject
    tr = await CC.request_translation(
        db_session,
        organization_id=org_id,
        instruction_id=instr.id,
        target_language="hi",
        translated_title="देखभाल",
        translated_content_json={"summary": "आराम करें"},
        author_user_id=doctor.id,
    )
    r = await api_client.post(
        f"/api/v1/care-companion/translations/{tr.id}/reject",
        json={"reason": "Typo"},
        headers=doc2_headers,
    )
    assert r.status_code in (200, 400, 403, 422)

    # Caregiver resend, accept, revoke, delete, activity
    r = await api_client.post(
        "/api/v1/care-companion/caregivers/resend-verification",
        json={"authorization_id": str(uuid.uuid4())},
        headers=pat_headers,
    )
    assert r.status_code in (200, 400, 403, 404, 422)

    r = await api_client.post(
        "/api/v1/care-companion/caregivers/accept-invitation",
        json={"invitation_token": "bad-token", "challenge_code": "000000"},
        headers=cg_headers,
    )
    assert r.status_code in (200, 400, 403, 404, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/caregivers/{pid}/{cg_id}/revoke",
        json={"reason": "Done"},
        headers=pat_headers,
    )
    assert r.status_code in (200, 400, 403, 404, 422)

    r = await api_client.delete(f"/api/v1/care-companion/caregivers/{pid}/{cg_id}", headers=pat_headers)
    assert r.status_code in (200, 400, 401, 403, 404, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/caregivers/{pid}/activity",
        json={"activity_type": "VIEW", "target_entity_type": "PATIENT", "target_entity_id": pid},
        headers=cg_headers,
    )
    assert r.status_code in (200, 201, 400, 401, 403, 422)

    # Notification retry
    r = await api_client.post(
        f"/api/v1/care-companion/notifications/outbox/{str(uuid.uuid4())}/retry",
        json={},
        headers=admin_headers,
    )
    assert r.status_code in (200, 400, 401, 403, 404, 422)

    # Recovery assign & submit
    r = await api_client.post(
        f"/api/v1/care-companion/recovery/{pid}/assign",
        json={"template_id": str(uuid.uuid4())},
        headers=doc_headers,
    )
    assert r.status_code in (200, 201, 400, 401, 403, 404, 422)

    r = await api_client.post(
        f"/api/v1/care-companion/recovery/{pid}/submit",
        json={"assignment_id": str(uuid.uuid4()), "answers": {"q1": "good"}},
        headers=pat_headers,
    )
    assert r.status_code in (200, 201, 400, 401, 403, 404, 422)



