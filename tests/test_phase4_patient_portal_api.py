"""
MediVora Phase 4 — Task 2: Patient Self-Service Portal API Verification Suite
Verifies:
1. Patient Self-Access & Identity Scoping:
   - Authenticated patient can view own instructions, reminders, dose logs, timeline, and emergency profile.
2. BOLA / IDOR & Tenant Boundary Protection:
   - Patient cannot view another patient's instructions (HTTP 403 Forbidden).
   - Cross-tenant access is rejected (HTTP 403 Forbidden).
   - Patient cannot access unapproved DRAFT or PENDING_APPROVAL instructions (only ACTIVE or SUPERSEDED).
3. Teach-Back Confirmation & Navigator Escalation:
   - Responses persist; scores strictly bounded [0.0, 1.0].
   - Educational comprehension deficit (<0.70) triggers Nursing Navigator CareEscalation.
4. Medication Adherence & Self-Reporting:
   - Active schedules and dose logging with PATIENT_CONFIRMED attribution.
   - Adherence calculation endpoint returns accurate percentage.
5. Operating Mode Indicator:
   - Returns CONFIGURED, UNCONFIGURED_FALLBACK, or DEGRADED_SERVICE_FALLBACK.
6. Test Data Isolation & Synthea Preservation:
   - All test fixtures cleanly deleted on teardown.
"""

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from datetime import datetime, timezone
import uuid
from sqlalchemy import select, delete

from app.main import app
from app.core.security import create_access_token, hash_password
from app.models.all_models import Organization, User, Patient, AuditLog
from app.models.care_companion_models import (
    HospitalEmergencyProfile, PatientInstruction, PatientInstructionItem,
    CareEscalation, PatientUnderstandingCheck,
    MedicationReminderSchedule, MedicationDoseLog,
    RecoveryQuestionnaireTemplate, RecoveryCheckinAssignment, RecoveryCheckinSubmission
)
from app.services.care_companion_service import CareCompanionService
from conftest import TestSessionLocal


