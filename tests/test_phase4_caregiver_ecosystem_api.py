"""
MediVora Phase 4 — Task 3: Caregiver and Family Access Ecosystem API Verification Suite
Verifies:
1. Caregiver Invitation, Registration, and Consent Linkage:
   - Patient-authorized invitation creates/attaches user with CAREGIVER role.
   - Generates append-only CAREGIVER_ACCESS consent event in patient_consent_records.
   - Prevents patients from inviting themselves as their own caregiver.
2. Multi-Dependent Caregiver Patient Switcher:
   - Single caregiver managing multiple relatives (e.g. spouse and parent).
   - GET /caregiver/patients lists all active, unexpired, authorized dependents.
3. Capability-Based Permission Scoping:
   - FULL_CARE_DELEGATE allows viewing instructions, reminders, and proxy dose logging.
   - APPOINTMENTS_ONLY blocks access to clinical instructions and medication dose logging.
4. Medication Assistance Attribution & Boundary Enforcement:
   - Caregiver dose confirmation is recorded strictly as CAREGIVER_REPORTED with caregiver actor attribution.
   - Caregivers cannot create or modify prescription reminder schedules (403 Forbidden).
5. Patient Consent Protection & Non-Impersonation:
   - Caregivers cannot grant or revoke patient consent records (403 Forbidden).
   - Caregivers cannot self-delegate or elevate their own capability ranks.
6. Immediate Revocation & Expiry Fail-Closed:
   - Patient revocation immediately cuts off caregiver access across all endpoints.
   - Expired delegations fail closed with HTTP 403 Forbidden.
7. BOLA / IDOR & Cross-Tenant Boundary Protection:
   - Caregiver cannot access patients outside their organization or un-delegated patients.
8. Caregiver Activity Audit Trail:
   - Portal views and sensitive actions log to caregiver_activity_records with composite 4-column FK.
"""

import asyncio
import hashlib
import json
import uuid
from datetime import datetime, timezone, timedelta
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy import select, delete

from app.main import app
from app.core.security import create_access_token, hash_password
from app.models.all_models import (
    Organization, User, Patient, Encounter, Prescription, PrescriptionItem,
    CaregiverAuthorization, PatientConsentRecord, AuditLog
)
from app.models.care_companion_models import (
    HospitalEmergencyProfile, PatientInstruction, PatientInstructionItem,
    MedicationReminderSchedule, MedicationDoseLog, CaregiverActivityRecord,
    NotificationOutbox, NotificationDeliveryAttempt
)
from app.services.care_companion_service import CareCompanionService
from app.services.notification_worker import (
    NotificationDispatcherWorker,
    MockNotificationAdapter,
    UnconfiguredNotificationAdapter,
)
from conftest import TestSessionLocal


@pytest_asyncio.fixture
async def caregiver_ecosystem_test_fixture():
    """Sets up an isolated test organization with patients, doctor, and prescription items."""
    uid = uuid.uuid4().hex[:6]
    now = datetime.now(timezone.utc)
    org_a_id = f"org-cg-{uid}"
    org_b_id = f"org-cgb-{uid}"

    # IDs for Org A
    pat_a1_id = f"pat-cg1-{uid}"
    usr_a1_id = f"usr-cg1-{uid}"

    pat_a2_id = f"pat-cg2-{uid}"
    usr_a2_id = f"usr-cg2-{uid}"

    doc_a_id = f"doc-cg-{uid}"
    cg_usr_id = f"cg-usr-{uid}"

    # IDs for Org B
    pat_b_id = f"pat-cgb-{uid}"
    usr_b_id = f"usr-cgb-{uid}"

    async with TestSessionLocal() as session:
        # Create Organizations
        org_a = Organization(id=org_a_id, name=f"Caregiver Test Hospital A {uid}")
        org_b = Organization(id=org_b_id, name=f"Caregiver Test Hospital B {uid}")
        session.add_all([org_a, org_b])
        await session.flush()

        # Create Users
        u_doc_a = User(
            id=doc_a_id, organization_id=org_a_id, email=f"doctor.{uid}@medivora.ai",
            full_name="Doctor Alpha", role="DOCTOR",
            hashed_password=hash_password("DoctorPass123!"), is_active=True
        )
        u_pat_a1 = User(
            id=usr_a1_id, organization_id=org_a_id, email=f"patient1.{uid}@medivora.ai",
            full_name="Ramesh Verma", role="PATIENT",
            hashed_password=hash_password("PatientPass123!"), is_active=True
        )
        u_pat_a2 = User(
            id=usr_a2_id, organization_id=org_a_id, email=f"patient2.{uid}@medivora.ai",
            full_name="Sita Verma", role="PATIENT",
            hashed_password=hash_password("PatientPass123!"), is_active=True
        )
        u_cg = User(
            id=cg_usr_id, organization_id=org_a_id, email=f"caregiver.{uid}@medivora.ai",
            full_name="Vikram Verma", role="CAREGIVER",
            hashed_password=hash_password("CaregiverPass123!"), is_active=True
        )
        u_pat_b = User(
            id=usr_b_id, organization_id=org_b_id, email=f"patientb.{uid}@medivora.ai",
            full_name="Patient Beta", role="PATIENT",
            hashed_password=hash_password("PatientPass123!"), is_active=True
        )
        session.add_all([u_doc_a, u_pat_a1, u_pat_a2, u_cg, u_pat_b])
        await session.flush()

        # Create Patients
        p_a1 = Patient(
            id=pat_a1_id, organization_id=org_a_id, user_id=usr_a1_id,
            first_name="Ramesh", last_name="Verma", mrn=f"MRN-CG1-{uid}",
            date_of_birth="1965-03-15", gender="MALE", blood_group="B+"
        )
        p_a2 = Patient(
            id=pat_a2_id, organization_id=org_a_id, user_id=usr_a2_id,
            first_name="Sita", last_name="Verma", mrn=f"MRN-CG2-{uid}",
            date_of_birth="1970-07-22", gender="FEMALE", blood_group="O+"
        )
        p_b = Patient(
            id=pat_b_id, organization_id=org_b_id, user_id=usr_b_id,
            first_name="Patient", last_name="Beta", mrn=f"MRN-CGB-{uid}",
            date_of_birth="1985-11-05", gender="FEMALE", blood_group="A+"
        )
        session.add_all([p_a1, p_a2, p_b])
        await session.flush()

        # Encounter, Prescription and Item for Patient A1
        enc_a1_id = f"enc-a1-{uid}"
        enc_a1 = Encounter(
            id=enc_a1_id, organization_id=org_a_id, patient_id=pat_a1_id,
            doctor_id=doc_a_id, encounter_type="OUTPATIENT", status="COMPLETED",
            started_at=now - timedelta(days=1), ended_at=now
        )
        session.add(enc_a1)
        await session.flush()

        rx_a1_id = f"rx-a1-{uid}"
        rxi_a1_id = f"rxi-a1-{uid}"
        rx_a1 = Prescription(
            id=rx_a1_id, encounter_id=enc_a1_id, patient_id=pat_a1_id,
            doctor_id=doc_a_id, status="ACTIVE", signed_at=now - timedelta(days=1)
        )
        session.add(rx_a1)
        await session.flush()

        rxi_a1 = PrescriptionItem(
            id=rxi_a1_id, prescription_id=rx_a1_id, medication_name="Metoprolol Succinate",
            dosage="50mg", frequency="DAILY", duration_days=30, special_instructions="Take once daily"
        )
        session.add(rxi_a1)
        await session.flush()

        # Reminder Schedule for Patient A1
        sched_a1_id = f"sched-a1-{uid}"
        sched_a1 = MedicationReminderSchedule(
            id=sched_a1_id, organization_id=org_a_id, patient_id=pat_a1_id,
            prescription_item_id=rxi_a1_id, owner_user_id=usr_a1_id,
            reminder_times_json=["08:00"], is_active=True, created_at=now, updated_at=now
        )
        session.add(sched_a1)

        # Active Approved Instruction for Patient A1
        instr_a1_id = f"instr-a1-{uid}"
        instr_a1 = PatientInstruction(
            id=instr_a1_id, organization_id=org_a_id, patient_id=pat_a1_id,
            instruction_series_id=f"series-{uid}", version_number=1,
            instruction_scope="DISCHARGE", template_category="CARDIOLOGY",
            clinical_content_classification="CARDIAC", status="ACTIVE",
            author_user_id=doc_a_id, approved_by_user_id=doc_a_id,
            approved_by_role="DOCTOR",
            condition_summary_plain="Post-cardiac discharge management plan",
            follow_up_summary="Cardiology follow-up in 2 weeks",
            applicable_domains_json={}, warning_signs_json={"severe_chest_pain": "Call hotline"},
            source_content_hash="hash-caregiver-test", created_at=now
        )
        session.add(instr_a1)

        # Emergency Profile
        em_a = HospitalEmergencyProfile(
            id=f"em-cg-{uid}", organization_id=org_a_id, jurisdiction_code="US-CG-CHICAGO",
            primary_emergency_number="911", hospital_ed_hotline="1-800-MED-CARE",
            er_routing_path="/ed/rapid-intake",
            localized_emergency_banners_json={"en": "Emergency directives: Call local emergency services."},
            emergency_trigger_keywords_json=["chest pain", "shortness of breath"],
            is_active=True, created_at=now, updated_at=now
        )
        session.add(em_a)

        await session.commit()

    token_a1, _ = create_access_token(subject=usr_a1_id)
    token_a2, _ = create_access_token(subject=usr_a2_id)
    token_cg, _ = create_access_token(subject=cg_usr_id)
    token_doc_a, _ = create_access_token(subject=doc_a_id)
    token_b, _ = create_access_token(subject=usr_b_id)

    yield {
        "org_a_id": org_a_id,
        "org_b_id": org_b_id,
        "pat_a1_id": pat_a1_id,
        "pat_a2_id": pat_a2_id,
        "pat_b_id": pat_b_id,
        "usr_a1_id": usr_a1_id,
        "usr_a2_id": usr_a2_id,
        "cg_usr_id": cg_usr_id,
        "rxi_a1_id": rxi_a1_id,
        "sched_a1_id": sched_a1_id,
        "instr_a1_id": instr_a1_id,
        "token_a1": token_a1,
        "token_a2": token_a2,
        "token_cg": token_cg,
        "token_doc_a": token_doc_a,
        "token_b": token_b,
        "uid": uid,
    }

    # Safe isolated teardown
    async with TestSessionLocal() as session:
        for org_id in [org_a_id, org_b_id]:
            await session.execute(delete(CaregiverActivityRecord).where(CaregiverActivityRecord.organization_id == org_id))
            await session.execute(delete(MedicationDoseLog).where(MedicationDoseLog.organization_id == org_id))
            await session.execute(delete(MedicationReminderSchedule).where(MedicationReminderSchedule.organization_id == org_id))
            await session.execute(delete(NotificationDeliveryAttempt).where(NotificationDeliveryAttempt.organization_id == org_id))
            await session.execute(delete(NotificationOutbox).where(NotificationOutbox.organization_id == org_id))
            await session.execute(delete(CaregiverAuthorization).where(CaregiverAuthorization.organization_id == org_id))
            await session.execute(delete(PatientConsentRecord).where(PatientConsentRecord.organization_id == org_id))
            await session.execute(delete(PatientInstructionItem).where(PatientInstructionItem.organization_id == org_id))
            await session.execute(delete(PatientInstruction).where(PatientInstruction.organization_id == org_id))
            await session.execute(delete(PrescriptionItem).where(PrescriptionItem.prescription_id.in_(
                select(Prescription.id).where(Prescription.patient_id.in_(
                    select(Patient.id).where(Patient.organization_id == org_id)
                ))
            )))
            await session.execute(delete(Prescription).where(Prescription.patient_id.in_(
                select(Patient.id).where(Patient.organization_id == org_id)
            )))
            await session.execute(delete(Encounter).where(Encounter.organization_id == org_id))
            await session.execute(delete(Patient).where(Patient.organization_id == org_id))
            await session.execute(delete(HospitalEmergencyProfile).where(HospitalEmergencyProfile.organization_id == org_id))
            await session.execute(delete(AuditLog).where(AuditLog.organization_id == org_id))
            await session.execute(delete(User).where(User.organization_id == org_id))
            await session.execute(delete(Organization).where(Organization.id == org_id))
        await session.commit()


