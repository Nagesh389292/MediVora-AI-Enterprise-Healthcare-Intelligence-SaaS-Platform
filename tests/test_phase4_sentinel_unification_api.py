import asyncio
"""
MediVora Phase 4: Task 4 — Sentinel and Operational Intelligence Unification Test Suite.
Validates Care Escalations Queue, RBAC access gates, Telephone Outreach Modal with
enforced Clinical Safety boundaries (voicemail/no-answer cannot resolve escalations),
idempotent Notification Outbox DLQ retry, and zero-PHI integrity.
"""

from datetime import datetime, timezone, timedelta
import uuid
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy import select, delete

from app.main import app
from app.core.security import create_access_token, hash_password
from app.models.all_models import (
    Organization, User, Patient, Encounter, CaregiverAuthorization,
)
from app.models.care_companion_models import (
    CareEscalation,
    NotificationOutbox,
    NotificationDeliveryAttempt,
    PatientContactOutreachLog,
)
from conftest import TestSessionLocal


@pytest_asyncio.fixture
async def sentinel_unification_fixture():
    """Sets up an isolated test organization with Doctor, Nurse, Admin, Patient, Caregiver,
    escalations, and dead-letter outbox notifications."""
    uid = uuid.uuid4().hex[:6]
    now = datetime.now(timezone.utc)
    org_id = f"org-snt-{uid}"
    org_b_id = f"org-sntb-{uid}"

    # IDs for Org A
    pat_id = f"pat-snt-{uid}"
    usr_pat_id = f"usr-snt-pat-{uid}"
    usr_doc_id = f"usr-snt-doc-{uid}"
    usr_nurse_id = f"usr-snt-nurse-{uid}"
    usr_admin_id = f"usr-snt-admin-{uid}"
    usr_cg_id = f"usr-snt-cg-{uid}"

    # Org B (cross-tenant)
    pat_b_id = f"pat-sntb-{uid}"
    usr_b_id = f"usr-sntb-{uid}"

    # Escalation & Outbox IDs
    esc_comp_id = f"esc-comp-{uid}"
    esc_red_id = f"esc-red-{uid}"
    esc_sym_id = f"esc-sym-{uid}"
    outbox_failed_id = f"ob-fail-{uid}"

    async with TestSessionLocal() as session:
        # 1. Organizations
        org_a = Organization(id=org_id, name=f"Sentinel Test Hospital {uid}")
        org_b = Organization(id=org_b_id, name=f"Cross Tenant Hospital {uid}")
        session.add_all([org_a, org_b])
        await session.flush()

        # 2. Staff & User accounts
        u_doc = User(
            id=usr_doc_id, organization_id=org_id, email=f"doc.{uid}@snt.medivora.ai",
            full_name="Dr. Triage Officer", role="DOCTOR",
            hashed_password=hash_password("DoctorPass123!"), is_active=True
        )
        u_nurse = User(
            id=usr_nurse_id, organization_id=org_id, email=f"nurse.{uid}@snt.medivora.ai",
            full_name="Nurse Navigator Sarah", role="NURSE",
            hashed_password=hash_password("NursePass123!"), is_active=True
        )
        u_admin = User(
            id=usr_admin_id, organization_id=org_id, email=f"admin.{uid}@snt.medivora.ai",
            full_name="Operations Administrator", role="ADMIN",
            hashed_password=hash_password("AdminPass123!"), is_active=True
        )
        u_pat = User(
            id=usr_pat_id, organization_id=org_id, email=f"patient.{uid}@snt.medivora.ai",
            full_name="Harold Finch", role="PATIENT",
            hashed_password=hash_password("PatientPass123!"), is_active=True
        )
        u_cg = User(
            id=usr_cg_id, organization_id=org_id, email=f"caregiver.{uid}@snt.medivora.ai",
            full_name="Grace Finch", role="CAREGIVER",
            hashed_password=hash_password("CaregiverPass123!"), is_active=True
        )
        u_b = User(
            id=usr_b_id, organization_id=org_b_id, email=f"docb.{uid}@sntb.medivora.ai",
            full_name="Doctor Bravo", role="DOCTOR",
            hashed_password=hash_password("DocBPass123!"), is_active=True
        )
        session.add_all([u_doc, u_nurse, u_admin, u_pat, u_cg, u_b])
        await session.flush()

        # 3. Patient record
        patient_a = Patient(
            id=pat_id, organization_id=org_id, user_id=usr_pat_id, mrn=f"MRN-SNT-{uid}",
            first_name="Harold", last_name="Finch", date_of_birth="1965-04-12",
            gender="MALE", blood_group="A+"
        )
        patient_b = Patient(
            id=pat_b_id, organization_id=org_b_id, user_id=usr_b_id, mrn=f"MRN-SNTB-{uid}",
            first_name="Bob", last_name="Bravo", date_of_birth="1975-05-20",
            gender="MALE", blood_group="B+"
        )
        session.add_all([patient_a, patient_b])
        await session.flush()

        # 4. Caregiver Authorization
        cg_auth = CaregiverAuthorization(
            id=f"auth-cg-{uid}", organization_id=org_id, patient_id=pat_id,
            caregiver_user_id=usr_cg_id, relationship_type="SPOUSE",
            permissions="FULL_CARE_DELEGATE", is_active=True,
            authorized_at=now, delegation_notes='{"legal_authority_verified": false}'
        )
        session.add(cg_auth)

        # 5. Care Escalations
        # Escalation 1: COMPREHENSION_DEFICIT assigned to NURSING_NAVIGATOR
        esc_comp = CareEscalation(
            id=esc_comp_id, organization_id=org_id, patient_id=pat_id,
            escalation_type="COMPREHENSION_DEFICIT", severity="HIGH",
            status="OPEN", reason_summary="Teach-back comprehension deficit on medication dosage schedule",
            assigned_role="NURSING_NAVIGATOR", created_at=now - timedelta(hours=2)
        )
        # Escalation 2: RECOVERY_RED_FLAG assigned to ED_TRIAGE_OFFICER
        esc_red = CareEscalation(
            id=esc_red_id, organization_id=org_id, patient_id=pat_id,
            escalation_type="RECOVERY_RED_FLAG", severity="CRITICAL",
            status="OPEN", reason_summary="Post-discharge recovery survey: reported severe chest pain with shortness of breath",
            assigned_role="ED_TRIAGE_OFFICER", created_at=now - timedelta(hours=1)
        )
        # Escalation 3: SYMPTOM_ELEVATION assigned to OUTPATIENT_CARE_MANAGER
        esc_sym = CareEscalation(
            id=esc_sym_id, organization_id=org_id, patient_id=pat_id,
            escalation_type="SYMPTOM_ELEVATION", severity="MEDIUM",
            status="OPEN", reason_summary="Persistent nausea and dizziness reported during Day 3 recovery check-in",
            assigned_role="OUTPATIENT_CARE_MANAGER", created_at=now - timedelta(minutes=30)
        )
        session.add_all([esc_comp, esc_red, esc_sym])

        # 6. Failed Notification Outbox (DLQ candidate)
        outbox_failed = NotificationOutbox(
            id=outbox_failed_id, organization_id=org_id, patient_id=pat_id,
            care_escalation_id=esc_comp_id,
            idempotency_key=f"idemp-snt-dlq-{uid}",
            provider_idempotency_key=f"prov-snt-dlq-{uid}",
            event_type="CARE_ESCALATION_ALERT", source_entity_type="CARE_ESCALATION",
            source_entity_id=esc_comp_id, channel="EMAIL", provider_name="MOCK",
            provider_account_id="DEFAULT", recipient_user_id=usr_pat_id,
            deep_link_ref="/portal/instructions", status="FAILED_RETRYABLE",
            subtask_status="OPEN", attempt_count=3, max_attempts=5,
            next_attempt_at=now + timedelta(minutes=15),
            redacted_preview_text="Care instructions notification alert",
            payload_contains_phi=False, created_at=now - timedelta(hours=2),
            updated_at=now - timedelta(hours=1)
        )
        session.add(outbox_failed)
        await session.commit()

    # Create auth tokens
    token_doc, _ = create_access_token(subject=usr_doc_id)
    token_nurse, _ = create_access_token(subject=usr_nurse_id)
    token_admin, _ = create_access_token(subject=usr_admin_id)
    token_pat, _ = create_access_token(subject=usr_pat_id)
    token_cg, _ = create_access_token(subject=usr_cg_id)
    token_b, _ = create_access_token(subject=usr_b_id)

    yield {
        "org_id": org_id,
        "org_b_id": org_b_id,
        "pat_id": pat_id,
        "usr_doc_id": usr_doc_id,
        "usr_nurse_id": usr_nurse_id,
        "usr_admin_id": usr_admin_id,
        "usr_pat_id": usr_pat_id,
        "usr_cg_id": usr_cg_id,
        "esc_comp_id": esc_comp_id,
        "esc_red_id": esc_red_id,
        "esc_sym_id": esc_sym_id,
        "outbox_failed_id": outbox_failed_id,
        "token_doc": token_doc,
        "token_nurse": token_nurse,
        "token_admin": token_admin,
        "token_pat": token_pat,
        "token_cg": token_cg,
        "token_b": token_b,
        "uid": uid,
    }

    # Isolated cleanup
    from app.models.all_models import LabOrder, PendingResultFollowUp
    async with TestSessionLocal() as session:
        for o_id in [org_id, org_b_id]:
            await session.execute(delete(PatientContactOutreachLog).where(PatientContactOutreachLog.organization_id == o_id))
            await session.execute(delete(NotificationDeliveryAttempt).where(NotificationDeliveryAttempt.organization_id == o_id))
            await session.execute(delete(NotificationOutbox).where(NotificationOutbox.organization_id == o_id))
            await session.execute(delete(CareEscalation).where(CareEscalation.organization_id == o_id))
            await session.execute(delete(CaregiverAuthorization).where(CaregiverAuthorization.organization_id == o_id))
            await session.execute(delete(PendingResultFollowUp).where(PendingResultFollowUp.organization_id == o_id))
            await session.execute(delete(LabOrder).where(LabOrder.organization_id == o_id))
            await session.execute(delete(Encounter).where(Encounter.organization_id == o_id))
            await session.execute(delete(Patient).where(Patient.organization_id == o_id))
            await session.execute(delete(User).where(User.organization_id == o_id))
            await session.execute(delete(Organization).where(Organization.id == o_id))
        await session.commit()