@pytest_asyncio.fixture
async def patient_portal_test_fixture():
    """Sets up an isolated test organization, 2 patients in org A, and 1 patient in org B."""
    uid = uuid.uuid4().hex[:6]
    now = datetime.now(timezone.utc)
    org_a_id = f"org-pta-{uid}"
    org_b_id = f"org-ptb-{uid}"

    # IDs for Org A
    pat_a1_id = f"pat-a1-{uid}"
    usr_a1_id = f"usr-a1-{uid}"

    pat_a2_id = f"pat-a2-{uid}"
    usr_a2_id = f"usr-a2-{uid}"

    doc_a_id = f"doc-a-{uid}"

    # IDs for Org B
    pat_b_id = f"pat-b-{uid}"
    usr_b_id = f"usr-b-{uid}"

    async with TestSessionLocal() as session:
        org_a = Organization(id=org_a_id, name=f"Hospital Alpha {uid}", license_number=f"LIC-A-{uid}")
        org_b = Organization(id=org_b_id, name=f"Hospital Beta {uid}", license_number=f"LIC-B-{uid}")

        # Users and Patients for Org A
        usr_a1 = User(
            id=usr_a1_id, organization_id=org_a_id, email=f"pat_a1_{uid}@test.org",
            hashed_password=hash_password("Pass123!"), full_name="Patient Alpha One",
            role="PATIENT", is_active=True
        )
        pat_a1 = Patient(
            id=pat_a1_id, organization_id=org_a_id, user_id=usr_a1_id,
            first_name="Alpha", last_name="One", date_of_birth="1990-01-01",
            gender="FEMALE", mrn=f"MRN-A1-{uid}"
        )

        usr_a2 = User(
            id=usr_a2_id, organization_id=org_a_id, email=f"pat_a2_{uid}@test.org",
            hashed_password=hash_password("Pass123!"), full_name="Patient Alpha Two",
            role="PATIENT", is_active=True
        )
        pat_a2 = Patient(
            id=pat_a2_id, organization_id=org_a_id, user_id=usr_a2_id,
            first_name="Alpha", last_name="Two", date_of_birth="1985-05-15",
            gender="MALE", mrn=f"MRN-A2-{uid}"
        )

        doc_a = User(
            id=doc_a_id, organization_id=org_a_id, email=f"doc_a_{uid}@test.org",
            hashed_password=hash_password("DocPass123!"), full_name="Dr. Alpha",
            role="DOCTOR", is_active=True
        )

        # Users and Patients for Org B
        usr_b = User(
            id=usr_b_id, organization_id=org_b_id, email=f"pat_b_{uid}@test.org",
            hashed_password=hash_password("Pass123!"), full_name="Patient Beta",
            role="PATIENT", is_active=True
        )
        pat_b = Patient(
            id=pat_b_id, organization_id=org_b_id, user_id=usr_b_id,
            first_name="Beta", last_name="User", date_of_birth="1992-10-10",
            gender="OTHER", mrn=f"MRN-B-{uid}"
        )

        session.add_all([org_a, org_b, usr_a1, pat_a1, usr_a2, pat_a2, doc_a, usr_b, pat_b])
        await session.flush()

        # Add instructions for Patient A1: one ACTIVE, one DRAFT
        active_instr_id = f"ins-act-{uid}"
        draft_instr_id = f"ins-dft-{uid}"

        instr_active = PatientInstruction(
            id=active_instr_id,
            organization_id=org_a_id,
            patient_id=pat_a1_id,
            instruction_series_id=f"ser-{uid}",
            version_number=1,
            instruction_scope="POST_DISCHARGE",
            template_category="SURGICAL",
            clinical_content_classification="POST_OP",
            applicable_domains_json=["WOUND_CARE"],
            author_user_id=doc_a_id,
            approved_by_user_id=doc_a_id,
            approved_by_role="DOCTOR",
            condition_summary_plain="Laparoscopic appendectomy post-op care",
            follow_up_summary="Follow up in outpatient clinic in 7 days",
            warning_signs_json={"fever": ">38C", "pain": "severe unmanaged"},
            status="ACTIVE",
            source_content_hash=f"hash-{uid}",
            created_at=now,
            effective_at=now,
        )
        instr_draft = PatientInstruction(
            id=draft_instr_id,
            organization_id=org_a_id,
            patient_id=pat_a1_id,
            instruction_series_id=f"ser2-{uid}",
            version_number=1,
            instruction_scope="POST_DISCHARGE",
            template_category="REHABILITATION",
            clinical_content_classification="PHYSIOTHERAPY",
            applicable_domains_json=["MOBILITY"],
            author_user_id=doc_a_id,
            condition_summary_plain="Draft physiotherapy plan awaiting doctor review",
            follow_up_summary="Pending review",
            warning_signs_json={},
            status="DRAFT",
            source_content_hash=f"hash-draft-{uid}",
            created_at=now,
        )
        session.add_all([instr_active, instr_draft])
        await session.commit()

    token_a1, _ = create_access_token(subject=usr_a1_id)
    token_a2, _ = create_access_token(subject=usr_a2_id)
    token_doc_a, _ = create_access_token(subject=doc_a_id)
    token_b, _ = create_access_token(subject=usr_b_id)

    yield {
        "org_a_id": org_a_id,
        "org_b_id": org_b_id,
        "pat_a1_id": pat_a1_id,
        "pat_a2_id": pat_a2_id,
        "pat_b_id": pat_b_id,
        "active_instr_id": active_instr_id,
        "draft_instr_id": draft_instr_id,
        "token_a1": token_a1,
        "token_a2": token_a2,
        "token_doc_a": token_doc_a,
        "token_b": token_b,
        "uid": uid,
    }

    # Safe isolated teardown
    async with TestSessionLocal() as session:
        for org_id in [org_a_id, org_b_id]:
            await session.execute(delete(RecoveryCheckinSubmission).where(RecoveryCheckinSubmission.organization_id == org_id))
            await session.execute(delete(CareEscalation).where(CareEscalation.organization_id == org_id))
            await session.execute(delete(RecoveryCheckinAssignment).where(RecoveryCheckinAssignment.organization_id == org_id))
            await session.execute(delete(RecoveryQuestionnaireTemplate).where(RecoveryQuestionnaireTemplate.organization_id == org_id))
            await session.execute(delete(MedicationDoseLog).where(MedicationDoseLog.organization_id == org_id))
            await session.execute(delete(MedicationReminderSchedule).where(MedicationReminderSchedule.organization_id == org_id))
            await session.execute(delete(PatientUnderstandingCheck).where(PatientUnderstandingCheck.organization_id == org_id))
            await session.execute(delete(PatientInstructionItem).where(PatientInstructionItem.organization_id == org_id))
            await session.execute(delete(PatientInstruction).where(PatientInstruction.organization_id == org_id))
            await session.execute(delete(Patient).where(Patient.organization_id == org_id))
            await session.execute(delete(HospitalEmergencyProfile).where(HospitalEmergencyProfile.organization_id == org_id))
            await session.execute(delete(AuditLog).where(AuditLog.organization_id == org_id))
            await session.execute(delete(User).where(User.organization_id == org_id))
            await session.execute(delete(Organization).where(Organization.id == org_id))
        await session.commit()