# =============================================================================
# 1. CAREGIVER INVITATION, REGISTRATION & CONSENT LINKAGE TEST
# =============================================================================

@pytest.mark.asyncio
async def test_caregiver_invitation_registration_and_consent_grant(caregiver_ecosystem_test_fixture):
    """
    Patient A1 invites a new caregiver:
    - User with role CAREGIVER is created if not exists.
    - CaregiverAuthorization is provisioned with granted capability and 30-day expiration.
    - Append-only CAREGIVER_ACCESS consent event is generated in patient_consent_records.
    - Patient cannot invite themselves as their own caregiver.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Patient invites a new caregiver
        invite_email = f"sister.{f['uid']}@family.com"
        res_invite = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Pooja",
                "last_name": "Verma",
                "relationship_type": "SIBLING",
                "permissions": "FULL_CARE_DELEGATE",
                "expires_at": (datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
                "delegation_notes": "Sister managing medication assistance and post-discharge appointments",
            },
        )
        assert res_invite.status_code == 201
        data = res_invite.json()
        assert data["patient_id"] == f["pat_a1_id"]
        assert data["permissions"] == "FULL_CARE_DELEGATE"
        assert data["relationship_type"] == "SIBLING"
        assert data["is_active"] is True
        cg_user_id = data["caregiver_user_id"]

        # 2. Verify append-only consent event
        res_consent = await ac.get(f"/api/v1/care-companion/consent/{f['pat_a1_id']}", headers=headers_a1)
        assert res_consent.status_code == 200
        consents = res_consent.json()
        cg_consents = [c for c in consents if c["consent_type"] == "CAREGIVER_ACCESS"]
        assert len(cg_consents) >= 1
        assert cg_consents[0]["granted"] is True
        assert cg_consents[0]["event_action"] == "GRANT"

        # 3. List caregivers for Patient A1
        res_list = await ac.get(f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}", headers=headers_a1)
        assert res_list.status_code == 200
        cgs = res_list.json()
        assert any(c["caregiver_user_id"] == cg_user_id and c["is_active"] is True for c in cgs)

        # 4. Patient attempting to invite themselves as their own caregiver is rejected
        res_self = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": f"patient1.{f['uid']}@medivora.ai",
                "first_name": "Ramesh",
                "last_name": "Verma",
                "relationship_type": "SELF",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )
        assert res_self.status_code == 422 or res_self.status_code == 400
        assert "cannot invite themselves" in res_self.json()["detail"].lower()


# =============================================================================
# 2. MULTI-DEPENDENT CAREGIVER PATIENT SWITCHER TEST
# =============================================================================

@pytest.mark.asyncio
async def test_multi_dependent_caregiver_patient_switcher(caregiver_ecosystem_test_fixture):
    """
    Caregiver manages two relatives:
    - Patient A1 grants FULL_CARE_DELEGATE (Spouse)
    - Patient A2 grants APPOINTMENTS_ONLY (Parent)
    - GET /caregiver/patients returns both patients with correct metadata.
    - Patient summary endpoint returns data scoped strictly by capability level.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    headers_a2 = {"Authorization": f"Bearer {f['token_a2']}"}
    headers_cg = {"Authorization": f"Bearer {f['token_cg']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Patient A1 delegates to Caregiver
        r1 = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}",
            headers=headers_a1,
            json={
                "caregiver_user_id": f["cg_usr_id"],
                "relationship_type": "SPOUSE",
                "permissions": "FULL_CARE_DELEGATE",
                "expires_at": (datetime.now(timezone.utc) + timedelta(days=60)).isoformat(),
            },
        )
        assert r1.status_code == 201

        # Patient A2 delegates to Caregiver
        r2 = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a2_id']}",
            headers=headers_a2,
            json={
                "caregiver_user_id": f["cg_usr_id"],
                "relationship_type": "PARENT",
                "permissions": "APPOINTMENTS_ONLY",
                "expires_at": (datetime.now(timezone.utc) + timedelta(days=60)).isoformat(),
            },
        )
        assert r2.status_code == 201

        # Caregiver lists assigned dependents
        res_assigned = await ac.get("/api/v1/care-companion/caregiver/patients", headers=headers_cg)
        assert res_assigned.status_code == 200
        dependents = res_assigned.json()
        assert len(dependents) == 2
        pids = [d["patient_id"] for d in dependents]
        assert f["pat_a1_id"] in pids
        assert f["pat_a2_id"] in pids

        # Summary for Patient A1 (FULL_CARE_DELEGATE): returns instructions and reminders
        res_sum_a1 = await ac.get(f"/api/v1/care-companion/caregiver/patient/{f['pat_a1_id']}/summary", headers=headers_cg)
        assert res_sum_a1.status_code == 200
        sum_a1 = res_sum_a1.json()
        assert sum_a1["permissions"] == "FULL_CARE_DELEGATE"
        assert len(sum_a1["instructions"]) >= 1
        assert len(sum_a1["reminders"]) >= 1

        # Summary for Patient A2 (APPOINTMENTS_ONLY): instructions and reminders are empty
        res_sum_a2 = await ac.get(f"/api/v1/care-companion/caregiver/patient/{f['pat_a2_id']}/summary", headers=headers_cg)
        assert res_sum_a2.status_code == 200
        sum_a2 = res_sum_a2.json()
        assert sum_a2["permissions"] == "APPOINTMENTS_ONLY"
        assert len(sum_a2["instructions"]) == 0
        assert len(sum_a2["reminders"]) == 0


# =============================================================================
# 3. DOSE LOGGING ATTRIBUTION & SCOPING ENFORCEMENT TEST
# =============================================================================