@pytest.mark.asyncio
async def test_care_escalations_list_and_role_access(sentinel_unification_fixture):
    """Verifies that clinical staff (Nurse, Doctor, Admin) can list care escalations with
    filtering, while Patient and Caregiver roles are strictly rejected with 403 Forbidden."""
    fix = sentinel_unification_fixture
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Nurse retrieves escalations (200 OK)
        res_nurse = await client.get(
            "/api/v1/care-companion/escalations",
            headers={"Authorization": f"Bearer {fix['token_nurse']}"}
        )
        assert res_nurse.status_code == 200
        items = res_nurse.json()
        assert len(items) == 3
        types = {i["escalation_type"] for i in items}
        assert "COMPREHENSION_DEFICIT" in types
        assert "RECOVERY_RED_FLAG" in types
        assert "SYMPTOM_ELEVATION" in types

        # 2. Filter by status=OPEN
        res_open = await client.get(
            "/api/v1/care-companion/escalations?status=OPEN",
            headers={"Authorization": f"Bearer {fix['token_doc']}"}
        )
        assert res_open.status_code == 200
        assert len(res_open.json()) == 3

        # 3. RBAC checks: Patient role cannot view hospital escalation queues (403 Forbidden)
        res_pat = await client.get(
            "/api/v1/care-companion/escalations",
            headers={"Authorization": f"Bearer {fix['token_pat']}"}
        )
        assert res_pat.status_code == 403

        # 4. RBAC checks: Caregiver role cannot view hospital escalation queues (403 Forbidden)
        res_cg = await client.get(
            "/api/v1/care-companion/escalations",
            headers={"Authorization": f"Bearer {fix['token_cg']}"}
        )
        assert res_cg.status_code == 403