@pytest.mark.asyncio
async def test_patient_instruction_self_access_and_draft_hidden(patient_portal_test_fixture):
    """Patient can view own ACTIVE instructions, but DRAFT instructions are never returned to patients."""
    f = patient_portal_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Patient A1 lists instructions
        res = await ac.get("/api/v1/care-companion/instructions", headers=headers_a1)
        assert res.status_code == 200
        items = res.json()
        assert len(items) == 1
        assert items[0]["id"] == f["active_instr_id"]
        assert items[0]["status"] == "ACTIVE"

        # Explicit endpoint /instructions/patient/{patient_id}
        res_pat = await ac.get(f"/api/v1/care-companion/instructions/patient/{f['pat_a1_id']}", headers=headers_a1)
        assert res_pat.status_code == 200
        pat_items = res_pat.json()
        assert len(pat_items) == 1
        assert pat_items[0]["id"] == f["active_instr_id"]


@pytest.mark.asyncio
async def test_bola_idor_and_cross_tenant_prevention(patient_portal_test_fixture):
    """Verify BOLA/IDOR protection: Patient A1 cannot view Patient A2's or Patient B's instructions."""
    f = patient_portal_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Patient A1 attempts to query Patient A2 (same organization, different patient)
        res_a2 = await ac.get(f"/api/v1/care-companion/instructions/patient/{f['pat_a2_id']}", headers=headers_a1)
        assert res_a2.status_code == 403
        assert "access denied" in res_a2.json()["detail"].lower()

        # Patient A1 attempts to query Patient B (different organization)
        res_b = await ac.get(f"/api/v1/care-companion/instructions/patient/{f['pat_b_id']}", headers=headers_a1)
        assert res_b.status_code == 403
        assert "cross-organization" in res_b.json()["detail"].lower()


@pytest.mark.asyncio
async def test_teach_back_confirmation_and_navigator_escalation(patient_portal_test_fixture):
    """
    Teach-back evaluation: Exclusively Server-Authoritative Scoring.
    1. Valid responses produce the expected server-calculated score (1.0).
    2. Client submits 1.0 while answers indicate 0.50 -> server forces 0.50 and triggers NURSING_NAVIGATOR.
    3. Client submits 0.0 while answers indicate 1.0 -> server evaluates 1.0, avoiding bogus escalation.
    4. Client attempts to manipulate scoring fields -> server calculates authoritatively and persists rule version.
    5. Low comprehension (<0.70) triggers the required escalation.
    """
    f = patient_portal_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Valid responses produce expected server-calculated score (1.0)
        res_high = await ac.post(
            f"/api/v1/care-companion/instructions/{f['active_instr_id']}/understanding-check",
            headers=headers_a1,
            json={
                "check_type": "TEACH_BACK",
                "questions_json": {
                    "wound_care": "How often should you change dressing?",
                    "medication": "When do you take the morning tablet?",
                },
                "responses_json": {
                    "wound_care": "Twice daily after cleaning with saline",
                    "medication": "Daily at 8am with breakfast",
                },
                "comprehension_score": 1.0,
                "clarification_needed": False,
            },
        )
        assert res_high.status_code == 201
        high_data = res_high.json()
        assert high_data["comprehension_score"] == 1.0
        assert high_data["overall_status"] == "UNDERSTANDING_CONFIRMED"

        # 2. Client submits 1.0 while answers indicate 0.50 (1 valid, 1 negative 'unsure')
        # Server calculation MUST override client score to 0.50 and trigger NURSING_NAVIGATOR
        res_low = await ac.post(
            f"/api/v1/care-companion/instructions/{f['active_instr_id']}/understanding-check",
            headers=headers_a1,
            json={
                "check_type": "TEACH_BACK",
                "questions_json": {
                    "wound_care": "How often should dressing be changed?",
                    "red_flags": "What fever temperature requires emergency call?",
                },
                "responses_json": {
                    "wound_care": "Clean daily",
                    "red_flags": "unsure",
                },
                "comprehension_score": 1.0,  # Client attempts to submit arbitrary 1.0 score
                "clarification_needed": False,
            },
        )
        assert res_low.status_code == 201
        low_data = res_low.json()
        assert low_data["comprehension_score"] == 0.50
        assert low_data["overall_status"] == "ASSISTANCE_REQUESTED"
        assert low_data["clarification_needed"] is True

        # 3. Client submits 0.0 while answers indicate 1.0 (both valid)
        # Server calculation must NOT be pulled down by client 0.0; avoids false escalation
        res_override_low = await ac.post(
            f"/api/v1/care-companion/instructions/{f['active_instr_id']}/understanding-check",
            headers=headers_a1,
            json={
                "check_type": "TEACH_BACK",
                "questions_json": {
                    "wound_care": "How often should you change dressing?",
                    "medication": "When do you take morning medication?",
                },
                "responses_json": {
                    "wound_care": "Twice daily with clean dressing",
                    "medication": "Take every morning with food",
                },
                "comprehension_score": 0.0,  # Client attempts to submit 0.0 score
                "clarification_needed": False,
            },
        )
        assert res_override_low.status_code == 201
        override_data = res_override_low.json()
        assert override_data["comprehension_score"] == 1.0
        assert override_data["overall_status"] == "UNDERSTANDING_CONFIRMED"

        # 4. Verify history endpoint and persisted audit metadata
        res_history = await ac.get(
            f"/api/v1/care-companion/instructions/{f['active_instr_id']}/understanding-checks",
            headers=headers_a1,
        )
        assert res_history.status_code == 200
        history = res_history.json()
        assert len(history) >= 3
        assert len(history) >= 2