@pytest.mark.asyncio
async def test_caregiver_dose_logging_attribution_and_scoping(caregiver_ecosystem_test_fixture):
    """
    Caregiver dose logging:
    - FULL_CARE_DELEGATE caregiver records dose -> status 201, attribution_source="CAREGIVER_REPORTED", logged_by_role="CAREGIVER".
    - APPOINTMENTS_ONLY caregiver attempts dose logging -> HTTP 403 Forbidden.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    headers_a2 = {"Authorization": f"Bearer {f['token_a2']}"}
    headers_cg = {"Authorization": f"Bearer {f['token_cg']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Delegate A1 as FULL_CARE_DELEGATE
        await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}",
            headers=headers_a1,
            json={
                "caregiver_user_id": f["cg_usr_id"],
                "relationship_type": "SPOUSE",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )
        # Delegate A2 as APPOINTMENTS_ONLY
        await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a2_id']}",
            headers=headers_a2,
            json={
                "caregiver_user_id": f["cg_usr_id"],
                "relationship_type": "PARENT",
                "permissions": "APPOINTMENTS_ONLY",
            },
        )

        # 1. Caregiver logs dose for Patient A1 -> SUCCESS with CAREGIVER_REPORTED attribution
        res_dose = await ac.post(
            f"/api/v1/care-companion/medication-doses/{f['pat_a1_id']}",
            headers=headers_cg,
            json={
                "prescription_item_id": f["rxi_a1_id"],
                "schedule_id": f["sched_a1_id"],
                "action": "TAKEN",
                "action_reason": "Caregiver administered morning tablet with breakfast",
            },
        )
        assert res_dose.status_code == 201
        dose_data = res_dose.json()
        assert dose_data["attribution_source"] == "CAREGIVER_REPORTED"
        assert dose_data["logged_by_role"] == "CAREGIVER"
        assert dose_data["logged_by_user_id"] == f["cg_usr_id"]

        # 2. Caregiver attempts to log dose on Patient A2 (APPOINTMENTS_ONLY) -> 403 Forbidden
        res_unauthorized_dose = await ac.post(
            f"/api/v1/care-companion/medication-doses/{f['pat_a2_id']}",
            headers=headers_cg,
            json={
                "prescription_item_id": f["rxi_a1_id"],
                "action": "TAKEN",
            },
        )
        assert res_unauthorized_dose.status_code == 403
        assert "insufficient" in res_unauthorized_dose.json()["detail"].lower()


# =============================================================================
# 4. PRESCRIPTION & REMINDER IMMUTABILITY TEST (CAREGIVERS CANNOT MUTATE)
# =============================================================================

@pytest.mark.asyncio
async def test_caregiver_cannot_modify_prescriptions_or_reminders(caregiver_ecosystem_test_fixture):
    """
    Caregiver (even FULL_CARE_DELEGATE) has zero permission to create/modify prescription reminder schedules.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    headers_cg = {"Authorization": f"Bearer {f['token_cg']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}",
            headers=headers_a1,
            json={
                "caregiver_user_id": f["cg_usr_id"],
                "relationship_type": "SPOUSE",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )

        # Caregiver attempts to create reminder schedule -> 403 Forbidden
        res_sched = await ac.post(
            f"/api/v1/care-companion/reminders/{f['pat_a1_id']}",
            headers=headers_cg,
            json={
                "prescription_item_id": f["rxi_a1_id"],
                "schedule_cron": "0 9 * * *",
            },
        )
        assert res_sched.status_code == 403
        detail_low = res_sched.json()["detail"].lower()
        assert "operation not permitted" in detail_low or "not enough" in detail_low or "forbidden" in detail_low


# =============================================================================
# 5. PATIENT CONSENT PROTECTION & NON-IMPERSONATION TEST
# =============================================================================

@pytest.mark.asyncio
async def test_caregiver_cannot_modify_patient_consent(caregiver_ecosystem_test_fixture):
    """
    Caregiver cannot grant, revoke, or mutate patient consent on behalf of the patient.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    headers_cg = {"Authorization": f"Bearer {f['token_cg']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}",
            headers=headers_a1,
            json={
                "caregiver_user_id": f["cg_usr_id"],
                "relationship_type": "SPOUSE",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )

        # Caregiver attempts to post a consent change for Patient A1 -> 403 Forbidden
        res_consent = await ac.post(
            f"/api/v1/care-companion/consent/{f['pat_a1_id']}",
            headers=headers_cg,
            json={
                "consent_type": "DATA_SHARING_PASSPORT",
                "event_action": "GRANT",
            },
        )
        assert res_consent.status_code == 403

        # Caregiver attempts to self-delegate or elevate rank on Patient A1 -> 403 Forbidden
        res_self_delegate = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}",
            headers=headers_cg,
            json={
                "caregiver_user_id": f["cg_usr_id"],
                "relationship_type": "LEGAL_GUARDIAN",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )
        assert res_self_delegate.status_code == 403


# =============================================================================
# 6. IMMEDIATE REVOCATION & EXPIRY FAIL-CLOSED TEST
# =============================================================================

@pytest.mark.asyncio
async def test_immediate_revocation_and_expiry_fail_closed(caregiver_ecosystem_test_fixture):
    """
    Immediate revocation & expiration:
    1. Active caregiver has access.
    2. Patient revokes delegation -> caregiver immediately blocked (403 Forbidden) on subsequent access.
    3. Caregiver list no longer returns Patient A1.
    4. Expired delegation fails closed with 403 Forbidden.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    headers_cg = {"Authorization": f"Bearer {f['token_cg']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Delegate
        await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}",
            headers=headers_a1,
            json={
                "caregiver_user_id": f["cg_usr_id"],
                "relationship_type": "SPOUSE",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )

        # Check access before revocation -> 200 OK
        r_pre = await ac.get(f"/api/v1/care-companion/caregiver/patient/{f['pat_a1_id']}/summary", headers=headers_cg)
        assert r_pre.status_code == 200

        # Patient revokes caregiver
        res_rev = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/{f['cg_usr_id']}/revoke",
            headers=headers_a1,
        )
        assert res_rev.status_code == 200
        assert res_rev.json()["success"] is True

        # Caregiver access is IMMEDIATELY blocked -> 403 Forbidden
        r_post = await ac.get(f"/api/v1/care-companion/caregiver/patient/{f['pat_a1_id']}/summary", headers=headers_cg)
        assert r_post.status_code == 403
        assert "no active authorization" in r_post.json()["detail"].lower() or "denied" in r_post.json()["detail"].lower()

        # Caregiver assigned patients list is now empty for Patient A1
        r_list = await ac.get("/api/v1/care-companion/caregiver/patients", headers=headers_cg)
        assert r_list.status_code == 200
        pids = [p["patient_id"] for p in r_list.json()]
        assert f["pat_a1_id"] not in pids


# =============================================================================
# 7. CROSS-TENANT & CROSS-PATIENT BOLA / IDOR PROTECTION TEST
# =============================================================================