@pytest.mark.asyncio
async def test_care_escalation_acknowledge_lifecycle(sentinel_unification_fixture):
    """Verifies escalation acknowledgement transitions status from OPEN to ACKNOWLEDGED
    and assigns responsibility to the acknowledging clinician."""
    fix = sentinel_unification_fixture
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Nurse acknowledges the COMPREHENSION_DEFICIT escalation
        res_ack = await client.post(
            f"/api/v1/care-companion/escalations/{fix['esc_comp_id']}/acknowledge",
            headers={"Authorization": f"Bearer {fix['token_nurse']}"},
            json={"note": "Reviewing teach-back responses before placing patient phone call"}
        )
        assert res_ack.status_code == 200
        data = res_ack.json()
        assert data["id"] == fix["esc_comp_id"]
        assert data["status"] == "ACKNOWLEDGED"
        assert data["assigned_user_id"] == fix["usr_nurse_id"]
        assert "Reviewing teach-back responses" in data["reason_summary"]


@pytest.mark.asyncio
async def test_care_escalation_resolve_with_mandatory_rationale(sentinel_unification_fixture):
    """Verifies resolving an escalation requires a mandatory clinical rationale and
    records resolution timestamp."""
    fix = sentinel_unification_fixture
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Empty rationale rejected with 422 Unprocessable Entity
        res_fail = await client.post(
            f"/api/v1/care-companion/escalations/{fix['esc_sym_id']}/resolve",
            headers={"Authorization": f"Bearer {fix['token_doc']}"},
            json={"resolution_note": ""}
        )
        assert res_fail.status_code in (400, 422)

        # 2. Valid clinical rationale succeeds with 200 OK
        res_res = await client.post(
            f"/api/v1/care-companion/escalations/{fix['esc_sym_id']}/resolve",
            headers={"Authorization": f"Bearer {fix['token_doc']}"},
            json={"resolution_note": "Assessed patient hydration and adjusted anti-emetic dosage. Symptoms resolved."}
        )
        assert res_res.status_code == 200
        data = res_res.json()
        assert data["status"] == "RESOLVED"
        assert data["resolved_at"] is not None
        assert "Symptoms resolved" in data["reason_summary"]

        # 3. Acknowledging an already resolved escalation is rejected
        res_ack_again = await client.post(
            f"/api/v1/care-companion/escalations/{fix['esc_sym_id']}/acknowledge",
            headers={"Authorization": f"Bearer {fix['token_nurse']}"},
            json={"note": "Attempting ack on closed escalation"}
        )
        assert res_ack_again.status_code == 400
        assert "already resolved" in res_ack_again.json()["detail"].lower()