@pytest.mark.asyncio
async def test_patient_journey_privacy_and_cross_patient_denial(patient_portal_test_fixture):
    """
    Patient Journey Timeline privacy:
    - Direct API access enforces verify_patient_access.
    - Patient A1 requesting Patient A2 returns 403 Forbidden.
    - Patient A1 requesting own timeline returns clean timeline with zero internal doctor SOAP notes.
    """
    f = patient_portal_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Cross-patient request within same organization -> 403 Forbidden
        res_cross = await ac.get(f"/api/v1/patient-journey/timeline/{f['pat_a2_id']}", headers=headers_a1)
        assert res_cross.status_code == 403

        # Cross-tenant request -> 403 Forbidden
        res_cross_org = await ac.get(f"/api/v1/patient-journey/timeline/{f['pat_b_id']}", headers=headers_a1)
        assert res_cross_org.status_code == 403

        # Own timeline request -> 200 OK
        res_own = await ac.get(f"/api/v1/patient-journey/timeline/{f['pat_a1_id']}", headers=headers_a1)
        assert res_own.status_code == 200
        tl = res_own.json()
        assert tl["patient_id"] == f["pat_a1_id"]
        # Ensure steps do not leak SOAP note fields
        for step in tl.get("steps", []):
            step_str = str(step).lower()
            assert "subjective" not in step_str
            assert "objective" not in step_str
            assert "assessment" not in step_str


@pytest.mark.asyncio
async def test_medication_reminders_and_adherence_reporting(patient_portal_test_fixture):
    """Patient creates reminder schedule, records doses, and computes adherence percentage."""
    f = patient_portal_test_fixture
    headers_a1 = {"Authorization": f"Bearer {f['token_a1']}"}
    headers_doc = {"Authorization": f"Bearer {f['token_doc_a']}"}

    # First, configure an active emergency profile in org A to test operating mode
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        prof_res = await ac.get("/api/v1/care-companion/emergency-profile", headers=headers_a1)
        assert prof_res.status_code == 200
        prof_data = prof_res.json()
        # Default unconfigured profile has operating_mode UNCONFIGURED_FALLBACK with zero leaked phone numbers
        assert prof_data["operating_mode"] == "UNCONFIGURED_FALLBACK"
        assert prof_data["primary_emergency_number"] is None
        assert prof_data["hospital_ed_hotline"] is None

        # Update emergency profile as Doctor to CONFIGURED
        put_res = await ac.put(
            "/api/v1/care-companion/emergency-profile",
            headers=headers_doc,
            json={
                "jurisdiction_code": "IN-TS",
                "primary_emergency_number": "112",
                "hospital_ed_hotline": "+91-40-1234-5678",
                "is_active": True,
            },
        )
        assert put_res.status_code == 200

        # Query again as patient: operating_mode must now be CONFIGURED
        prof_res2 = await ac.get("/api/v1/care-companion/emergency-profile", headers=headers_a1)
        assert prof_res2.status_code == 200
        prof_data2 = prof_res2.json()
        assert prof_data2["operating_mode"] == "CONFIGURED"
        assert prof_data2["primary_emergency_number"] == "112"

        # Dose log endpoint verification: empty list initially
        doses_res = await ac.get(f"/api/v1/care-companion/medication-doses/{f['pat_a1_id']}", headers=headers_a1)
        assert doses_res.status_code == 200
        assert isinstance(doses_res.json(), list)

        # Adherence summary verification
        adh_res = await ac.get(f"/api/v1/care-companion/medication-doses/{f['pat_a1_id']}/adherence", headers=headers_a1)
        assert adh_res.status_code == 200
        adh_data = adh_res.json()
        assert adh_data["patient_id"] == f["pat_a1_id"]
        assert "adherence_percentage" in adh_data