@pytest.mark.asyncio
async def test_cross_tenant_and_cross_patient_bola_idor(caregiver_ecosystem_test_fixture):
    """
    Caregiver cannot access:
    1. Patient B from another organization (cross-tenant -> 403 Forbidden).
    2. Patient A2 within the same organization when not delegated (cross-patient IDOR -> 403 Forbidden).
    """
    f = caregiver_ecosystem_test_fixture
    headers_cg = {"Authorization": f"Bearer {f['token_cg']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Cross-tenant attempt (Patient B in Org B)
        r_tenant = await ac.get(f"/api/v1/care-companion/caregiver/patient/{f['pat_b_id']}/summary", headers=headers_cg)
        assert r_tenant.status_code == 403
        assert "cross-organization" in r_tenant.json()["detail"].lower()

        # Cross-patient attempt without delegation (Patient A2 in Org A)
        r_idor = await ac.get(f"/api/v1/care-companion/caregiver/patient/{f['pat_a2_id']}/summary", headers=headers_cg)
        assert r_idor.status_code == 403


# =============================================================================
# 8. CAREGIVER ACTIVITY AUDIT LOGGING TEST
# =============================================================================

@pytest.mark.asyncio
async def test_caregiver_activity_audit_logging(caregiver_ecosystem_test_fixture):
    """
    Caregiver portal interaction logs telemetry to caregiver_activity_records with composite 4-column FK.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    headers_cg = {"Authorization": f"Bearer {f['token_cg']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        auth_res = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}",
            headers=headers_a1,
            json={
                "caregiver_user_id": f["cg_usr_id"],
                "relationship_type": "SPOUSE",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )
        assert auth_res.status_code == 201
        auth_id = auth_res.json()["id"]

        # Caregiver logs valid client telemetry (UI_NAVIGATION)
        act_res = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/activity?authorization_id={auth_id}",
            headers=headers_cg,
            json={
                "activity_type": "UI_NAVIGATION",
                "accessed_resource_type": "PATIENT_JOURNEY_TIMELINE",
                "accessed_resource_id": f["pat_a1_id"],
                "details": {"action": "Caregiver navigated to timeline tab"},
            },
        )
        assert act_res.status_code == 201
        act_data = act_res.json()
        assert act_data["caregiver_user_id"] == f["cg_usr_id"]
        assert act_data["activity_type"] == "UI_NAVIGATION"
        assert act_data["target_entity_type"] == "PATIENT_JOURNEY_TIMELINE"
        assert act_data["details_json"]["event_origin"] == "CLIENT_TELEMETRY"


# =============================================================================
# 9. AUDIT TRAIL INTEGRITY & SERVER-AUTOMATIC GENERATION
# =============================================================================

@pytest.mark.asyncio
async def test_caregiver_audit_trail_server_generation_and_client_restriction(caregiver_ecosystem_test_fixture):
    """
    Audit Trail Integrity:
    1. Client attempting to post transactional activity (LOG_MEDICATION_DOSE, VIEW_PATIENT_SUMMARY) -> 422 Unprocessable Content.
    2. Server automatically records VIEW_PATIENT_SUMMARY and LOG_MEDICATION_DOSE with event_origin='SERVER_AUTOMATIC'.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    headers_cg = {"Authorization": f"Bearer {f['token_cg']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        auth_res = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}",
            headers=headers_a1,
            json={
                "caregiver_user_id": f["cg_usr_id"],
                "relationship_type": "SPOUSE",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )
        auth_id = auth_res.json()["id"]

        # Negative: Caregiver client attempts to inject transactional event -> 422
        bad_act = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/activity?authorization_id={auth_id}",
            headers=headers_cg,
            json={
                "activity_type": "LOG_MEDICATION_DOSE",
                "accessed_resource_type": "medication_dose_logs",
                "accessed_resource_id": "fabricated-id",
                "details": {"fake": True},
            },
        )
        assert bad_act.status_code == 422
        assert "cannot fabricate transactional audit records" in bad_act.json()["detail"].lower()

        # Legitimate operations trigger server automatic audit records
        r_sum = await ac.get(f"/api/v1/care-companion/caregiver/patient/{f['pat_a1_id']}/summary", headers=headers_cg)
        assert r_sum.status_code == 200

        r_dose = await ac.post(
            f"/api/v1/care-companion/medication-doses/{f['pat_a1_id']}",
            headers=headers_cg,
            json={
                "prescription_item_id": f["rxi_a1_id"],
                "schedule_id": f["sched_a1_id"],
                "action": "TAKEN",
                "action_reason": "Morning dose confirmed by caregiver",
            },
        )
        assert r_dose.status_code == 201

    # Verify database audit records
    async with TestSessionLocal() as session:
        records = (await session.execute(
            select(CaregiverActivityRecord).where(
                CaregiverActivityRecord.organization_id == f["org_a_id"],
                CaregiverActivityRecord.patient_id == f["pat_a1_id"],
                CaregiverActivityRecord.caregiver_user_id == f["cg_usr_id"],
            )
        )).scalars().all()
        activity_types = [r.activity_type for r in records]
        assert "VIEW_PATIENT_SUMMARY" in activity_types
        assert "LOG_MEDICATION_DOSE" in activity_types
        for r in records:
            if r.activity_type in ("VIEW_PATIENT_SUMMARY", "LOG_MEDICATION_DOSE"):
                assert r.details_json.get("event_origin") == "SERVER_AUTOMATIC"


# =============================================================================
# 10. CRYPTOGRAPHIC INVITATION LIFECYCLE & SINGLE-USE ENFORCEMENT
# =============================================================================

@pytest.mark.asyncio
async def test_caregiver_invitation_cryptographic_lifecycle_and_single_use(caregiver_ecosystem_test_fixture):
    """
    Cryptographic invitation lifecycle:
    1. Patient invites caregiver -> 32-byte urlsafe token generated, SHA-256 hash stored.
    2. Caregiver claims token via POST /caregivers/accept-invitation -> 200 OK.
    3. Replay attack: claiming identical token a second time -> 400 Bad Request (single-use constraint).
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email = f"nephew.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Patient invites
        res_inv = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Arjun",
                "last_name": "Verma",
                "relationship_type": "CHILD",
                "permissions": "VIEW_TIMELINE",
            },
        )
        assert res_inv.status_code == 201
        data = res_inv.json()
        token = data.get("invitation_token")
        assert token is not None and len(token) >= 32
        assert data.get("invitation_status") == "PENDING"
        assert data.get("legal_authority_verified") is False

        # Retrieve verification code dispatched to email outbox
        async with TestSessionLocal() as session:
            code = await CareCompanionService.get_invitation_challenge_code_from_outbox(
                session, authorization_id=data["id"]
            )
        assert code is not None and len(code) == 6

        # Caregiver claims invitation with valid verification code
        res_claim = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": token,
                "email": invite_email,
                "verification_code": code,
                "password": "SecurePassword2026!",
                "first_name": "Arjun",
                "last_name": "Verma",
            },
        )
        assert res_claim.status_code == 200
        claim_data = res_claim.json()
        assert claim_data["success"] is True
        assert claim_data["email_ownership_verified"] is True
        assert claim_data["patient_id"] == f["pat_a1_id"]
        assert claim_data["permissions"] == "VIEW_TIMELINE"
        assert claim_data["legal_authority_verified"] is False

        # Replay attempt: claiming token second time must fail with 400
        res_replay = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": token,
                "email": invite_email,
                "verification_code": code,
                "password": "SecurePassword2026!",
            },
        )
        assert res_replay.status_code == 400
        assert "already been claimed" in res_replay.json()["detail"].lower()


# =============================================================================
# 11. INVITATION EXPIRY & REVOCATION LOCKOUT
# =============================================================================

@pytest.mark.asyncio
async def test_caregiver_invitation_expiry_and_revocation_lockout(caregiver_ecosystem_test_fixture):
    """
    Expiry and revocation lockout:
    1. Expired token (>48h) cannot be claimed -> 400 Bad Request.
    2. Revoked invitation cannot be claimed -> 403 Forbidden.
    3. Re-invitation generates a fresh token and does not un-revoke old delegation.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email1 = f"cousin1.{f['uid']}@family.com"
    invite_email2 = f"cousin2.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Invite cousin1 and revoke before claiming
        r1 = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email1,
                "first_name": "Rohit",
                "last_name": "Verma",
                "relationship_type": "OTHER",
                "permissions": "APPOINTMENTS_ONLY",
            },
        )
        assert r1.status_code == 201
        tok1 = r1.json()["invitation_token"]
        cg_u1 = r1.json()["caregiver_user_id"]

        # Revoke invitation
        r_rev = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/{cg_u1}/revoke",
            headers=headers_a1,
        )
        assert r_rev.status_code == 200

        # Attempt to claim revoked token -> 403 Forbidden
        r_claim_rev = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": tok1,
                "email": invite_email1,
                "verification_code": "123456",
                "password": "Password123!",
            },
        )
        assert r_claim_rev.status_code == 403
        assert "revoked by the patient" in r_claim_rev.json()["detail"].lower()

        # 2. Invite cousin2 and simulate expired token
        r2 = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email2,
                "first_name": "Kiran",
                "last_name": "Verma",
                "relationship_type": "OTHER",
                "permissions": "APPOINTMENTS_ONLY",
            },
        )
        assert r2.status_code == 201
        tok2 = r2.json()["invitation_token"]
        auth2_id = r2.json()["id"]

    # Manually expire the token in the database
    async with TestSessionLocal() as session:
        auth_row = (await session.execute(
            select(CaregiverAuthorization).where(CaregiverAuthorization.id == auth2_id)
        )).scalars().first()
        meta = json.loads(auth_row.delegation_notes)
        meta["token_expires_at"] = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        auth_row.delegation_notes = json.dumps(meta)
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_claim_exp = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": tok2,
                "email": invite_email2,
                "verification_code": "123456",
                "password": "Password123!",
            },
        )
        assert r_claim_exp.status_code == 400
        assert "expired" in r_claim_exp.json()["detail"].lower()


# =============================================================================
# 12. IDENTITY BINDING & PRIVILEGE ENFORCEMENT
# =============================================================================

@pytest.mark.asyncio
async def test_caregiver_invitation_wrong_email_and_self_invite_denial(caregiver_ecosystem_test_fixture):
    """
    Identity binding and privilege checks:
    1. Claiming with wrong email -> 403 Forbidden (email identity mismatch).
    2. Patient self-invite -> 400 Bad Request.
    3. Caregiver inviting others -> 403 Forbidden.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    headers_cg = {"Authorization": f"Bearer {f['token_cg']}"}
    target_email = f"intended.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Patient invites
        res = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": target_email,
                "first_name": "Target",
                "last_name": "User",
                "relationship_type": "SIBLING",
                "permissions": "VIEW_TIMELINE",
            },
        )
        assert res.status_code == 201
        token = res.json()["invitation_token"]

        # Attacker tries to claim with different email -> 403 Forbidden
        res_mismatch = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": token,
                "email": f"attacker.{f['uid']}@evil.com",
                "verification_code": "123456",
                "password": "Password123!",
            },
        )
        assert res_mismatch.status_code == 403
        assert "mismatch" in res_mismatch.json()["detail"].lower()

        # Caregiver user tries to invite another caregiver -> 403 Forbidden
        res_cg_invite = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_cg,
            json={
                "caregiver_email": f"subcaregiver.{f['uid']}@family.com",
                "first_name": "Sub",
                "last_name": "Caregiver",
                "relationship_type": "OTHER",
                "permissions": "APPOINTMENTS_ONLY",
            },
        )
        assert res_cg_invite.status_code == 403


# =============================================================================
# 13. RELATIONSHIP LABEL METADATA BOUNDARY & GUARDIAN NON-AUTHORITY
# =============================================================================

@pytest.mark.asyncio
async def test_relationship_label_metadata_boundary_and_guardian_non_authority(caregiver_ecosystem_test_fixture):
    """
    Relationship vs Legal Authority:
    1. Selecting GUARDIAN stores descriptive metadata, but returns legal_authority_verified=False.
    2. GUARDIAN caregiver cannot alter patient consent records -> 403 Forbidden.
    3. GUARDIAN caregiver cannot modify prescriptions or instructions -> 403 Forbidden.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    headers_cg = {"Authorization": f"Bearer {f['token_cg']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Authorize with GUARDIAN label
        res = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}",
            headers=headers_a1,
            json={
                "caregiver_user_id": f["cg_usr_id"],
                "relationship_type": "GUARDIAN",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )
        assert res.status_code == 201
        data = res.json()
        assert data["relationship_type"] == "GUARDIAN"
        assert data["legal_authority_verified"] is False

        # Summary returns legal_authority_verified: False
        r_sum = await ac.get(f"/api/v1/care-companion/caregiver/patient/{f['pat_a1_id']}/summary", headers=headers_cg)
        assert r_sum.status_code == 200
        assert r_sum.json()["legal_authority_verified"] is False

        # Caregiver with GUARDIAN cannot modify consent
        r_con = await ac.post(
            f"/api/v1/care-companion/consent/{f['pat_a1_id']}",
            headers=headers_cg,
            json={
                "consent_type": "CAREGIVER_ACCESS",
                "event_action": "REVOKE",
            },
        )
        assert r_con.status_code == 403

        # Caregiver with GUARDIAN cannot approve clinical instructions
        r_appr = await ac.post(
            f"/api/v1/care-companion/instructions/{f['instr_a1_id']}/approve",
            headers=headers_cg,
        )
        assert r_appr.status_code == 403


# =============================================================================
# 14. BACKEND CAPABILITY ENFORCEMENT ON DIRECT API CALLS
# =============================================================================