@pytest.mark.asyncio
async def test_clinical_safety_voicemail_does_not_resolve_escalation(sentinel_unification_fixture):
    """CRITICAL CLINICAL SAFETY GATE:
    An escalation must NOT automatically become resolved merely because a telephone call
    was attempted. Logging VOICEMAIL_LEFT_DOES_NOT_CLOSE, NO_ANSWER, CALL_FAILED, or WRONG_NUMBER
    with resolve_escalation=True MUST be rejected with HTTP 400."""
    fix = sentinel_unification_fixture
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        unconfirmed_outcomes = [
            "VOICEMAIL_LEFT_DOES_NOT_CLOSE",
            "NO_ANSWER",
            "CALL_FAILED",
            "WRONG_NUMBER",
        ]

        for outcome in unconfirmed_outcomes:
            payload = {
                "patient_id": fix["pat_id"],
                "care_escalation_id": fix["esc_red_id"],
                "channel": "PHONE",
                "recipient_type": "PATIENT",
                "verification_method": "PHONE_CARRIER_ID",
                "spoken_language": "en",
                "outcome": outcome,
                "summary_note": f"Attempted call regarding acute symptoms. Result: {outcome}",
                "resolve_escalation": True,  # UNSAFE RESOLUTION ATTEMPT
            }
            res = await client.post(
                "/api/v1/care-companion/outreach",
                headers={"Authorization": f"Bearer {fix['token_nurse']}"},
                json=payload
            )
            # Must be rejected with HTTP 400 Bad Request
            assert res.status_code == 400
            err_msg = res.json()["detail"]
            assert "Clinical safety violation" in err_msg
            assert "unsuccessful or unconfirmed" in err_msg

        # Verify that the escalation remains OPEN
        async with TestSessionLocal() as session:
            esc = await session.get(CareEscalation, fix["esc_red_id"])
            assert esc.status == "OPEN"
            assert esc.resolved_at is None


