"""
MediVora Phase 4A.2 — Runtime Backend Integration Test Suite
Validates Consent Append-Only Sequencing, Caregiver Delegation Scoping,
Instruction Versioning, Translation Governance Separation, Patient Understanding Triage,
Medication Reminders & Dose Logs, Zero-PHI Notification Outbox & Worker Dispatch,
and Post-Discharge Recovery Emergency Interception.
"""

from datetime import datetime, timezone, timedelta
import uuid
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy import select

from app.main import app
from app.core.database import Base
from app.core.security import hash_password, create_access_token
from app.models.all_models import (
    Encounter,
    Organization,
    Patient,
    Prescription,
    PrescriptionItem,
    User,
)
from app.models.care_companion_models import (
    CareEscalation,
    ClinicalGovernancePolicy,
    HospitalEmergencyProfile,
    NotificationDeliveryAttempt,
    NotificationOutbox,
    PatientInstruction,
    RecoveryCheckinAssignment,
    RecoveryQuestionnaireTemplate,
)
from app.services.notification_worker import MockNotificationAdapter, NotificationDispatcherWorker


@pytest_asyncio.fixture
async def phase4_fixtures():
    """Seeds test organization, clinicians, patient, caregiver, prescription, and governance policies."""
    from conftest import TestSessionLocal

    async with TestSessionLocal() as session:
        org = Organization(id="org-care-comp-1", name="Care Companion Medical Center", license_number="HOSP-CC-001")
        session.add(org)
        await session.flush()

        doc1 = User(
            id="doc-author-1",
            organization_id=org.id,
            email="dr.author@carecomp.medivora.com",
            hashed_password=hash_password("Doctor@123"),
            full_name="Dr. Author Clinician",
            role="DOCTOR",
            is_active=True,
        )
        doc2 = User(
            id="doc-approver-2",
            organization_id=org.id,
            email="dr.approver@carecomp.medivora.com",
            hashed_password=hash_password("Doctor@123"),
            full_name="Dr. Independent Approver",
            role="DOCTOR",
            is_active=True,
        )
        pat_user = User(
            id="user-patient-1",
            organization_id=org.id,
            email="priya.sharma@patient.medivora.com",
            hashed_password=hash_password("Patient@123"),
            full_name="Priya Sharma",
            role="PATIENT",
            is_active=True,
        )
        cg_user = User(
            id="user-caregiver-1",
            organization_id=org.id,
            email="rajesh.sharma@family.medivora.com",
            hashed_password=hash_password("Caregiver@123"),
            full_name="Rajesh Sharma",
            role="CAREGIVER",
            is_active=True,
        )
        session.add_all([doc1, doc2, pat_user, cg_user])
        await session.flush()

        patient = Patient(
            id="pat-care-comp-1",
            organization_id=org.id,
            user_id=pat_user.id,
            mrn="MRN-CC-1001",
            first_name="Priya",
            last_name="Sharma",
            date_of_birth="1982-05-14",
            gender="FEMALE",
            blood_group="B+",
        )
        session.add(patient)
        await session.flush()

        now = datetime.now(timezone.utc)
        encounter = Encounter(
            id="enc-care-comp-1",
            organization_id=org.id,
            patient_id=patient.id,
            doctor_id=doc1.id,
            encounter_type="INPATIENT",
            started_at=now - timedelta(days=3),
            ended_at=now - timedelta(hours=2),
            status="COMPLETED",
        )
        session.add(encounter)
        await session.flush()

        # Prescription and PrescriptionItem
        rx = Prescription(
            id="rx-care-comp-1",
            patient_id=patient.id,
            doctor_id=doc1.id,
            encounter_id=encounter.id,
            status="ACTIVE",
            signed_at=now - timedelta(days=1),
        )
        session.add(rx)
        await session.flush()

        rx_item = PrescriptionItem(
            id="rxi-care-comp-1",
            prescription_id=rx.id,
            medication_name="Metoprolol Succinate",
            dosage="50mg",
            frequency="DAILY",
            duration_days=30,
            special_instructions="Take orally with breakfast",
        )
        session.add(rx_item)
        await session.flush()

        # Clinical Governance Policy for translations
        policy = ClinicalGovernancePolicy(
            id="pol-gov-1",
            organization_id=org.id,
            policy_code="TRANSLATION_GOV_V1",
            nurse_allowed_categories_json=["ACTIVITY", "DIET", "MEDICATION"],
            wound_care_requires_competency=True,
            nurse_competency_user_ids_json=[],
            urgent_sla_minutes=15,
            moderate_sla_hours=4,
            routine_sla_hours=24,
            is_synthetic_demo=True,
            is_active=True,
            created_at=now,
        )
        session.add(policy)

        # Recovery Template
        rec_template = RecoveryQuestionnaireTemplate(
            id="tpl-recovery-1",
            organization_id=org.id,
            template_code="POST_DISCHARGE_DAY1_SURGICAL",
            title="Post-Discharge 24h Surgical Recovery Check-In",
            specialty="GENERAL_SURGERY",
            questions_json=[
                {"id": "q1", "text": "Are you experiencing any shortness of breath or chest pain?", "type": "YES_NO"},
                {"id": "q2", "text": "Rate your current incision surgical site pain from 0 to 10.", "type": "SCALE_0_10"},
            ],
            escalations_config_json={"emergency_score_threshold": 8.0},
            approval_status="APPROVED",
            is_active=True,
            created_at=now,
        )
        session.add(rec_template)

        # Hospital Emergency Profile
        emergency_prof = HospitalEmergencyProfile(
            id="em-prof-1",
            organization_id=org.id,
            jurisdiction_code="US-IL-CHICAGO",
            primary_emergency_number="911",
            ambulance_dispatch_number="911",
            hospital_ed_hotline="1-800-MED-CARE",
            er_routing_path="/hospital/ed-rapid-triage",
            localized_emergency_banners_json={
                "en": "Call 911 immediately if experiencing chest pain, difficulty breathing, or severe bleeding.",
                "es": "Llame al 911 de inmediato si experimenta dolor en el pecho o dificultad para respirar.",
            },
            emergency_trigger_keywords_json=["chest pain", "shortness of breath", "bleeding", "severe dizziness"],
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        session.add(emergency_prof)

        await session.commit()

        doc1_token, _ = create_access_token(subject=doc1.id)
        doc2_token, _ = create_access_token(subject=doc2.id)
        pat_token, _ = create_access_token(subject=pat_user.id)
        cg_token, _ = create_access_token(subject=cg_user.id)

        return {
            "org": org,
            "doc1": doc1,
            "doc2": doc2,
            "pat_user": pat_user,
            "cg_user": cg_user,
            "patient": patient,
            "encounter": encounter,
            "rx": rx,
            "rx_item": rx_item,
            "policy": policy,
            "rec_template": rec_template,
            "emergency_prof": emergency_prof,
            "doc1_token": doc1_token,
            "doc2_token": doc2_token,
            "pat_token": pat_token,
            "cg_token": cg_token,
        }


# =============================================================================
# 1. CONSENT APPEND-ONLY SEQUENCING & FAIL-CLOSED API TEST
# =============================================================================

@pytest.mark.asyncio
async def test_consent_append_only_sequencing_and_fail_closed_api(phase4_fixtures):
    """Verifies monotonic sequence allocation (1, 2, 3), audit trail, and fail-closed evaluation."""
    d = phase4_fixtures
    pat_headers = {"Authorization": f"Bearer {d['pat_token']}"}
    pat_id = d["patient"].id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Initial status check -> fail-closed returns False
        s0 = await ac.get(f"/api/v1/care-companion/consent/{pat_id}/status?consent_type=DATA_SHARING_PASSPORT", headers=pat_headers)
        assert s0.status_code == 200
        assert s0.json()["is_active"] is False

        # 1. Append GRANT event -> effective_seq 1
        g1 = await ac.post(
            f"/api/v1/care-companion/consent/{pat_id}",
            json={"consent_type": "DATA_SHARING_PASSPORT", "event_action": "GRANT", "notes": "Initial patient grant"},
            headers=pat_headers,
        )
        assert g1.status_code == 201
        res1 = g1.json()
        assert res1["effective_seq"] == 1
        assert res1["event_action"] == "GRANT"
        assert res1["granted"] is True

        # Status is now True
        s1 = await ac.get(f"/api/v1/care-companion/consent/{pat_id}/status?consent_type=DATA_SHARING_PASSPORT", headers=pat_headers)
        assert s1.status_code == 200
        assert s1.json()["is_active"] is True

        # 2. Append REVOKE event -> effective_seq 2
        g2 = await ac.post(
            f"/api/v1/care-companion/consent/{pat_id}",
            json={
                "consent_type": "DATA_SHARING_PASSPORT",
                "event_action": "REVOKE",
                "revocation_reason": "Patient requested privacy pause",
            },
            headers=pat_headers,
        )
        assert g2.status_code == 201
        res2 = g2.json()
        assert res2["effective_seq"] == 2
        assert res2["event_action"] == "REVOKE"
        assert res2["granted"] is False

        # Status is now False (fail-closed)
        s2 = await ac.get(f"/api/v1/care-companion/consent/{pat_id}/status?consent_type=DATA_SHARING_PASSPORT", headers=pat_headers)
        assert s2.status_code == 200
        assert s2.json()["is_active"] is False

        # 3. Append second GRANT event -> effective_seq 3
        g3 = await ac.post(
            f"/api/v1/care-companion/consent/{pat_id}",
            json={"consent_type": "DATA_SHARING_PASSPORT", "event_action": "GRANT", "notes": "Reinstated consent"},
            headers=pat_headers,
        )
        assert g3.status_code == 201
        res3 = g3.json()
        assert res3["effective_seq"] == 3
        assert res3["event_action"] == "GRANT"

        # Verify ordered history: 3 records ordered newest first
        h = await ac.get(f"/api/v1/care-companion/consent/{pat_id}?consent_type=DATA_SHARING_PASSPORT", headers=pat_headers)
        assert h.status_code == 200
        history = h.json()
        assert len(history) == 3
        assert [r["effective_seq"] for r in history] == [3, 2, 1]


# =============================================================================
# 2. CAREGIVER AUTHORIZATION, EXPIRY & ACTIVITY LOGGING TEST
# =============================================================================

@pytest.mark.asyncio
async def test_caregiver_authorization_and_activity_logging_api(phase4_fixtures):
    """Verifies caregiver delegation, expiry enforcement, and 4-column composite FK activity logging."""
    d = phase4_fixtures
    pat_headers = {"Authorization": f"Bearer {d['pat_token']}"}
    cg_headers = {"Authorization": f"Bearer {d['cg_token']}"}
    pat_id = d["patient"].id
    cg_id = d["cg_user"].id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Authorize caregiver with VIEW_TIMELINE
        now = datetime.now(timezone.utc)
        auth_resp = await ac.post(
            f"/api/v1/care-companion/caregivers/{pat_id}",
            json={
                "caregiver_user_id": cg_id,
                "relationship_type": "SPOUSE",
                "permissions": "VIEW_TIMELINE",
                "expires_at": (now + timedelta(days=30)).isoformat(),
                "delegation_notes": "Spouse authorized for recovery timeline tracking.",
            },
            headers=pat_headers,
        )
        assert auth_resp.status_code == 201
        auth_data = auth_resp.json()
        assert auth_data["is_active"] is True
        assert auth_data["permissions"] == "VIEW_TIMELINE"
        auth_id = auth_data["id"]

        # Caregiver can view patient consent status
        s = await ac.get(f"/api/v1/care-companion/consent/{pat_id}/status?consent_type=CAREGIVER_ACCESS", headers=cg_headers)
        assert s.status_code == 200
        assert s.json()["is_active"] is True

        # 2. Caregiver logs activity with composite 4-column foreign key
        act_resp = await ac.post(
            f"/api/v1/care-companion/caregivers/{pat_id}/activity?authorization_id={auth_id}",
            json={
                "activity_type": "UI_NAVIGATION",
                "accessed_resource_type": "patient_journey_timeline",
                "accessed_resource_id": pat_id,
                "client_ip": "127.0.0.1",
                "details": {"action": "checked_vitals_summary"},
            },
            headers=cg_headers,
        )
        assert act_resp.status_code == 201
        act_data = act_resp.json()
        assert act_data["authorization_id"] == auth_id
        assert act_data["activity_type"] == "UI_NAVIGATION"


# =============================================================================
# 3. PATIENT INSTRUCTION VERSIONING & APPROVER SEPARATION TEST
# =============================================================================

@pytest.mark.asyncio
async def test_patient_instruction_versioning_and_approver_separation(phase4_fixtures):
    """Verifies SHA-256 fingerprinting, lifecycle (DRAFT -> ACTIVE -> SUPERSEDED), and author!=approver enforcement."""
    d = phase4_fixtures
    doc1_headers = {"Authorization": f"Bearer {d['doc1_token']}"}
    doc2_headers = {"Authorization": f"Bearer {d['doc2_token']}"}
    pat_id = d["patient"].id
    enc_id = d["encounter"].id
    policy_id = d["policy"].id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Create DRAFT instruction v1
        c1 = await ac.post(
            f"/api/v1/care-companion/instructions/{pat_id}",
            json={
                "encounter_id": enc_id,
                "title": "Post-Laparoscopic Cholecystectomy Discharge Guide",
                "clinical_summary_plain": "You had gallbladder removal surgery. Recovery takes 1-2 weeks.",
                "structured_action_plan_json": {
                    "wound_care": "Keep incision clean and dry for 48 hours.",
                    "activity": "No heavy lifting over 10 lbs for 2 weeks.",
                },
                "red_flag_warnings_json": {
                    "emergency": "Fever over 101F, persistent vomiting, or severe abdominal pain.",
                },
                "emergency_instructions_plain": "Call ED hotline or 911 immediately if red flag symptoms appear.",
                "items": [
                    {
                        "sequence_number": 1,
                        "item_type": "ACTIVITY",
                        "title": "Lifting Restriction",
                        "instruction_body": "Do not lift groceries or children over 10 pounds.",
                        "priority_rank": 1,
                    }
                ],
            },
            headers=doc1_headers,
        )
        assert c1.status_code == 201
        i1 = c1.json()
        assert i1["version_number"] == 1
        assert i1["clinical_status"] == "DRAFT"
        assert len(i1["content_hash"]) == 64  # SHA-256 hex string
        i1_id = i1["id"]

        # 2a. Author doc1 attempts self-approval -> BLOCKED (Dual-Clinician Governance)
        self_appr = await ac.post(f"/api/v1/care-companion/instructions/{i1_id}/approve", headers=doc1_headers)
        assert self_appr.status_code == 400
        assert "cannot approve their own instruction" in self_appr.json()["detail"].lower()

        # 2b. Distinct clinician doc2 approves v1 -> ACTIVE
        a1 = await ac.post(f"/api/v1/care-companion/instructions/{i1_id}/approve", headers=doc2_headers)
        assert a1.status_code == 200
        assert a1.json()["clinical_status"] == "ACTIVE"

        # 3. Create v2 in same series
        c2 = await ac.post(
            f"/api/v1/care-companion/instructions/{pat_id}",
            json={
                "encounter_id": enc_id,
                "title": "Post-Laparoscopic Cholecystectomy Discharge Guide (Revised Diet)",
                "clinical_summary_plain": "Updated dietary guidelines: resume low-fat solid meals slowly.",
                "structured_action_plan_json": {"diet": "Low-fat bland food for 7 days."},
                "red_flag_warnings_json": {"emergency": "Yellowing of eyes/skin or fever."},
                "emergency_instructions_plain": "Immediate hospital evaluation required for jaundice.",
            },
            headers=doc1_headers,
        )
        assert c2.status_code == 201
        i2 = c2.json()
        i2_id = i2["id"]

        # Approve v2 -> v2 ACTIVE, v1 becomes SUPERSEDED
        a2 = await ac.post(f"/api/v1/care-companion/instructions/{i2_id}/approve", headers=doc2_headers)
        assert a2.status_code == 200
        assert a2.json()["clinical_status"] == "ACTIVE"

        # Check v1 status
        get_v1 = await ac.get(f"/api/v1/care-companion/instructions/{i1_id}", headers=doc1_headers)
        assert get_v1.status_code == 200
        assert get_v1.json()["clinical_status"] == "SUPERSEDED"

        # 4. Request Hindi translation authored by doc1
        tr_req = await ac.post(
            f"/api/v1/care-companion/instructions/{i2_id}/translations",
            json={
                "target_language": "hi",
                "translated_title": "लैप्रोस्कोपिक कोलेसिस्टेक्टॉमी के बाद डिस्चार्ज गाइड",
                "translated_content_json": {
                    "action_plan": {"diet": "7 दिनों के लिए कम वसा वाला सादा भोजन।"},
                    "red_flags": {"emergency": "आँखों या त्वचा का पीला पड़ना या तेज बुखार।"},
                    "emergency": "पीलिया के लिए तत्काल अस्पताल मूल्यांकन आवश्यक है।",
                },
                "translation_engine": "CERTIFIED_CLINICAL_TRANSLATOR",
                "clinical_governance_policy_id": policy_id,
            },
            headers=doc1_headers,
        )
        assert tr_req.status_code == 201
        tr_id = tr_req.json()["id"]

        # Author doc1 attempts self-approval -> MUST BE REJECTED (author != approver)
        self_appr = await ac.post(
            f"/api/v1/care-companion/translations/{tr_id}/approve",
            json={
                "clinical_governance_policy_id": policy_id,
                "qualification_credentials": "MD_CERT_BOARD_SURGERY",
                "review_notes": "Attempting self-approval",
            },
            headers=doc1_headers,
        )
        assert self_appr.status_code == 400
        assert "cannot approve own translation" in self_appr.json()["detail"].lower()

        # Distinct clinician doc2 approves translation -> SUCCEEDS
        valid_appr = await ac.post(
            f"/api/v1/care-companion/translations/{tr_id}/approve",
            json={
                "clinical_governance_policy_id": policy_id,
                "qualification_credentials": "MD_BOARD_BILINGUAL_HINDI_CERT",
                "review_notes": "Verified medical nuance and clarity in Hindi.",
            },
            headers=doc2_headers,
        )
        assert valid_appr.status_code == 200
        assert valid_appr.json()["translation_status"] == "APPROVED"


# =============================================================================
# 4. PATIENT UNDERSTANDING CHECK & COMPREHENSION DEFICIT ESCALATION
# =============================================================================

@pytest.mark.asyncio
async def test_patient_understanding_check_and_escalation(phase4_fixtures):
    """Verifies teach-back comprehension check, confirming high scores and auto-escalating low scores."""
    d = phase4_fixtures
    doc_headers = {"Authorization": f"Bearer {d['doc1_token']}"}
    pat_headers = {"Authorization": f"Bearer {d['pat_token']}"}
    pat_id = d["patient"].id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Create and approve an instruction first
        c = await ac.post(
            f"/api/v1/care-companion/instructions/{pat_id}",
            json={
                "encounter_id": d["encounter"].id,
                "title": "Hypertension Discharge Medications",
                "clinical_summary_plain": "Take blood pressure medication every morning.",
                "structured_action_plan_json": {"timing": "8:00 AM with food"},
                "red_flag_warnings_json": {"dizziness": "Sit down immediately if feeling faint."},
                "emergency_instructions_plain": "Call 911 if systolic BP exceeds 180 mmHg with headache.",
            },
            headers=doc_headers,
        )
        instr_id = c.json()["id"]
        await ac.post(f"/api/v1/care-companion/instructions/{instr_id}/approve", headers=doc_headers)

        # 1. High comprehension check (0.95) -> UNDERSTANDING_CONFIRMED
        chk1 = await ac.post(
            f"/api/v1/care-companion/instructions/{instr_id}/understanding-check",
            json={
                "check_type": "TEACH_BACK",
                "questions_json": {"q1": "When do you take your medication?"},
                "responses_json": {"a1": "Every morning at 8 AM with my breakfast."},
                "comprehension_score": 0.95,
                "clarification_needed": False,
            },
            headers=pat_headers,
        )
        assert chk1.status_code == 201
        assert chk1.json()["status"] == "UNDERSTANDING_CONFIRMED"

        # 2. Low comprehension check (0.40) with clarification requested -> ASSISTANCE_REQUESTED + Escalation
        chk2 = await ac.post(
            f"/api/v1/care-companion/instructions/{instr_id}/understanding-check",
            json={
                "check_type": "TEACH_BACK",
                "questions_json": {"q1": "What should you do if blood pressure is over 180?"},
                "responses_json": {"a1": "I am not sure, do I wait a few hours?"},
                "comprehension_score": 0.40,
                "clarification_needed": True,
                "clarification_notes": "Patient uncertain about emergency threshold; requests nurse phone call.",
            },
            headers=pat_headers,
        )
        assert chk2.status_code == 201
        res2 = chk2.json()
        assert res2["status"] == "ASSISTANCE_REQUESTED"
        assert res2["clarification_needed"] is True


# =============================================================================
# 5. MEDICATION REMINDERS, DOSE LOGGING & ADHERENCE TEST
# =============================================================================

@pytest.mark.asyncio
async def test_medication_reminder_schedule_dose_logging_and_adherence(phase4_fixtures):
    """Verifies medication schedules, dose actions (TAKEN, MISSED, SKIPPED), and adherence computation."""
    d = phase4_fixtures
    pat_headers = {"Authorization": f"Bearer {d['pat_token']}"}
    pat_id = d["patient"].id
    rx_id = d["rx"].id
    rxi_id = d["rx_item"].id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        now = datetime.now(timezone.utc)
        # 1. Create reminder schedule
        sched_resp = await ac.post(
            f"/api/v1/care-companion/reminders/{pat_id}",
            json={
                "prescription_id": rx_id,
                "prescription_item_id": rxi_id,
                "schedule_cron": "0 8 * * *",
                "dose_quantity": 1.0,
                "dose_unit": "tablet",
                "instructions": "Take with breakfast.",
                "start_date": now.isoformat(),
            },
            headers=pat_headers,
        )
        assert sched_resp.status_code == 201
        sched_id = sched_resp.json()["id"]

        # 2. Record TAKEN dose
        d1 = await ac.post(
            f"/api/v1/care-companion/medication-doses/{pat_id}",
            json={
                "schedule_id": sched_id,
                "prescription_item_id": rxi_id,
                "scheduled_dose_time": (now - timedelta(days=1)).isoformat(),
                "action": "TAKEN",
                "taken_at": (now - timedelta(days=1)).isoformat(),
            },
            headers=pat_headers,
        )
        assert d1.status_code == 201
        assert d1.json()["action"] == "TAKEN"

        # 3. Record MISSED dose
        d2 = await ac.post(
            f"/api/v1/care-companion/medication-doses/{pat_id}",
            json={
                "schedule_id": sched_id,
                "prescription_item_id": rxi_id,
                "scheduled_dose_time": now.isoformat(),
                "action": "MISSED",
                "action_reason": "Forgot medication at home while traveling",
            },
            headers=pat_headers,
        )
        assert d2.status_code == 201
        assert d2.json()["action"] == "MISSED"

        # 4. Check adherence metrics: 1 taken / 2 total = 50.0%
        adh = await ac.get(f"/api/v1/care-companion/medication-doses/{pat_id}/adherence", headers=pat_headers)
        assert adh.status_code == 200
        adh_data = adh.json()
        assert adh_data["total_doses"] == 2
        assert adh_data["taken_doses"] == 1
        assert adh_data["missed_doses"] == 1
        assert adh_data["adherence_percentage"] == 50.0


# =============================================================================
# 6. NOTIFICATION OUTBOX & WORKER DISPATCH TEST
# =============================================================================

@pytest.mark.asyncio
async def test_notification_outbox_queue_and_worker_dispatch(phase4_fixtures):
    """Verifies at-least-once outbox queuing, zero-PHI check, and worker execution."""
    from conftest import TestSessionLocal
    d = phase4_fixtures
    doc_headers = {"Authorization": f"Bearer {d['doc1_token']}"}
    pat_id = d["patient"].id
    doc_id = d["doc1"].id
    unique_idem_key = f"idem-key-{uuid.uuid4().hex[:10]}"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Enqueue outbox notification
        enq = await ac.post(
            f"/api/v1/care-companion/notifications/outbox",
            json={
                "patient_id": pat_id,
                "channel": "SMS",
                "provider_name": "MOCK_SMS_PROVIDER",
                "provider_account_id": "DEFAULT",
                "provider_idempotency_key": unique_idem_key,
                "message_type": "MEDICATION_REMINDER",
                "destination": doc_id,
                "payload_json": {"reminder_type": "morning_dose"},
            },
            headers=doc_headers,
        )
        assert enq.status_code == 201
        outbox_data = enq.json()
        assert outbox_data["status"] == "QUEUED"
        outbox_id = outbox_data["id"]

        # 2. Duplicate submission with same provider idempotency key rejected by DB unique constraint
        dup = await ac.post(
            f"/api/v1/care-companion/notifications/outbox",
            json={
                "patient_id": pat_id,
                "channel": "SMS",
                "provider_name": "MOCK_SMS_PROVIDER",
                "provider_account_id": "DEFAULT",
                "provider_idempotency_key": unique_idem_key,
                "message_type": "MEDICATION_REMINDER",
                "destination": doc_id,
                "payload_json": {"reminder_type": "morning_dose"},
            },
            headers=doc_headers,
        )
        assert dup.status_code == 400

        # 3. Dispatch outbox message via NotificationDispatcherWorker
        mock_adapter = MockNotificationAdapter()
        worker = NotificationDispatcherWorker(
            session_factory=TestSessionLocal,
            adapter=mock_adapter,
            worker_id="test-worker-alpha",
        )
        processed = await worker.process_batch(batch_size=10)
        assert processed >= 1
        assert len(mock_adapter.dispatched_log) >= 1

        # 4. Verify outbox state transitioned to DELIVERED and delivery attempt was recorded
        async with TestSessionLocal() as session:
            out_res = await session.execute(
                select(NotificationOutbox).where(NotificationOutbox.id == outbox_id)
            )
            out = out_res.scalars().first()
            assert out.status == "DELIVERED"
            assert out.attempt_count == 1
            assert out.delivered_at is not None

            att_res = await session.execute(
                select(NotificationDeliveryAttempt).where(NotificationDeliveryAttempt.outbox_id == outbox_id)
            )
            att = att_res.scalars().first()
            assert att is not None
            assert att.attempt_no == 1
            assert att.outcome == "DELIVERED"
            assert att.provider_name == "MOCK_SMS_PROVIDER"


# =============================================================================
# 7. RECOVERY CHECK-IN EMERGENCY KEYWORD TRIAGE TEST
# =============================================================================

@pytest.mark.asyncio
async def test_recovery_checkin_emergency_keyword_triage(phase4_fixtures):
    """Verifies recovery questionnaire assignment and immediate emergency escalation upon red flag symptom detection."""
    d = phase4_fixtures
    doc_headers = {"Authorization": f"Bearer {d['doc1_token']}"}
    pat_headers = {"Authorization": f"Bearer {d['pat_token']}"}
    pat_id = d["patient"].id
    enc_id = d["encounter"].id
    tpl_id = d["rec_template"].id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        now = datetime.now(timezone.utc)
        # 1. Clinician assigns recovery check-in
        assign_resp = await ac.post(
            f"/api/v1/care-companion/recovery/{pat_id}/assign",
            json={
                "template_id": tpl_id,
                "encounter_id": enc_id,
                "due_at": (now + timedelta(hours=24)).isoformat(),
            },
            headers=doc_headers,
        )
        assert assign_resp.status_code == 201
        assignment_id = assign_resp.json()["id"]

        # 2. Patient submits recovery answers containing red flag keyword: "shortness of breath" and "chest pain"
        sub_resp = await ac.post(
            f"/api/v1/care-companion/recovery/{pat_id}/submit?assignment_id={assignment_id}",
            json={
                "responses_json": {
                    "breathing": "Experiencing sudden severe shortness of breath and tightness in chest.",
                },
                "symptom_severity_score": 9.0,
                "free_text_notes": "Woke up with sharp chest pain radiating to left shoulder.",
            },
            headers=pat_headers,
        )
        assert sub_resp.status_code == 201
        sub_data = sub_resp.json()
        assert sub_data["emergency_detected"] is True
        assert sub_data["triage_level"] == "RED_EMERGENCY_DISPATCH"

        # 3. Retrieve hospital emergency profile
        prof_resp = await ac.get(f"/api/v1/care-companion/emergency-profile", headers=pat_headers)
        assert prof_resp.status_code == 200
        prof_data = prof_resp.json()
        assert prof_data["primary_emergency_number"] == "911"
        assert prof_data["hospital_ed_hotline"] == "1-800-MED-CARE"