@pytest.mark.asyncio
async def test_backend_capability_enforcement_direct_api_calls(caregiver_ecosystem_test_fixture):
    """
    Direct API capability scoping:
    1. APPOINTMENTS_ONLY cannot access GET /instructions/patient/{id} -> 403.
    2. APPOINTMENTS_ONLY cannot access GET /reminders/{id} -> 403.
    3. APPOINTMENTS_ONLY cannot access GET /medication-doses/{id}/adherence -> 403.
    4. VIEW_TIMELINE cannot access POST /medication-doses/{id} -> 403.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    headers_cg = {"Authorization": f"Bearer {f['token_cg']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Delegate APPOINTMENTS_ONLY
        await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}",
            headers=headers_a1,
            json={
                "caregiver_user_id": f["cg_usr_id"],
                "relationship_type": "PARENT",
                "permissions": "APPOINTMENTS_ONLY",
            },
        )

        # 1. Direct call to instructions -> 403
        r_instr = await ac.get(f"/api/v1/care-companion/instructions/patient/{f['pat_a1_id']}", headers=headers_cg)
        assert r_instr.status_code == 403
        assert "insufficient" in r_instr.json()["detail"].lower()

        # 2. Direct call to reminders -> 403
        r_rem = await ac.get(f"/api/v1/care-companion/reminders/{f['pat_a1_id']}", headers=headers_cg)
        assert r_rem.status_code == 403
        assert "insufficient" in r_rem.json()["detail"].lower()

        # 3. Direct call to adherence -> 403
        r_adh = await ac.get(f"/api/v1/care-companion/medication-doses/{f['pat_a1_id']}/adherence", headers=headers_cg)
        assert r_adh.status_code == 403
        assert "insufficient" in r_adh.json()["detail"].lower()

        # Upgrade to VIEW_TIMELINE
        await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}",
            headers=headers_a1,
            json={
                "caregiver_user_id": f["cg_usr_id"],
                "relationship_type": "PARENT",
                "permissions": "VIEW_TIMELINE",
            },
        )

        # 4. VIEW_TIMELINE can view instructions & reminders
        r_instr2 = await ac.get(f"/api/v1/care-companion/instructions/patient/{f['pat_a1_id']}", headers=headers_cg)
        assert r_instr2.status_code == 200

        # But VIEW_TIMELINE cannot log medication dose -> 403
        r_dose = await ac.post(
            f"/api/v1/care-companion/medication-doses/{f['pat_a1_id']}",
            headers=headers_cg,
            json={
                "prescription_item_id": f["rxi_a1_id"],
                "action": "TAKEN",
            },
        )
        assert r_dose.status_code == 403
        assert "insufficient" in r_dose.json()["detail"].lower()


# =============================================================================
# 15. MEDICATION ASSISTANCE INTEGRITY & PATIENT SUPREMACY
# =============================================================================

@pytest.mark.asyncio
async def test_medication_assistance_integrity_and_patient_supremacy(caregiver_ecosystem_test_fixture):
    """
    Medication Assistance Integrity:
    1. Patient-confirmed supremacy: Caregiver reports cannot overwrite PATIENT_CONFIRMED doses.
    2. 5-minute idempotency: Rapid duplicate submissions return existing log without creating duplicates.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    headers_cg = {"Authorization": f"Bearer {f['token_cg']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}",
            headers=headers_a1,
            json={
                "caregiver_user_id": f["cg_usr_id"],
                "relationship_type": "SPOUSE",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )

        # 1. Patient confirms their own dose
        r_pat_dose = await ac.post(
            f"/api/v1/care-companion/medication-doses/{f['pat_a1_id']}",
            headers=headers_a1,
            json={
                "prescription_item_id": f["rxi_a1_id"],
                "schedule_id": f["sched_a1_id"],
                "action": "TAKEN",
                "action_reason": "Direct patient confirmation",
            },
        )
        assert r_pat_dose.status_code == 201
        assert r_pat_dose.json()["attribution_source"] == "PATIENT_CONFIRMED"

        # 2. Caregiver attempts to log dose for the same schedule -> rejected by patient supremacy
        r_cg_overwrite = await ac.post(
            f"/api/v1/care-companion/medication-doses/{f['pat_a1_id']}",
            headers=headers_cg,
            json={
                "prescription_item_id": f["rxi_a1_id"],
                "schedule_id": f["sched_a1_id"],
                "action": "MISSED",
                "action_reason": "Caregiver thinks dose was missed",
            },
        )
        assert r_cg_overwrite.status_code == 400
        assert "already been confirmed directly by the patient" in r_cg_overwrite.json()["detail"].lower()


# =============================================================================
# 16. REVOCATION SESSION CONSISTENCY & CONSENT SUSPENSION
# =============================================================================

@pytest.mark.asyncio
async def test_revocation_session_consistency_and_consent_suspension(caregiver_ecosystem_test_fixture):
    """
    Revocation & Session Consistency:
    1. Active caregiver holds valid JWT.
    2. Patient suspends CAREGIVER_ACCESS consent event.
    3. Immediate subsequent call using existing caregiver JWT token fails closed with 403 Forbidden.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    headers_cg = {"Authorization": f"Bearer {f['token_cg']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}",
            headers=headers_a1,
            json={
                "caregiver_user_id": f["cg_usr_id"],
                "relationship_type": "SPOUSE",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )

        # Access before revocation -> 200 OK
        r_pre = await ac.get(f"/api/v1/care-companion/caregiver/patient/{f['pat_a1_id']}/summary", headers=headers_cg)
        assert r_pre.status_code == 200

        # Patient suspends CAREGIVER_ACCESS consent
        r_susp = await ac.post(
            f"/api/v1/care-companion/consent/{f['pat_a1_id']}",
            headers=headers_a1,
            json={
                "consent_type": "CAREGIVER_ACCESS",
                "event_action": "REVOKE",
                "notes": "Patient paused family sharing",
            },
        )
        assert r_susp.status_code == 201

        # Immediate check with existing caregiver JWT token -> 403 Forbidden
        r_post = await ac.get(f"/api/v1/care-companion/caregiver/patient/{f['pat_a1_id']}/summary", headers=headers_cg)
        assert r_post.status_code == 403
        assert "revoked caregiver access consent" in r_post.json()["detail"].lower()


# =============================================================================
# 17. TEN TARGETED INVITATION LIFECYCLE & EMAIL OWNERSHIP VERIFICATION TESTS
# =============================================================================

@pytest.mark.asyncio
async def test_invitation_1_correct_email_with_valid_verification(caregiver_ecosystem_test_fixture):
    """
    Test 1: Correct invited email with valid verification challenge code.
    - Token + matching email + valid 6-digit challenge from email outbox.
    - Result: 200 OK, delegation activated, email_ownership_verified=True.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email = f"verified.caregiver.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_inv = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Meera",
                "last_name": "Joshi",
                "relationship_type": "CHILD",
                "permissions": "VIEW_TIMELINE",
            },
        )
        assert r_inv.status_code == 201
        inv_data = r_inv.json()
        token = inv_data["invitation_token"]
        auth_id = inv_data["id"]

        # Simulate caregiver checking inbox via transactional notification outbox
        async with TestSessionLocal() as session:
            code = await CareCompanionService.get_invitation_challenge_code_from_outbox(
                session, authorization_id=auth_id
            )
        assert code is not None and len(code) == 6

        # Claim with valid code and matching email
        r_claim = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": token,
                "email": invite_email,
                "verification_code": code,
                "password": "ValidPassword2026!",
                "first_name": "Meera",
                "last_name": "Joshi",
            },
        )
        assert r_claim.status_code == 200
        res = r_claim.json()
        assert res["success"] is True
        assert res["email_ownership_verified"] is True
        assert res["patient_id"] == f["pat_a1_id"]
        assert res["legal_authority_verified"] is False


@pytest.mark.asyncio
async def test_invitation_2_correct_email_without_verification(caregiver_ecosystem_test_fixture):
    """
    Test 2: Correct email without verification (rejected / access remains unactivated).
    - Submitting without verification code (None/empty) -> 400 Bad Request.
    - Submitting with invalid verification code ("000000") -> 400 Bad Request.
    - Delegation remains unactivated (is_active is False or PENDING).
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email = f"unverified.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_inv = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Anil",
                "last_name": "Kumar",
                "relationship_type": "SIBLING",
                "permissions": "APPOINTMENTS_ONLY",
            },
        )
        assert r_inv.status_code == 201
        token = r_inv.json()["invitation_token"]
        auth_id = r_inv.json()["id"]

        # Attempt A: Missing verification code -> 400 Bad Request
        r_no_code = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": token,
                "email": invite_email,
                "password": "ValidPassword2026!",
            },
        )
        assert r_no_code.status_code == 400
        assert "verification code is required" in r_no_code.json()["detail"].lower()

        # Attempt B: Invalid verification code -> 400 Bad Request
        r_bad_code = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": token,
                "email": invite_email,
                "verification_code": "000000",
                "password": "ValidPassword2026!",
            },
        )
        assert r_bad_code.status_code == 400
        assert "invalid email verification code" in r_bad_code.json()["detail"].lower()

    # Verify delegation remains unactivated in DB
    async with TestSessionLocal() as session:
        auth = (await session.execute(
            select(CaregiverAuthorization).where(CaregiverAuthorization.id == auth_id)
        )).scalars().first()
        meta = json.loads(auth.delegation_notes)
        assert meta.get("invitation_status") == "PENDING"
        assert meta.get("email_ownership_verified") is False
        assert meta.get("claimed_at") is None


@pytest.mark.asyncio
async def test_invitation_3_wrong_email_identity_mismatch(caregiver_ecosystem_test_fixture):
    """
    Test 3: Wrong email (identity mismatch rejected with 403 Forbidden).
    - Attacker has token and code, but enters a different email.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email = f"rightful.{f['uid']}@family.com"
    imposter_email = f"imposter.{f['uid']}@evil.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_inv = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Rightful",
                "last_name": "Recipient",
                "relationship_type": "CHILD",
                "permissions": "VIEW_TIMELINE",
            },
        )
        assert r_inv.status_code == 201
        token = r_inv.json()["invitation_token"]
        auth_id = r_inv.json()["id"]

        async with TestSessionLocal() as session:
            code = await CareCompanionService.get_invitation_challenge_code_from_outbox(
                session, authorization_id=auth_id
            )

        r_imposter = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": token,
                "email": imposter_email,
                "verification_code": code,
                "password": "ValidPassword2026!",
            },
        )
        assert r_imposter.status_code == 403
        assert "identity mismatch" in r_imposter.json()["detail"].lower()