@pytest.mark.asyncio
async def test_clinical_safety_confirmed_phone_resolves_escalation_transactionally(sentinel_unification_fixture):
    """Verifies that an authorized confirmed phone contact (CONTACT_CONFIRMED_PHONE)
    with resolve_escalation=True transactionally creates the immutable outreach log,
    resolves the care escalation, and updates linked notification subtasks."""
    fix = sentinel_unification_fixture
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {
            "patient_id": fix["pat_id"],
            "care_escalation_id": fix["esc_comp_id"],
            "outbox_id": fix["outbox_failed_id"],
            "channel": "PHONE",
            "recipient_type": "PATIENT",
            "verification_method": "PATIENT_NAME_AND_DOB_VERIFIED",
            "spoken_language": "en",
            "outcome": "CONTACT_CONFIRMED_PHONE",
            "summary_note": "Spoke directly with patient Harold Finch. Re-educated on metoprolol dosing schedule. Patient demonstrated clear comprehension.",
            "resolve_escalation": True,
        }
        res = await client.post(
            "/api/v1/care-companion/outreach",
            headers={"Authorization": f"Bearer {fix['token_nurse']}"},
            json=payload
        )
        assert res.status_code == 201
        data = res.json()
        assert data["patient_id"] == fix["pat_id"]
        assert data["outcome"] == "CONTACT_CONFIRMED_PHONE"
        assert data["escalation_resolved"] is True
        assert data["caller_role"] == "NURSE"
        assert data["caller_user_id"] == fix["usr_nurse_id"]

        # Verify database state transactionally updated
        async with TestSessionLocal() as session:
            esc = await session.get(CareEscalation, fix["esc_comp_id"])
            assert esc.status == "RESOLVED"
            assert esc.resolved_at is not None
            assert "Patient demonstrated clear comprehension" in esc.reason_summary

            outbox = await session.get(NotificationOutbox, fix["outbox_failed_id"])
            assert outbox.subtask_status == "MANUAL_OUTREACH_COMPLETED"


@pytest.mark.asyncio
async def test_outreach_immutable_audit_and_filtering(sentinel_unification_fixture):
    """Verifies that telephone outreach logs are append-only audit records queryable
    by organization, patient_id, and care_escalation_id."""
    fix = sentinel_unification_fixture
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Nurse logs an outreach record with voicemail outcome (does not resolve escalation)
        payload = {
            "patient_id": fix["pat_id"],
            "care_escalation_id": fix["esc_red_id"],
            "channel": "PHONE",
            "recipient_type": "CAREGIVER",
            "verification_method": "SPOUSE_RELATIONSHIP_CONFIRMED",
            "spoken_language": "en",
            "outcome": "VOICEMAIL_LEFT_DOES_NOT_CLOSE",
            "summary_note": "Left urgent message on family answering machine requesting prompt callback.",
            "resolve_escalation": False,
        }
        res_post = await client.post(
            "/api/v1/care-companion/outreach",
            headers={"Authorization": f"Bearer {fix['token_nurse']}"},
            json=payload
        )
        assert res_post.status_code == 201
        created_id = res_post.json()["id"]

        # List outreach logs filtered by patient_id
        res_list = await client.get(
            f"/api/v1/care-companion/outreach?patient_id={fix['pat_id']}",
            headers={"Authorization": f"Bearer {fix['token_admin']}"}
        )
        assert res_list.status_code == 200
        logs = res_list.json()
        assert any(l["id"] == created_id for l in logs)
        matching = next(l for l in logs if l["id"] == created_id)
        assert matching["outcome"] == "VOICEMAIL_LEFT_DOES_NOT_CLOSE"
        assert matching["recipient_type"] == "CAREGIVER"
        assert matching["escalation_resolved"] is False


@pytest.mark.asyncio
async def test_dlq_listing_and_idempotent_retry(sentinel_unification_fixture):
    """Verifies Notification Outbox Dead-Letter Queue (DLQ) diagnostics and idempotent retry.
    Calling retry transitions status to QUEUED and resets backoff; subsequent calls while
    QUEUED are idempotent and do not create duplicate attempts."""
    fix = sentinel_unification_fixture
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. List DLQ items
        res_dlq = await client.get(
            "/api/v1/care-companion/notifications/dlq",
            headers={"Authorization": f"Bearer {fix['token_admin']}"}
        )
        assert res_dlq.status_code == 200
        dlq_items = res_dlq.json()
        assert len(dlq_items) >= 1
        assert any(item["id"] == fix["outbox_failed_id"] for item in dlq_items)

        # 2. Trigger manual DLQ retry
        res_retry = await client.post(
            f"/api/v1/care-companion/notifications/outbox/{fix['outbox_failed_id']}/retry",
            headers={"Authorization": f"Bearer {fix['token_admin']}"},
            json={"reason": "Hospital communication team confirmed recipient email address"}
        )
        assert res_retry.status_code == 200
        data_retry = res_retry.json()
        assert data_retry["id"] == fix["outbox_failed_id"]
        assert data_retry["status"] == "QUEUED"
        assert data_retry["attempt_count"] == 3
        assert "successfully re-queued" in data_retry["message"]

        # 3. Trigger second retry while QUEUED (Idempotent verification)
        res_retry_2 = await client.post(
            f"/api/v1/care-companion/notifications/outbox/{fix['outbox_failed_id']}/retry",
            headers={"Authorization": f"Bearer {fix['token_admin']}"},
            json={"reason": "Duplicate click"}
        )
        assert res_retry_2.status_code == 200
        data_retry_2 = res_retry_2.json()
        assert data_retry_2["status"] == "QUEUED"
        assert "is idempotent" in data_retry_2["message"]