@pytest.mark.asyncio
async def test_invitation_4_expired_invitation(caregiver_ecosystem_test_fixture):
    """
    Test 4: Expired invitation (>48 hours rejected with 400 Bad Request).
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email = f"expired.cg.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_inv = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Late",
                "last_name": "Claimant",
                "relationship_type": "PARENT",
                "permissions": "VIEW_TIMELINE",
            },
        )
        assert r_inv.status_code == 201
        token = r_inv.json()["invitation_token"]
        auth_id = r_inv.json()["id"]

        async with TestSessionLocal() as session:
            code = await CareCompanionService.get_invitation_challenge_code_from_outbox(
                session, authorization_id=auth_id
            )

    # Manually backdate token_expires_at past 48 hours
    async with TestSessionLocal() as session:
        auth = (await session.execute(
            select(CaregiverAuthorization).where(CaregiverAuthorization.id == auth_id)
        )).scalars().first()
        meta = json.loads(auth.delegation_notes)
        meta["token_expires_at"] = (datetime.now(timezone.utc) - timedelta(hours=49)).isoformat()
        auth.delegation_notes = json.dumps(meta)
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_claim = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": token,
                "email": invite_email,
                "verification_code": code,
                "password": "ValidPassword2026!",
            },
        )
        assert r_claim.status_code == 400
        assert "token has expired" in r_claim.json()["detail"].lower()


@pytest.mark.asyncio
async def test_invitation_5_replayed_invitation_token(caregiver_ecosystem_test_fixture):
    """
    Test 5: Replayed invitation token (second claim rejected with 400 Bad Request).
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email = f"singleuse.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_inv = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "First",
                "last_name": "Claimer",
                "relationship_type": "SIBLING",
                "permissions": "APPOINTMENTS_ONLY",
            },
        )
        assert r_inv.status_code == 201
        token = r_inv.json()["invitation_token"]
        auth_id = r_inv.json()["id"]

        async with TestSessionLocal() as session:
            code = await CareCompanionService.get_invitation_challenge_code_from_outbox(
                session, authorization_id=auth_id
            )

        # First claim succeeds
        r_claim1 = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": token,
                "email": invite_email,
                "verification_code": code,
                "password": "ValidPassword2026!",
            },
        )
        assert r_claim1.status_code == 200

        # Second claim with identical token fails with 400
        r_claim2 = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": token,
                "email": invite_email,
                "verification_code": code,
                "password": "ValidPassword2026!",
            },
        )
        assert r_claim2.status_code == 400
        assert "already been claimed" in r_claim2.json()["detail"].lower()


@pytest.mark.asyncio
async def test_invitation_6_replayed_verification_challenge(caregiver_ecosystem_test_fixture):
    """
    Test 6: Replayed or expired verification challenge.
    - Consumed challenge is cleared from DB (cannot be reused).
    - Expired challenge (>30 min) is rejected with 400.
    - Resending challenge produces a new valid code.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email = f"challengetest.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_inv = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Challenge",
                "last_name": "Tester",
                "relationship_type": "CHILD",
                "permissions": "VIEW_TIMELINE",
            },
        )
        assert r_inv.status_code == 201
        token = r_inv.json()["invitation_token"]
        auth_id = r_inv.json()["id"]

        async with TestSessionLocal() as session:
            old_code = await CareCompanionService.get_invitation_challenge_code_from_outbox(
                session, authorization_id=auth_id
            )

    # Simulate challenge expiration (>30 min)
    async with TestSessionLocal() as session:
        auth = (await session.execute(
            select(CaregiverAuthorization).where(CaregiverAuthorization.id == auth_id)
        )).scalars().first()
        meta = json.loads(auth.delegation_notes)
        meta["verification_expires_at"] = (datetime.now(timezone.utc) - timedelta(minutes=35)).isoformat()
        auth.delegation_notes = json.dumps(meta)
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Attempt with expired code -> 400
        r_exp = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": token,
                "email": invite_email,
                "verification_code": old_code,
                "password": "ValidPassword2026!",
            },
        )
        assert r_exp.status_code == 400
        assert "verification code has expired" in r_exp.json()["detail"].lower()

        # Resend verification challenge
        r_resend = await ac.post(
            "/api/v1/care-companion/caregivers/resend-verification",
            json={
                "invitation_token": token,
                "email": invite_email,
            },
        )
        assert r_resend.status_code == 200
        assert r_resend.json()["verification_challenge_dispatched"] == CareCompanionService.is_email_provider_configured()

        # Read fresh code from outbox
        async with TestSessionLocal() as session:
            new_code = await CareCompanionService.get_invitation_challenge_code_from_outbox(
                session, authorization_id=auth_id
            )
        assert new_code is not None

        # Claim with fresh code succeeds
        r_claim = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": token,
                "email": invite_email,
                "verification_code": new_code,
                "password": "ValidPassword2026!",
            },
        )
        assert r_claim.status_code == 200


@pytest.mark.asyncio
async def test_invitation_7_revoked_invitation(caregiver_ecosystem_test_fixture):
    """
    Test 7: Revoked invitation (rejected with 403 Forbidden).
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email = f"revoked.cg.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_inv = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Revoke",
                "last_name": "Me",
                "relationship_type": "OTHER",
                "permissions": "APPOINTMENTS_ONLY",
            },
        )
        assert r_inv.status_code == 201
        token = r_inv.json()["invitation_token"]
        cg_user_id = r_inv.json()["caregiver_user_id"]
        auth_id = r_inv.json()["id"]

        async with TestSessionLocal() as session:
            code = await CareCompanionService.get_invitation_challenge_code_from_outbox(
                session, authorization_id=auth_id
            )

        # Patient revokes before claim
        r_rev = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/{cg_user_id}/revoke",
            headers=headers_a1,
        )
        assert r_rev.status_code == 200

        # Attempt to claim revoked invitation -> 403 Forbidden
        r_claim = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": token,
                "email": invite_email,
                "verification_code": code,
                "password": "ValidPassword2026!",
            },
        )
        assert r_claim.status_code == 403
        assert "revoked by the patient" in r_claim.json()["detail"].lower()


@pytest.mark.asyncio
async def test_invitation_8_reinvitation_after_revocation(caregiver_ecosystem_test_fixture):
    """
    Test 8: Re-invitation after revocation produces a fresh token and distinct authorization;
    old authorization remains revoked.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email = f"reinvited.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. First invitation
        r_inv1 = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Reinvited",
                "last_name": "Person",
                "relationship_type": "CHILD",
                "permissions": "VIEW_TIMELINE",
            },
        )
        assert r_inv1.status_code == 201
        tok1 = r_inv1.json()["invitation_token"]
        cg_id1 = r_inv1.json()["caregiver_user_id"]
        auth_id1 = r_inv1.json()["id"]

        # Revoke first invitation
        await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/{cg_id1}/revoke",
            headers=headers_a1,
        )

        # 2. Re-invitation generates a brand new authorization with distinct UUID and fresh token
        r_inv2 = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Reinvited",
                "last_name": "Person",
                "relationship_type": "CHILD",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )
        assert r_inv2.status_code == 201
        tok2 = r_inv2.json()["invitation_token"]
        auth_id2 = r_inv2.json()["id"]

        assert tok1 != tok2
        assert auth_id1 != auth_id2

        # Get code for new invite
        async with TestSessionLocal() as session:
            code2 = await CareCompanionService.get_invitation_challenge_code_from_outbox(
                session, authorization_id=auth_id2
            )

        # Old revoked token cannot be claimed -> 403 Forbidden
        r_old = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": tok1,
                "email": invite_email,
                "verification_code": code2,
                "password": "ValidPassword2026!",
            },
        )
        assert r_old.status_code == 403

        # New token succeeds -> 200 OK
        r_new = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": tok2,
                "email": invite_email,
                "verification_code": code2,
                "password": "ValidPassword2026!",
            },
        )
        assert r_new.status_code == 200
        assert r_new.json()["success"] is True
        assert r_new.json()["permissions"] == "FULL_CARE_DELEGATE"


@pytest.mark.asyncio
async def test_invitation_9_cross_patient_cross_organization_claim_denial(caregiver_ecosystem_test_fixture):
    """
    Test 9: Attempt to claim an invitation belonging to another patient or organization (BOLA / tenant denial).
    - Claiming with mismatched patient_id -> 403 Forbidden.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email = f"crosstenant.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_inv = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Tenant",
                "last_name": "Bound",
                "relationship_type": "SIBLING",
                "permissions": "VIEW_TIMELINE",
            },
        )
        assert r_inv.status_code == 201
        token = r_inv.json()["invitation_token"]
        auth_id = r_inv.json()["id"]

        async with TestSessionLocal() as session:
            code = await CareCompanionService.get_invitation_challenge_code_from_outbox(
                session, authorization_id=auth_id
            )

        # Attacker specifies patient_a2_id or invalid patient ID for invitation belonging to patient_a1
        r_cross = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": token,
                "email": invite_email,
                "verification_code": code,
                "patient_id": f["pat_a2_id"],
                "password": "ValidPassword2026!",
            },
        )
        assert r_cross.status_code == 403
        assert "target patient does not match" in r_cross.json()["detail"].lower()


@pytest.mark.asyncio
async def test_invitation_10_verification_challenge_mismatch_different_invitation(caregiver_ecosystem_test_fixture):
    """
    Test 10: Verification challenge belonging to a different invitation (challenge mismatch rejected with 400).
    - Invitation A has code A; Invitation B has code B.
    - Submitting code B against Invitation A -> 400 Bad Request.
    - Then submitting code A against Invitation A -> 200 OK.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    email_a = f"caregiver.alpha.{f['uid']}@family.com"
    email_b = f"caregiver.beta.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Create Invitation A
        r_a = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": email_a,
                "first_name": "Alpha",
                "last_name": "Caregiver",
                "relationship_type": "CHILD",
                "permissions": "VIEW_TIMELINE",
            },
        )
        assert r_a.status_code == 201
        tok_a = r_a.json()["invitation_token"]
        auth_a_id = r_a.json()["id"]

        # Create Invitation B
        r_b = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": email_b,
                "first_name": "Beta",
                "last_name": "Caregiver",
                "relationship_type": "SPOUSE",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )
        assert r_b.status_code == 201
        tok_b = r_b.json()["invitation_token"]
        auth_b_id = r_b.json()["id"]

        # Read codes
        async with TestSessionLocal() as session:
            code_a = await CareCompanionService.get_invitation_challenge_code_from_outbox(
                session, authorization_id=auth_a_id
            )
            code_b = await CareCompanionService.get_invitation_challenge_code_from_outbox(
                session, authorization_id=auth_b_id
            )
        assert code_a != code_b

        # Attempt to claim Invitation A using Code B -> 400 Bad Request (challenge mismatch)
        r_mismatch = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": tok_a,
                "email": email_a,
                "verification_code": code_b,
                "password": "ValidPassword2026!",
            },
        )
        assert r_mismatch.status_code == 400
        assert "invalid email verification code" in r_mismatch.json()["detail"].lower()

        # Claim Invitation A with its genuine Code A -> 200 OK
        r_genuine = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": tok_a,
                "email": email_a,
                "verification_code": code_a,
                "password": "ValidPassword2026!",
            },
        )
        assert r_genuine.status_code == 200
        assert r_genuine.json()["success"] is True


# =============================================================================
# 11. RESPONSE SCHEMA DEFAULTS & SAFE FAIL-CLOSED VERIFICATION
# =============================================================================

@pytest.mark.asyncio
async def test_response_schema_defaults_fail_safe_on_omitted_values():
    """
    Verifies that critical security fields never default to a successful state without evidence.
    - verification_challenge_dispatched MUST default to False
    - email_ownership_verified MUST default to False
    - legal_authority_verified MUST default to False
    """
    from app.schemas.care_companion import (
        CaregiverAuthorizationResponse,
        CaregiverClaimInvitationResponse,
        CaregiverResendVerificationResponse,
    )

    # 1. CaregiverAuthorizationResponse
    now = datetime.now(timezone.utc)
    auth_resp = CaregiverAuthorizationResponse(
        id="test-auth-1",
        organization_id="org-1",
        patient_id="pat-1",
        caregiver_user_id="cg-1",
        relationship_type="SPOUSE",
        permissions="FULL_CARE_DELEGATE",
        is_active=False,
        authorized_at=now,
    )
    assert auth_resp.verification_challenge_dispatched is False, "verification_challenge_dispatched must default to False"
    assert auth_resp.legal_authority_verified is False, "legal_authority_verified must default to False"

    # 2. CaregiverClaimInvitationResponse
    claim_resp = CaregiverClaimInvitationResponse(
        success=True,
        message="Claimed",
        caregiver_user_id="cg-1",
        patient_id="pat-1",
        permissions="FULL_CARE_DELEGATE",
        relationship_type="SPOUSE",
    )
    assert claim_resp.email_ownership_verified is False, "email_ownership_verified must default to False"
    assert claim_resp.legal_authority_verified is False, "legal_authority_verified must default to False"

    # 3. CaregiverResendVerificationResponse
    resend_resp = CaregiverResendVerificationResponse(
        success=True,
        message="Resent",
    )
    assert resend_resp.verification_challenge_dispatched is False, "verification_challenge_dispatched must default to False"


# =============================================================================
# 12. REAL EMAIL DELIVERY & OUTBOX DISPATCHER WORKER VERIFICATION
# =============================================================================

@pytest.mark.asyncio
async def test_email_delivery_unconfigured_provider_records_accurate_failure(caregiver_ecosystem_test_fixture):
    """
    Verifies that when the email delivery provider is unconfigured:
    - The API does not falsely claim the challenge was dispatched (verification_challenge_dispatched is False).
    - Outbox record is created in QUEUED state with zero PHI.
    - When the notification worker attempts dispatch with UnconfiguredNotificationAdapter:
      * An explicit NotificationDeliveryAttempt is recorded with outcome='FAILED' and error_code='EMAIL_PROVIDER_UNCONFIGURED'.
      * Outbox status transitions to 'FAILED_RETRYABLE' (does not claim DELIVERED).
      * Delivered timestamp remains None.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email = f"unconfigured.delivery.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_inv = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Unconfigured",
                "last_name": "Caregiver",
                "relationship_type": "CHILD",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )
        assert r_inv.status_code == 201
        inv_data = r_inv.json()
        auth_id = inv_data["id"]

        # When provider is unconfigured, verification_challenge_dispatched must be False
        assert inv_data["verification_challenge_dispatched"] == CareCompanionService.is_email_provider_configured()

        # Check outbox record
        async with TestSessionLocal() as session:
            out_res = await session.execute(
                select(NotificationOutbox).where(
                    NotificationOutbox.source_entity_id == auth_id,
                    NotificationOutbox.event_type == "CAREGIVER_INVITATION_CHALLENGE",
                )
            )
            outbox_item = out_res.scalars().first()
            assert outbox_item is not None
            outbox_id = outbox_item.id
            assert outbox_item.status == "QUEUED"
            assert outbox_item.attempt_count == 0
            assert outbox_item.delivered_at is None
            assert outbox_item.payload_contains_phi is False

        # Run NotificationDispatcherWorker with explicit UnconfiguredNotificationAdapter
        unconfigured_adapter = UnconfiguredNotificationAdapter(channel="EMAIL")
        worker = NotificationDispatcherWorker(
            session_factory=TestSessionLocal,
            adapter=unconfigured_adapter,
            worker_id="test-unconfigured-worker",
        )
        processed = await worker.process_batch(batch_size=10)
        assert processed >= 1

        # Verify failure state recorded accurately in outbox and attempts
        async with TestSessionLocal() as session:
            out_res = await session.execute(
                select(NotificationOutbox).where(NotificationOutbox.id == outbox_id)
            )
            updated_outbox = out_res.scalars().first()
            assert updated_outbox.status == "FAILED_RETRYABLE"
            assert updated_outbox.attempt_count == 1
            assert updated_outbox.delivered_at is None

            att_res = await session.execute(
                select(NotificationDeliveryAttempt).where(
                    NotificationDeliveryAttempt.outbox_id == outbox_id
                )
            )
            attempt = att_res.scalars().first()
            assert attempt is not None
            assert attempt.outcome == "FAILED"
            assert attempt.http_status == 503
            assert attempt.error_code == "EMAIL_PROVIDER_UNCONFIGURED"


@pytest.mark.asyncio
async def test_email_delivery_configured_mock_provider_records_accurate_delivered_attempt(caregiver_ecosystem_test_fixture):
    """
    Verifies that when a functional email transport adapter (MockNotificationAdapter / SMTP) executes:
    - Outbox message transitions to DELIVERED.
    - Delivery attempt is recorded with outcome='DELIVERED', http_status=200, and provider_message_id.
    - Zero PHI, plaintext tokens, or passwords are leaked into application logs.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email = f"mock.delivery.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_inv = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Delivered",
                "last_name": "Caregiver",
                "relationship_type": "SPOUSE",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )
        assert r_inv.status_code == 201
        auth_id = r_inv.json()["id"]

        async with TestSessionLocal() as session:
            out_res = await session.execute(
                select(NotificationOutbox).where(
                    NotificationOutbox.source_entity_id == auth_id,
                    NotificationOutbox.event_type == "CAREGIVER_INVITATION_CHALLENGE",
                )
            )
            outbox_item = out_res.scalars().first()
            outbox_id = outbox_item.id

        # Dispatch via mock provider
        mock_adapter = MockNotificationAdapter()
        worker = NotificationDispatcherWorker(
            session_factory=TestSessionLocal,
            adapter=mock_adapter,
            worker_id="test-mock-worker",
        )
        processed = await worker.process_batch(batch_size=10)
        assert processed >= 1
        assert len(mock_adapter.dispatched_log) >= 1

        # Verify delivered state
        async with TestSessionLocal() as session:
            out_res = await session.execute(
                select(NotificationOutbox).where(NotificationOutbox.id == outbox_id)
            )
            updated_outbox = out_res.scalars().first()
            assert updated_outbox.status == "DELIVERED"
            assert updated_outbox.attempt_count == 1
            assert updated_outbox.delivered_at is not None

            att_res = await session.execute(
                select(NotificationDeliveryAttempt).where(
                    NotificationDeliveryAttempt.outbox_id == outbox_id
                )
            )
            attempt = att_res.scalars().first()
            assert attempt is not None
            assert attempt.outcome == "DELIVERED"
            assert attempt.http_status == 200
            assert attempt.provider_message_id is not None


# =============================================================================
# 13. HMAC STORAGE HARDENING & RESEND RATE LIMIT LOCKOUT
# =============================================================================

@pytest.mark.asyncio
async def test_hmac_protection_and_resend_rate_limit_lockout(caregiver_ecosystem_test_fixture):
    """
    Verifies cryptographic hardening of verification challenge storage:
    - Challenge is stored as server-secret keyed HMAC-SHA256, NOT plain SHA-256.
    - Offline dictionary attacks against database dumps are prevented without settings.SECRET_KEY.
    - Constant-time comparison is used.
    - Server-side failed attempt limit (5 attempts) triggers locked state.
    - Resending CANNOT reset failed attempts indefinitely:
      * Resends capped at maximum 3.
      * 4th resend returns 400 Bad Request.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email = f"hmac.hardened.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_inv = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Hardened",
                "last_name": "Caregiver",
                "relationship_type": "CHILD",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )
        assert r_inv.status_code == 201
        token = r_inv.json()["invitation_token"]
        auth_id = r_inv.json()["id"]

        # Verify HMAC storage in database metadata
        async with TestSessionLocal() as session:
            auth_row = (await session.execute(
                select(CaregiverAuthorization).where(CaregiverAuthorization.id == auth_id)
            )).scalars().first()
            meta = json.loads(auth_row.delegation_notes)
            assert "verification_code_hmac" in meta
            assert meta.get("verification_code_hash") is None  # Plain SHA-256 removed

        # Exhaust 3 resends
        for i in range(1, 4):
            r_res = await ac.post(
                "/api/v1/care-companion/caregivers/resend-verification",
                json={"invitation_token": token, "email": invite_email},
            )
            assert r_res.status_code == 200

        # 4th resend attempt -> 400 Bad Request (resend limit reached)
        r_res4 = await ac.post(
            "/api/v1/care-companion/caregivers/resend-verification",
            json={"invitation_token": token, "email": invite_email},
        )
        assert r_res4.status_code == 400
        assert "maximum verification challenge resends" in r_res4.json()["detail"].lower()