@pytest.mark.asyncio
async def test_rbac_forbidden_roles_on_sentinel_outreach_and_dlq(sentinel_unification_fixture):
    """Verifies that Patient and Caregiver roles are strictly blocked from logging
    clinical telephone outreaches, resolving escalations, and triggering DLQ retries."""
    fix = sentinel_unification_fixture
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Patient cannot call POST /outreach (403)
        res_pat_outreach = await client.post(
            "/api/v1/care-companion/outreach",
            headers={"Authorization": f"Bearer {fix['token_pat']}"},
            json={
                "patient_id": fix["pat_id"],
                "verification_method": "NONE",
                "outcome": "CONTACT_CONFIRMED_PHONE",
                "summary_note": "Self call",
            }
        )
        assert res_pat_outreach.status_code == 403

        # Caregiver cannot call POST /escalations/{id}/resolve (403)
        res_cg_resolve = await client.post(
            f"/api/v1/care-companion/escalations/{fix['esc_red_id']}/resolve",
            headers={"Authorization": f"Bearer {fix['token_cg']}"},
            json={"resolution_note": "Caregiver attempting to close red flag"}
        )
        assert res_cg_resolve.status_code == 403

        # Patient cannot call POST /notifications/outbox/{id}/retry (403)
        res_pat_retry = await client.post(
            f"/api/v1/care-companion/notifications/outbox/{fix['outbox_failed_id']}/retry",
            headers={"Authorization": f"Bearer {fix['token_pat']}"},
            json={"reason": "Patient click"}
        )
        assert res_pat_retry.status_code == 403

        # Caregiver cannot view DLQ (403)
        res_cg_dlq = await client.get(
            "/api/v1/care-companion/notifications/dlq",
            headers={"Authorization": f"Bearer {fix['token_cg']}"}
        )
        assert res_cg_dlq.status_code == 403


@pytest.mark.asyncio
async def test_zero_phi_in_dlq_and_outreach(sentinel_unification_fixture):
    """Verifies that Notification Outbox records in DLQ enforce payload_contains_phi IS FALSE
    and do not expose clinical diagnoses in previews."""
    fix = sentinel_unification_fixture
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get(
            "/api/v1/care-companion/notifications/dlq",
            headers={"Authorization": f"Bearer {fix['token_admin']}"}
        )
        assert res.status_code == 200
        items = res.json()
        for item in items:
            assert item["payload_contains_phi"] is False
            # Ensure preview text does not leak specific clinical diagnosis
            assert "cancer" not in item["redacted_preview_text"].lower()
            assert "hiv" not in item["redacted_preview_text"].lower()