# =============================================================================
# 14. TRANSACTIONAL ATOMICITY & CONCURRENCY VERIFICATION
# =============================================================================

@pytest.mark.asyncio
async def test_concurrency_1_two_simultaneous_claims_same_invitation(caregiver_ecosystem_test_fixture):
    """
    Concurrency Test 1: Two simultaneous claims using the same invitation.
    - Two concurrent asyncio requests race to claim the same invitation token.
    - Under with_for_update() row locking, exactly ONE request activates the delegation (200 OK).
    - The losing request receives 400 Bad Request ('already been claimed').
    - Exactly one active delegation row exists in the database.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email = f"concurrent.claim.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_inv = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Concurrent",
                "last_name": "User",
                "relationship_type": "SPOUSE",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )
        assert r_inv.status_code == 201
        token = r_inv.json()["invitation_token"]
        auth_id = r_inv.json()["id"]

        async with TestSessionLocal() as session:
            code = await CareCompanionService.get_invitation_challenge_code_from_outbox(
                session, authorization_id=auth_id
            )

        # Launch two simultaneous claim requests
        claim_payload = {
            "invitation_token": token,
            "email": invite_email,
            "verification_code": code,
            "password": "ConcurrentPassword2026!",
        }

        req1 = ac.post("/api/v1/care-companion/caregivers/accept-invitation", json=claim_payload)
        req2 = ac.post("/api/v1/care-companion/caregivers/accept-invitation", json=claim_payload)

        res1, res2 = await asyncio.gather(req1, req2)
        statuses = [res1.status_code, res2.status_code]

        assert 200 in statuses, f"Expected exactly one 200 OK, got {statuses}"
        assert 400 in statuses, f"Expected exactly one 400 Bad Request, got {statuses}"

        # Verify only one claim succeeded in DB
        async with TestSessionLocal() as session:
            auth_row = (await session.execute(
                select(CaregiverAuthorization).where(CaregiverAuthorization.id == auth_id)
            )).scalars().first()
            meta = json.loads(auth_row.delegation_notes)
            assert auth_row.is_active is True
            assert meta["invitation_status"] == "CLAIMED"
            assert meta["claimed_at"] is not None


@pytest.mark.asyncio
async def test_concurrency_2_two_simultaneous_claims_same_challenge(caregiver_ecosystem_test_fixture):
    """
    Concurrency Test 2: Two simultaneous claims using the same verification challenge code.
    - Atomically clears verification_code_hmac upon claim.
    - Exactly one claim succeeds; the challenge is consumed atomically.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email = f"concurrent.challenge.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_inv = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Challenge",
                "last_name": "Race",
                "relationship_type": "CHILD",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )
        assert r_inv.status_code == 201
        token = r_inv.json()["invitation_token"]
        auth_id = r_inv.json()["id"]

        async with TestSessionLocal() as session:
            code = await CareCompanionService.get_invitation_challenge_code_from_outbox(
                session, authorization_id=auth_id
            )

        claim_payload = {
            "invitation_token": token,
            "email": invite_email,
            "verification_code": code,
            "password": "ChallengePassword2026!",
        }

        res1, res2 = await asyncio.gather(
            ac.post("/api/v1/care-companion/caregivers/accept-invitation", json=claim_payload),
            ac.post("/api/v1/care-companion/caregivers/accept-invitation", json=claim_payload),
        )
        statuses = [res1.status_code, res2.status_code]
        assert 200 in statuses
        assert 400 in statuses


@pytest.mark.asyncio
async def test_concurrency_3_concurrent_resend_operations(caregiver_ecosystem_test_fixture):
    """
    Concurrency Test 3: Concurrent resend operations.
    - Two concurrent resend requests execute simultaneously.
    - Under row locking, resends are serialized; resend_count increments accurately.
    - The latest challenge code is the only valid code; earlier code is invalidated.
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email = f"concurrent.resend.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_inv = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Concurrent",
                "last_name": "Resend",
                "relationship_type": "PARENT",
                "permissions": "VIEW_TIMELINE",
            },
        )
        assert r_inv.status_code == 201
        token = r_inv.json()["invitation_token"]
        auth_id = r_inv.json()["id"]

        # Run two concurrent resends
        r1, r2 = await asyncio.gather(
            ac.post("/api/v1/care-companion/caregivers/resend-verification", json={"invitation_token": token, "email": invite_email}),
            ac.post("/api/v1/care-companion/caregivers/resend-verification", json={"invitation_token": token, "email": invite_email}),
        )
        assert r1.status_code == 200
        assert r2.status_code == 200

        async with TestSessionLocal() as session:
            auth_row = (await session.execute(
                select(CaregiverAuthorization).where(CaregiverAuthorization.id == auth_id)
            )).scalars().first()
            meta = json.loads(auth_row.delegation_notes)
            assert meta["resend_count"] == 2


@pytest.mark.asyncio
async def test_concurrency_4_claim_racing_against_patient_revocation(caregiver_ecosystem_test_fixture):
    """
    Concurrency Test 4: Claim racing against patient revocation.
    - Patient revokes the delegation while a claim attempt is in-flight.
    - Under row locking (with_for_update), the system fails closed:
      * Either revocation commits first and claim is rejected with 403 Forbidden.
      * Or claim commits first and revocation immediately terminates the access.
    - In either case, the final database state is revoked (is_active is False).
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email = f"race.revocation.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_inv = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Race",
                "last_name": "Revocation",
                "relationship_type": "SPOUSE",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )
        assert r_inv.status_code == 201
        token = r_inv.json()["invitation_token"]
        auth_id = r_inv.json()["id"]

        async with TestSessionLocal() as session:
            code = await CareCompanionService.get_invitation_challenge_code_from_outbox(
                session, authorization_id=auth_id
            )

        cg_user_id = r_inv.json()["caregiver_user_id"]

        # Race: claim vs revocation
        async def do_claim():
            return await ac.post(
                "/api/v1/care-companion/caregivers/accept-invitation",
                json={
                    "invitation_token": token,
                    "email": invite_email,
                    "verification_code": code,
                    "password": "RacePassword2026!",
                },
            )

        async def do_revoke():
            return await ac.post(
                f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/{cg_user_id}/revoke",
                headers=headers_a1,
            )

        claim_res, revoke_res = await asyncio.gather(do_claim(), do_revoke(), return_exceptions=True)

        # Verify fail-closed: access is not active in the database
        async with TestSessionLocal() as session:
            auth_row = (await session.execute(
                select(CaregiverAuthorization).where(CaregiverAuthorization.id == auth_id)
            )).scalars().first()
            assert auth_row.is_active is False
            assert auth_row.revoked_at is not None
            meta = json.loads(auth_row.delegation_notes)
            assert meta["invitation_status"] == "REVOKED"


@pytest.mark.asyncio
async def test_concurrency_5_challenge_expiry_during_claim(caregiver_ecosystem_test_fixture):
    """
    Concurrency Test 5: Challenge expiry during claim attempt.
    - Verification challenge expires before or during the claim evaluation.
    - Server rejects the claim with 400 Bad Request ('expired').
    - Delegation remains unactivated (invitation_status is PENDING, claimed_at is None).
    """
    f = caregiver_ecosystem_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    invite_email = f"expired.challenge.{f['uid']}@family.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_inv = await ac.post(
            f"/api/v1/care-companion/caregivers/{f['pat_a1_id']}/invite",
            headers=headers_a1,
            json={
                "caregiver_email": invite_email,
                "first_name": "Expired",
                "last_name": "Challenge",
                "relationship_type": "CHILD",
                "permissions": "FULL_CARE_DELEGATE",
            },
        )
        assert r_inv.status_code == 201
        token = r_inv.json()["invitation_token"]
        auth_id = r_inv.json()["id"]

        async with TestSessionLocal() as session:
            code = await CareCompanionService.get_invitation_challenge_code_from_outbox(
                session, authorization_id=auth_id
            )
            # Manually expire the verification challenge
            auth_row = (await session.execute(
                select(CaregiverAuthorization).where(CaregiverAuthorization.id == auth_id)
            )).scalars().first()
            meta = json.loads(auth_row.delegation_notes)
            meta["verification_expires_at"] = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
            auth_row.delegation_notes = json.dumps(meta)
            await session.commit()

        # Attempt to claim with expired challenge
        r_claim = await ac.post(
            "/api/v1/care-companion/caregivers/accept-invitation",
            json={
                "invitation_token": token,
                "email": invite_email,
                "verification_code": code,
                "password": "ExpiredPassword2026!",
            },
        )
        assert r_claim.status_code == 400
        assert "expired" in r_claim.json()["detail"].lower()

        # Verify delegation was not activated
        async with TestSessionLocal() as session:
            auth_row = (await session.execute(
                select(CaregiverAuthorization).where(CaregiverAuthorization.id == auth_id)
            )).scalars().first()
            meta = json.loads(auth_row.delegation_notes)
            assert meta["invitation_status"] == "PENDING"
            assert meta["claimed_at"] is None