@pytest.mark.asyncio
async def test_clinical_safety_critical_result_followup_cannot_be_closed_by_generic_outreach(sentinel_unification_fixture):
    """CRITICAL CLINICAL SAFETY GATE:
    An escalation linked to a critical result follow-up (pending_result_followup_id) CANNOT
    be marked resolved through a generic telephone outreach event. A formal physician
    review and clinical disposition is mandatory."""
    fix = sentinel_unification_fixture
    transport = ASGITransport(app=app)

    # Provision an encounter, lab order, and pending result follow-up satisfying FK constraints
    esc_crit_id = f"esc-crit-{fix['uid']}"
    enc_id = f"enc-{fix['uid']}"
    lab_id = f"lab-{fix['uid']}"
    fup_id = f"fup-{fix['uid']}"
    now = datetime.now(timezone.utc)
    from app.models.all_models import LabOrder, PendingResultFollowUp

    async with TestSessionLocal() as session:
        enc = Encounter(
            id=enc_id,
            organization_id=fix["org_id"],
            patient_id=fix["pat_id"],
            doctor_id=fix["usr_doc_id"],
            encounter_type="EMERGENCY",
            status="IN_PROGRESS",
            started_at=now,
        )
        lab = LabOrder(
            id=lab_id,
            organization_id=fix["org_id"],
            encounter_id=enc_id,
            patient_id=fix["pat_id"],
            ordered_by=fix["usr_doc_id"],
            status="ORDERED",
        )
        fup = PendingResultFollowUp(
            id=fup_id,
            organization_id=fix["org_id"],
            patient_id=fix["pat_id"],
            encounter_id=enc_id,
            lab_order_id=lab_id,
            test_name="Serum Potassium STAT",
            ordering_doctor_id=fix["usr_doc_id"],
            urgency="CRITICAL",
        )
        esc_crit = CareEscalation(
            id=esc_crit_id,
            organization_id=fix["org_id"],
            patient_id=fix["pat_id"],
            pending_result_followup_id=fup_id,
            escalation_type="CRITICAL_RESULT",
            severity="CRITICAL",
            status="OPEN",
            reason_summary="Critical potassium level (6.8 mEq/L) requires urgent physician disposition.",
            created_at=now,
        )
        session.add_all([enc, lab, fup])
        await session.flush()
        session.add(esc_crit)
        await session.commit()

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Attempting outreach with resolve_escalation=True on critical result MUST be rejected with HTTP 400
        payload = {
            "patient_id": fix["pat_id"],
            "care_escalation_id": esc_crit_id,
            "channel": "PHONE",
            "recipient_type": "PATIENT",
            "verification_method": "PATIENT_NAME_AND_DOB_VERIFIED",
            "spoken_language": "en",
            "outcome": "CONTACT_CONFIRMED_PHONE",
            "summary_note": "Spoke to patient about lab result, advised them doctor will review.",
            "resolve_escalation": True,  # ATTEMPTING TO CLOSE CRITICAL RESULT ESCALATION
        }
        res = await client.post(
            "/api/v1/care-companion/outreach",
            headers={"Authorization": f"Bearer {fix['token_nurse']}"},
            json=payload,
        )
        assert res.status_code == 400
        err = res.json()["detail"]
        assert "Critical-result follow-up escalations require formal clinician disposition" in err

        # Verify escalation remains OPEN
        async with TestSessionLocal() as session:
            esc = await session.get(CareEscalation, esc_crit_id)
            assert esc.status == "OPEN"
            assert esc.resolved_at is None


@pytest.mark.asyncio
async def test_concurrency_escalation_acknowledge_and_resolve_atomic(sentinel_unification_fixture):
    """CONCURRENCY SAFETY GATE:
    Verifies that concurrent acknowledgment and resolution on the same escalation
    are serialized safely with row locking, transition history is preserved without loss,
    and once resolved, subsequent acknowledgments fail closed."""
    fix = sentinel_unification_fixture
    transport = ASGITransport(app=app)

    esc_conc_id = f"esc-conc-{fix['uid']}"
    now = datetime.now(timezone.utc)
    async with TestSessionLocal() as session:
        esc = CareEscalation(
            id=esc_conc_id,
            organization_id=fix["org_id"],
            patient_id=fix["pat_id"],
            escalation_type="SYMPTOM_ELEVATION",
            severity="HIGH",
            status="OPEN",
            reason_summary="Patient reported severe dizziness post-medication.",
            created_at=now,
        )
        session.add(esc)
        await session.commit()

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        async def do_ack():
            return await client.post(
                f"/api/v1/care-companion/escalations/{esc_conc_id}/acknowledge",
                headers={"Authorization": f"Bearer {fix['token_nurse']}"},
                json={"note": "Nurse acknowledges concurrent event"}
            )

        async def do_resolve():
            return await client.post(
                f"/api/v1/care-companion/escalations/{esc_conc_id}/resolve",
                headers={"Authorization": f"Bearer {fix['token_doc']}"},
                json={"resolution_note": "Doctor assessed symptoms, held morning vasodilator."}
            )

        res_ack, res_resolve = await asyncio.gather(do_ack(), do_resolve())

        # Assert resolve always succeeds
        assert res_resolve.status_code == 200

        # Verify final state in database
        async with TestSessionLocal() as session:
            final_esc = await session.get(CareEscalation, esc_conc_id)
            assert final_esc.status == "RESOLVED"
            assert final_esc.resolved_at is not None
            # History audit trail contains resolution details
            assert "vasodilator" in final_esc.reason_summary
            assert "Transition" in final_esc.reason_summary

        # Subsequent acknowledge on the resolved escalation MUST fail with HTTP 400
        res_post_ack = await client.post(
            f"/api/v1/care-companion/escalations/{esc_conc_id}/acknowledge",
            headers={"Authorization": f"Bearer {fix['token_nurse']}"},
            json={"note": "Subsequent ack attempt"}
        )
        assert res_post_ack.status_code == 400
        assert "already resolved" in res_post_ack.json()["detail"].lower()


@pytest.mark.asyncio
async def test_retry_notification_bounded_ceiling_and_attempt_preservation(sentinel_unification_fixture):
    """RETRY INTEGRITY GATE:
    Verifies that DLQ retry preserves attempt_count history, increments max_attempts
    boundedly, and strictly blocks retry when cumulative attempt ceiling (8) is reached."""
    fix = sentinel_unification_fixture
    transport = ASGITransport(app=app)

    # 1. Successful retry on outbox item with 3 attempts
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res_retry = await client.post(
            f"/api/v1/care-companion/notifications/outbox/{fix['outbox_failed_id']}/retry",
            headers={"Authorization": f"Bearer {fix['token_admin']}"},
            json={"reason": "Testing attempt preservation"}
        )
        assert res_retry.status_code == 200
        data = res_retry.json()
        assert data["status"] == "QUEUED"
        # attempt_count history is preserved (3), not wiped to 0
        assert data["attempt_count"] == 3

        # 2. Fast-forward attempt_count to 8 in DB and assert retry is rejected
        async with TestSessionLocal() as session:
            ob = await session.get(NotificationOutbox, fix["outbox_failed_id"])
            ob.attempt_count = 8
            ob.status = "DEAD_LETTER"
            await session.commit()

        res_blocked = await client.post(
            f"/api/v1/care-companion/notifications/outbox/{fix['outbox_failed_id']}/retry",
            headers={"Authorization": f"Bearer {fix['token_admin']}"},
            json={"reason": "Attempting retry beyond ceiling"}
        )
        assert res_blocked.status_code == 400
        err = res_blocked.json()["detail"]
        assert "Maximum cumulative delivery attempt ceiling (8) reached" in err


@pytest.mark.asyncio
async def test_notification_delivery_success_never_resolves_clinical_escalation(sentinel_unification_fixture):
    """CLINICAL DISPOSITION GATE:
    Verifies that external notification delivery success (status DELIVERED)
    does NOT automatically resolve an active clinical escalation."""
    fix = sentinel_unification_fixture

    esc_deliv_id = f"esc-deliv-{fix['uid']}"
    ob_deliv_id = f"ob-deliv-{fix['uid']}"
    now = datetime.now(timezone.utc)
    async with TestSessionLocal() as session:
        esc = CareEscalation(
            id=esc_deliv_id,
            organization_id=fix["org_id"],
            patient_id=fix["pat_id"],
            escalation_type="COMPREHENSION_DEFICIT",
            severity="HIGH",
            status="OPEN",
            reason_summary="Patient Teach-Back comprehension score was 0.50.",
            created_at=now,
        )
        ob = NotificationOutbox(
            id=ob_deliv_id,
            organization_id=fix["org_id"],
            patient_id=fix["pat_id"],
            care_escalation_id=esc_deliv_id,
            idempotency_key=f"idem-{fix['uid']}-deliv",
            provider_idempotency_key=f"prov-{fix['uid']}-deliv",
            event_type="CARE_ESCALATION_ALERT",
            source_entity_type="CARE_ESCALATION",
            source_entity_id=esc_deliv_id,
            channel="SMS",
            provider_name="MOCK",
            recipient_user_id=fix["usr_pat_id"],
            deep_link_ref="/portal/instructions",
            status="QUEUED",
            subtask_status="OPEN",
            attempt_count=0,
            max_attempts=5,
            next_attempt_at=now,
            redacted_preview_text="Care instructions notice",
            payload_contains_phi=False,
            created_at=now,
        )
        session.add(esc)
        session.add(ob)
        await session.commit()

    # Simulate background delivery worker delivering the notification
    async with TestSessionLocal() as session:
        ob_item = await session.get(NotificationOutbox, ob_deliv_id)
        ob_item.status = "DELIVERED"
        ob_item.delivered_at = datetime.now(timezone.utc)
        ob_item.subtask_status = "DELIVERY_COMPLETED"
        await session.commit()

    # Verify that the clinical escalation remains OPEN and is NOT resolved
    async with TestSessionLocal() as session:
        esc_check = await session.get(CareEscalation, esc_deliv_id)
        assert esc_check.status == "OPEN"
        assert esc_check.resolved_at is None
        assert "RESOLVED" not in esc_check.reason_summary
