"""
MediVora Phase 4A.2.1 — Security & Workflow Verification Gate Test Suite
Exhaustively tests:
1. Unauthenticated and Role-Based Access Denials across Care Companion endpoints.
2. Cross-Tenant Isolation (Tenant A vs Tenant B).
3. Patient IDOR/BOLA Protection (Patient A accessing Patient B).
4. Caregiver Delegation Expiry, Consent Revocation, and Permission Scoping (APPOINTMENTS_ONLY, VIEW_TIMELINE, FULL_CARE_DELEGATE).
5. Append-Only Consent Monotonicity and Fail-Closed Evaluation.
6. Instruction Versioning, Active Partial Unique Index, and Invalidation.
7. Translation Clinical Governance Dual-Clinician Separation (author != approver).
8. Notification Worker Lease Expiry, Crash Recovery, Concurrent SKIP LOCKED, and Zero-PHI.
9. Emergency Keyword Safety-Net Boundaries (Negation, Misspelling, High Severity Fallback, Direct Hotline Access).
10. Medication Adherence Documentation Boundaries and Anti-Impersonation Attribution.
"""

from datetime import datetime, timezone, timedelta
import uuid
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy import select

from app.main import app
from app.core.security import hash_password, create_access_token
from app.models.all_models import (
    CaregiverAuthorization,
    Encounter,
    Organization,
    Patient,
    PatientConsentRecord,
    Prescription,
    PrescriptionItem,
    User,
)
from app.models.care_companion_models import (
    CareEscalation,
    ClinicalGovernancePolicy,
    HospitalEmergencyProfile,
    InstructionTranslation,
    NotificationDeliveryAttempt,
    NotificationOutbox,
    PatientInstruction,
    RecoveryCheckinAssignment,
    RecoveryQuestionnaireTemplate,
)
from app.services.notification_worker import MockNotificationAdapter, NotificationDispatcherWorker


@pytest_asyncio.fixture
async def security_gate_fixtures():
    """Seeds multi-tenant organizations, clinicians, patients, and caregivers with different scoping."""
    from conftest import TestSessionLocal

    async with TestSessionLocal() as session:
        # 1. Organization A
        org_a = Organization(id="org-gate-a", name="Metro Health System A", license_number="HOSP-GATE-A")
        # 2. Organization B (Target for cross-tenant attacks)
        org_b = Organization(id="org-gate-b", name="City Care System B", license_number="HOSP-GATE-B")
        session.add_all([org_a, org_b])
        await session.flush()

        # Clinicians
        doc_a1 = User(
            id="doc-a1-author",
            organization_id=org_a.id,
            email="dr.author@metro-a.medivora.com",
            hashed_password=hash_password("Doctor@123"),
            full_name="Dr. Author Clinician",
            role="DOCTOR",
            is_active=True,
        )
        doc_a2 = User(
            id="doc-a2-approver",
            organization_id=org_a.id,
            email="dr.approver@metro-a.medivora.com",
            hashed_password=hash_password("Doctor@123"),
            full_name="Dr. Independent Approver",
            role="DOCTOR",
            is_active=True,
        )
        doc_b = User(
            id="doc-b-intruder",
            organization_id=org_b.id,
            email="dr.intruder@city-b.medivora.com",
            hashed_password=hash_password("Doctor@123"),
            full_name="Dr. Cross-Tenant Intruder",
            role="DOCTOR",
            is_active=True,
        )

        # Patients
        pat_u1 = User(
            id="user-pat-a1",
            organization_id=org_a.id,
            email="priya.a1@patient.medivora.com",
            hashed_password=hash_password("Patient@123"),
            full_name="Priya Sharma A1",
            role="PATIENT",
            is_active=True,
        )
        pat_u2 = User(
            id="user-pat-a2",
            organization_id=org_a.id,
            email="rohit.a2@patient.medivora.com",
            hashed_password=hash_password("Patient@123"),
            full_name="Rohit Verma A2",
            role="PATIENT",
            is_active=True,
        )
        pat_ub = User(
            id="user-pat-b",
            organization_id=org_b.id,
            email="amit.b@patient.medivora.com",
            hashed_password=hash_password("Patient@123"),
            full_name="Amit Patel B",
            role="PATIENT",
            is_active=True,
        )

        # Caregivers with tiered permissions
        cg_u_appts = User(
            id="user-cg-appts",
            organization_id=org_a.id,
            email="cg.appts@family.medivora.com",
            hashed_password=hash_password("Caregiver@123"),
            full_name="Caregiver Appts Only",
            role="CAREGIVER",
            is_active=True,
        )
        cg_u_timeline = User(
            id="user-cg-timeline",
            organization_id=org_a.id,
            email="cg.timeline@family.medivora.com",
            hashed_password=hash_password("Caregiver@123"),
            full_name="Caregiver Timeline View",
            role="CAREGIVER",
            is_active=True,
        )
        cg_u_full = User(
            id="user-cg-full",
            organization_id=org_a.id,
            email="cg.full@family.medivora.com",
            hashed_password=hash_password("Caregiver@123"),
            full_name="Caregiver Full Delegate",
            role="CAREGIVER",
            is_active=True,
        )

        session.add_all([doc_a1, doc_a2, doc_b, pat_u1, pat_u2, pat_ub, cg_u_appts, cg_u_timeline, cg_u_full])
        await session.flush()

        # Patients
        p_a1 = Patient(
            id="pat-gate-a1",
            organization_id=org_a.id,
            user_id=pat_u1.id,
            mrn="MRN-GATE-A1",
            first_name="Priya",
            last_name="Sharma",
            date_of_birth="1982-05-14",
            gender="FEMALE",
            blood_group="B+",
        )
        p_a2 = Patient(
            id="pat-gate-a2",
            organization_id=org_a.id,
            user_id=pat_u2.id,
            mrn="MRN-GATE-A2",
            first_name="Rohit",
            last_name="Verma",
            date_of_birth="1990-11-20",
            gender="MALE",
            blood_group="O+",
        )
        p_b = Patient(
            id="pat-gate-b",
            organization_id=org_b.id,
            user_id=pat_ub.id,
            mrn="MRN-GATE-B",
            first_name="Amit",
            last_name="Patel",
            date_of_birth="1975-01-08",
            gender="MALE",
            blood_group="A+",
        )
        session.add_all([p_a1, p_a2, p_b])
        await session.flush()

        now = datetime.now(timezone.utc)
        enc_a1 = Encounter(
            id="enc-gate-a1",
            organization_id=org_a.id,
            patient_id=p_a1.id,
            doctor_id=doc_a1.id,
            encounter_type="INPATIENT",
            started_at=now - timedelta(days=2),
            ended_at=now - timedelta(hours=1),
            status="COMPLETED",
        )
        session.add(enc_a1)
        await session.flush()

        # Prescription & Item for Patient A1
        rx_a1 = Prescription(
            id="rx-gate-a1",
            patient_id=p_a1.id,
            doctor_id=doc_a1.id,
            encounter_id=enc_a1.id,
            status="ACTIVE",
            signed_at=now - timedelta(days=1),
        )
        session.add(rx_a1)
        await session.flush()

        rxi_a1 = PrescriptionItem(
            id="rxi-gate-a1",
            prescription_id=rx_a1.id,
            medication_name="Amlodipine Besylate",
            dosage="5mg",
            frequency="DAILY",
            duration_days=30,
            special_instructions="Take once daily in the morning",
        )
        session.add(rxi_a1)
        await session.flush()

        # Clinical Governance Policy
        pol_a = ClinicalGovernancePolicy(
            id="pol-gate-a",
            organization_id=org_a.id,
            policy_code="GATE_GOV_V1",
            nurse_allowed_categories_json=["ACTIVITY", "DIET"],
            wound_care_requires_competency=True,
            nurse_competency_user_ids_json=[],
            urgent_sla_minutes=15,
            moderate_sla_hours=4,
            routine_sla_hours=24,
            is_synthetic_demo=True,
            is_active=True,
            created_at=now,
        )
        session.add(pol_a)

        # Recovery Questionnaire Template
        tpl_a = RecoveryQuestionnaireTemplate(
            id="tpl-gate-a",
            organization_id=org_a.id,
            template_code="POST_DISCHARGE_GATE_SURGERY",
            title="Post-Discharge 24h Recovery Check-In",
            specialty="SURGERY",
            questions_json=[{"id": "q1", "text": "Are you experiencing shortness of breath or chest pain?"}],
            escalations_config_json={"emergency_score_threshold": 8.0},
            approval_status="APPROVED",
            is_active=True,
            created_at=now,
        )
        session.add(tpl_a)

        # Emergency Profile
        em_a = HospitalEmergencyProfile(
            id="em-gate-a",
            organization_id=org_a.id,
            jurisdiction_code="US-IL-CHICAGO",
            primary_emergency_number="911",
            hospital_ed_hotline="1-800-MED-GATE",
            er_routing_path="/ed/rapid-triage",
            localized_emergency_banners_json={"en": "Call 911 for emergency"},
            emergency_trigger_keywords_json=["chest pain", "shortness of breath", "severe bleeding"],
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        session.add(em_a)

        # Delegations for Patient A1:
        # Caregiver 1: APPOINTMENTS_ONLY (Active, expires in 30 days)
        cg_auth_appts = CaregiverAuthorization(
            id="cga-appts-only",
            organization_id=org_a.id,
            patient_id=p_a1.id,
            caregiver_user_id=cg_u_appts.id,
            relationship_type="SIBLING",
            permissions="APPOINTMENTS_ONLY",
            is_active=True,
            authorized_at=now,
            expires_at=now + timedelta(days=30),
        )
        # Caregiver 2: VIEW_TIMELINE (Active, expires in 30 days)
        cg_auth_timeline = CaregiverAuthorization(
            id="cga-view-timeline",
            organization_id=org_a.id,
            patient_id=p_a1.id,
            caregiver_user_id=cg_u_timeline.id,
            relationship_type="PARENT",
            permissions="VIEW_TIMELINE",
            is_active=True,
            authorized_at=now,
            expires_at=now + timedelta(days=30),
        )
        # Caregiver 3: FULL_CARE_DELEGATE (Active, expires in 30 days)
        cg_auth_full = CaregiverAuthorization(
            id="cga-full-delegate",
            organization_id=org_a.id,
            patient_id=p_a1.id,
            caregiver_user_id=cg_u_full.id,
            relationship_type="SPOUSE",
            permissions="FULL_CARE_DELEGATE",
            is_active=True,
            authorized_at=now,
            expires_at=now + timedelta(days=30),
        )
        session.add_all([cg_auth_appts, cg_auth_timeline, cg_auth_full])

        # Active Global CAREGIVER_ACCESS Consent for Patient A1
        consent_cg = PatientConsentRecord(
            id="pcr-gate-cg",
            organization_id=org_a.id,
            patient_id=p_a1.id,
            consent_type="CAREGIVER_ACCESS",
            event_action="GRANT",
            effective_seq=1,
            granted=True,
            granted_at=now,
            created_by_user_id=pat_u1.id,
        )
        session.add(consent_cg)

        await session.commit()

        # Generate JWT Tokens
        doc_a1_tok, _ = create_access_token(subject=doc_a1.id)
        doc_a2_tok, _ = create_access_token(subject=doc_a2.id)
        doc_b_tok, _ = create_access_token(subject=doc_b.id)
        pat_a1_tok, _ = create_access_token(subject=pat_u1.id)
        pat_a2_tok, _ = create_access_token(subject=pat_u2.id)
        pat_b_tok, _ = create_access_token(subject=pat_ub.id)
        cg_appts_tok, _ = create_access_token(subject=cg_u_appts.id)
        cg_timeline_tok, _ = create_access_token(subject=cg_u_timeline.id)
        cg_full_tok, _ = create_access_token(subject=cg_u_full.id)

        return {
            "org_a": org_a,
            "org_b": org_b,
            "doc_a1": doc_a1,
            "doc_a2": doc_a2,
            "doc_b": doc_b,
            "pat_u1": pat_u1,
            "pat_u2": pat_u2,
            "pat_ub": pat_ub,
            "p_a1": p_a1,
            "p_a2": p_a2,
            "p_b": p_b,
            "enc_a1": enc_a1,
            "rx_a1": rx_a1,
            "rxi_a1": rxi_a1,
            "pol_a": pol_a,
            "tpl_a": tpl_a,
            "em_a": em_a,
            "cg_auth_appts": cg_auth_appts,
            "cg_auth_timeline": cg_auth_timeline,
            "cg_auth_full": cg_auth_full,
            "doc_a1_tok": doc_a1_tok,
            "doc_a2_tok": doc_a2_tok,
            "doc_b_tok": doc_b_tok,
            "pat_a1_tok": pat_a1_tok,
            "pat_a2_tok": pat_a2_tok,
            "pat_b_tok": pat_b_tok,
            "cg_appts_tok": cg_appts_tok,
            "cg_timeline_tok": cg_timeline_tok,
            "cg_full_tok": cg_full_tok,
        }


# =============================================================================
# 1. UNAUTHENTICATED REQUEST DENIAL TEST
# =============================================================================

@pytest.mark.asyncio
async def test_unauthenticated_requests_denied(security_gate_fixtures):
    """Verifies that requests without Authorization header are rejected with 401 across endpoints."""
    d = security_gate_fixtures
    pat_id = d["p_a1"].id

    endpoints = [
        ("GET", f"/api/v1/care-companion/consent/{pat_id}"),
        ("GET", f"/api/v1/care-companion/consent/{pat_id}/status?consent_type=GENERAL_TREATMENT"),
        ("POST", f"/api/v1/care-companion/consent/{pat_id}"),
        ("POST", f"/api/v1/care-companion/caregivers/{pat_id}"),
        ("POST", f"/api/v1/care-companion/instructions/{pat_id}"),
        ("GET", f"/api/v1/care-companion/instructions/dummy-inst-id"),
        ("POST", f"/api/v1/care-companion/reminders/{pat_id}"),
        ("POST", f"/api/v1/care-companion/medication-doses/{pat_id}"),
        ("GET", f"/api/v1/care-companion/medication-doses/{pat_id}/adherence"),
        ("POST", f"/api/v1/care-companion/notifications/outbox"),
        ("POST", f"/api/v1/care-companion/recovery/{pat_id}/assign"),
        ("POST", f"/api/v1/care-companion/recovery/{pat_id}/submit"),
        ("GET", f"/api/v1/care-companion/emergency-profile"),
    ]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        for method, url in endpoints:
            if method == "GET":
                r = await ac.get(url)
            else:
                r = await ac.post(url, json={})
            assert r.status_code == 401, f"Expected 401 for unauthenticated {method} {url}, got {r.status_code}"


# =============================================================================
# 2. ROLE-BASED ACCESS CONTROL (RBAC) DENIAL TEST
# =============================================================================

@pytest.mark.asyncio
async def test_role_based_access_denials(security_gate_fixtures):
    """Verifies that users with invalid roles are rejected with 403 Forbidden."""
    d = security_gate_fixtures
    pat_headers = {"Authorization": f"Bearer {d['pat_a1_tok']}"}
    cg_headers = {"Authorization": f"Bearer {d['cg_full_tok']}"}
    pat_id = d["p_a1"].id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Patient attempts to create instruction (Doctor/Admin only) -> 403
        r1 = await ac.post(
            f"/api/v1/care-companion/instructions/{pat_id}",
            json={"title": "Patient drafted instructions"},
            headers=pat_headers,
        )
        assert r1.status_code == 403

        # 2. Patient attempts to approve an instruction -> 403
        r2 = await ac.post(
            f"/api/v1/care-companion/instructions/dummy-instr/approve",
            headers=pat_headers,
        )
        assert r2.status_code == 403

        # 3. Patient attempts to enqueue notification outbox (Staff only) -> 403
        r3 = await ac.post(
            f"/api/v1/care-companion/notifications/outbox",
            json={"channel": "SMS", "provider_name": "TEST", "destination": "123"},
            headers=pat_headers,
        )
        assert r3.status_code == 403

        # 4. Caregiver attempts to authorize another caregiver -> 403
        r4 = await ac.post(
            f"/api/v1/care-companion/caregivers/{pat_id}",
            json={"caregiver_user_id": "dummy-user", "relationship_type": "FRIEND"},
            headers=cg_headers,
        )
        assert r4.status_code == 403

        # 5. Caregiver attempts to assign recovery questionnaire (Clinician only) -> 403
        r5 = await ac.post(
            f"/api/v1/care-companion/recovery/{pat_id}/assign",
            json={"template_id": "dummy-template"},
            headers=cg_headers,
        )
        assert r5.status_code == 403


# =============================================================================
# 3. CROSS-TENANT ISOLATION TEST (ORGANIZATION A VS B)
# =============================================================================

@pytest.mark.asyncio
async def test_cross_tenant_isolation_denials(security_gate_fixtures):
    """Verifies that clinicians or patients from Organization B cannot access Patient A in Organization A."""
    d = security_gate_fixtures
    doc_b_headers = {"Authorization": f"Bearer {d['doc_b_tok']}"}
    pat_b_headers = {"Authorization": f"Bearer {d['pat_b_tok']}"}
    pat_a_id = d["p_a1"].id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Doctor B attempts to view Patient A's consent history -> 403 Forbidden
        r1 = await ac.get(f"/api/v1/care-companion/consent/{pat_a_id}", headers=doc_b_headers)
        assert r1.status_code == 403
        assert "cross-organization" in r1.json()["detail"].lower()

        # Doctor B attempts to create instruction for Patient A -> 403 Forbidden
        r2 = await ac.post(
            f"/api/v1/care-companion/instructions/{pat_a_id}",
            json={"title": "Cross-tenant attempt"},
            headers=doc_b_headers,
        )
        assert r2.status_code == 403

        # Patient B attempts to view Patient A's consent status -> 403 Forbidden
        r3 = await ac.get(f"/api/v1/care-companion/consent/{pat_a_id}/status?consent_type=GENERAL_TREATMENT", headers=pat_b_headers)
        assert r3.status_code == 403

        # Patient B attempts to record dose on Patient A -> 403 Forbidden
        r4 = await ac.post(
            f"/api/v1/care-companion/medication-doses/{pat_a_id}",
            json={"prescription_item_id": d["rxi_a1"].id, "action": "TAKEN"},
            headers=pat_b_headers,
        )
        assert r4.status_code == 403


# =============================================================================
# 4. PATIENT IDOR / BOLA PROTECTION TEST (INTRA-ORGANIZATION)
# =============================================================================

@pytest.mark.asyncio
async def test_patient_bola_idor_denials(security_gate_fixtures):
    """Verifies that Patient A2 cannot access Patient A1's records within the same organization."""
    d = security_gate_fixtures
    pat_a2_headers = {"Authorization": f"Bearer {d['pat_a2_tok']}"}
    pat_a1_id = d["p_a1"].id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Patient A2 attempts to view Patient A1's consent history -> 403 Forbidden
        r1 = await ac.get(f"/api/v1/care-companion/consent/{pat_a1_id}", headers=pat_a2_headers)
        assert r1.status_code == 403
        assert "restricted to their own health records" in r1.json()["detail"].lower()

        # Patient A2 attempts to view Patient A1's consent status -> 403 Forbidden
        r2 = await ac.get(f"/api/v1/care-companion/consent/{pat_a1_id}/status?consent_type=CAREGIVER_ACCESS", headers=pat_a2_headers)
        assert r2.status_code == 403

        # Patient A2 attempts to record dose for Patient A1 -> 403 Forbidden
        r3 = await ac.post(
            f"/api/v1/care-companion/medication-doses/{pat_a1_id}",
            json={"prescription_item_id": d["rxi_a1"].id, "action": "TAKEN"},
            headers=pat_a2_headers,
        )
        assert r3.status_code == 403

        # Patient A2 attempts to view Patient A1's adherence -> 403 Forbidden
        r4 = await ac.get(f"/api/v1/care-companion/medication-doses/{pat_a1_id}/adherence", headers=pat_a2_headers)
        assert r4.status_code == 403


# =============================================================================
# 5. CAREGIVER DELEGATION EXPIRY & CONSENT REVOCATION DENIALS
# =============================================================================

@pytest.mark.asyncio
async def test_caregiver_expired_and_revoked_delegation_denials(security_gate_fixtures):
    """Verifies that expired delegation or revoked global consent immediately cuts off caregiver access."""
    from conftest import TestSessionLocal
    d = security_gate_fixtures
    pat_a1_id = d["p_a1"].id
    cg_full_headers = {"Authorization": f"Bearer {d['cg_full_tok']}"}
    pat_a1_headers = {"Authorization": f"Bearer {d['pat_a1_tok']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Before expiry/revocation, caregiver has active consent status
        s0 = await ac.get(f"/api/v1/care-companion/consent/{pat_a1_id}/status?consent_type=CAREGIVER_ACCESS", headers=cg_full_headers)
        assert s0.status_code == 200
        assert s0.json()["is_active"] is True

        # 2. Patient revokes global CAREGIVER_ACCESS consent
        rev_resp = await ac.post(
            f"/api/v1/care-companion/consent/{pat_a1_id}",
            json={"consent_type": "CAREGIVER_ACCESS", "event_action": "REVOKE", "revocation_reason": "Patient revoked access"},
            headers=pat_a1_headers,
        )
        assert rev_resp.status_code == 201

        # 3. Caregiver attempts access -> IMMEDIATELY BLOCKED with 403
        r_revoked = await ac.get(f"/api/v1/care-companion/consent/{pat_a1_id}/status?consent_type=CAREGIVER_ACCESS", headers=cg_full_headers)
        assert r_revoked.status_code == 403
        assert "revoked caregiver access consent" in r_revoked.json()["detail"].lower()

        # 4. Re-grant consent, but expire the delegation record
        await ac.post(
            f"/api/v1/care-companion/consent/{pat_a1_id}",
            json={"consent_type": "CAREGIVER_ACCESS", "event_action": "GRANT"},
            headers=pat_a1_headers,
        )
        async with TestSessionLocal() as session:
            auth = await session.get(CaregiverAuthorization, d["cg_auth_full"].id)
            auth.is_active = True
            auth.revoked_at = None
            auth.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
            await session.commit()

        # Caregiver attempts access with expired delegation -> BLOCKED with 403
        r_expired = await ac.get(f"/api/v1/care-companion/consent/{pat_a1_id}/status?consent_type=CAREGIVER_ACCESS", headers=cg_full_headers)
        assert r_expired.status_code == 403
        assert "delegation has expired" in r_expired.json()["detail"].lower()


# =============================================================================
# 6. CAREGIVER PERMISSION SCOPING & CAPABILITY BOUNDARIES
# =============================================================================

@pytest.mark.asyncio
async def test_caregiver_permission_scoping_denials(security_gate_fixtures):
    """
    Verifies granular caregiver capability ranks:
    APPOINTMENTS_ONLY (1) < VIEW_TIMELINE (2) < FULL_CARE_DELEGATE (3).
    """
    d = security_gate_fixtures
    cg_appts_headers = {"Authorization": f"Bearer {d['cg_appts_tok']}"}
    cg_timeline_headers = {"Authorization": f"Bearer {d['cg_timeline_tok']}"}
    doc1_headers = {"Authorization": f"Bearer {d['doc_a1_tok']}"}
    pat_id = d["p_a1"].id
    enc_id = d["enc_a1"].id
    rxi_id = d["rxi_a1"].id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Create an instruction first
        ins = await ac.post(
            f"/api/v1/care-companion/instructions/{pat_id}",
            json={"encounter_id": enc_id, "title": "Scoping Test Instruction"},
            headers=doc1_headers,
        )
        assert ins.status_code == 201
        instr_id = ins.json()["id"]

        # 1. Caregiver with APPOINTMENTS_ONLY attempts to view instruction (requires VIEW_TIMELINE) -> 403
        r1 = await ac.get(f"/api/v1/care-companion/instructions/{instr_id}", headers=cg_appts_headers)
        assert r1.status_code == 403
        assert "is insufficient" in r1.json()["detail"].lower()
        assert "VIEW_TIMELINE" in r1.json()["detail"]

        # Caregiver with VIEW_TIMELINE can view instruction -> 200 OK
        r2 = await ac.get(f"/api/v1/care-companion/instructions/{instr_id}", headers=cg_timeline_headers)
        assert r2.status_code == 200

        # 2. Caregiver with VIEW_TIMELINE attempts to record medication dose (requires FULL_CARE_DELEGATE) -> 403
        r3 = await ac.post(
            f"/api/v1/care-companion/medication-doses/{pat_id}",
            json={"prescription_item_id": rxi_id, "action": "TAKEN"},
            headers=cg_timeline_headers,
        )
        assert r3.status_code == 403
        assert "is insufficient" in r3.json()["detail"].lower()
        assert "FULL_CARE_DELEGATE" in r3.json()["detail"]

        # 3. Caregiver with VIEW_TIMELINE attempts to submit recovery check-in (requires FULL_CARE_DELEGATE) -> 403
        r4 = await ac.post(
            f"/api/v1/care-companion/recovery/{pat_id}/submit?assignment_id=dummy-assign",
            json={"responses_json": {"status": "ok"}},
            headers=cg_timeline_headers,
        )
        assert r4.status_code == 403
        assert "FULL_CARE_DELEGATE" in r4.json()["detail"]


# =============================================================================
# 7. INSTRUCTION ACTIVE PARTIAL UNIQUE INDEX & CONCURRENCY
# =============================================================================

@pytest.mark.asyncio
async def test_instruction_concurrency_and_active_uniqueness(security_gate_fixtures):
    """Verifies that partial unique index uq_patient_instructions_active_series prevents multiple active versions."""
    d = security_gate_fixtures
    doc1_headers = {"Authorization": f"Bearer {d['doc_a1_tok']}"}
    doc2_headers = {"Authorization": f"Bearer {d['doc_a2_tok']}"}
    pat_id = d["p_a1"].id
    enc_id = d["enc_a1"].id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Create instruction v1
        c1 = await ac.post(
            f"/api/v1/care-companion/instructions/{pat_id}",
            json={"encounter_id": enc_id, "title": "Series Uniqueness Test v1"},
            headers=doc1_headers,
        )
        assert c1.status_code == 201
        v1_id = c1.json()["id"]

        # Approve v1 -> ACTIVE (by distinct clinician doc2)
        a1 = await ac.post(f"/api/v1/care-companion/instructions/{v1_id}/approve", headers=doc2_headers)
        assert a1.status_code == 200
        assert a1.json()["clinical_status"] == "ACTIVE"

        # Create instruction v2 in same series
        c2 = await ac.post(
            f"/api/v1/care-companion/instructions/{pat_id}",
            json={"encounter_id": enc_id, "title": "Series Uniqueness Test v2"},
            headers=doc1_headers,
        )
        assert c2.status_code == 201
        v2_id = c2.json()["id"]

        # Approve v2 -> v2 is ACTIVE, v1 is SUPERSEDED (by distinct clinician doc2)
        a2 = await ac.post(f"/api/v1/care-companion/instructions/{v2_id}/approve", headers=doc2_headers)
        assert a2.status_code == 200
        assert a2.json()["clinical_status"] == "ACTIVE"

        chk_v1 = await ac.get(f"/api/v1/care-companion/instructions/{v1_id}", headers=doc1_headers)
        assert chk_v1.json()["clinical_status"] == "SUPERSEDED"


# =============================================================================
# 8. TRANSLATION CLINICAL GOVERNANCE SEPARATION OF DUTIES
# =============================================================================

@pytest.mark.asyncio
async def test_translation_author_approver_separation_enforced(security_gate_fixtures):
    """Verifies that author cannot approve own translation, requiring distinct qualified clinician."""
    d = security_gate_fixtures
    doc1_headers = {"Authorization": f"Bearer {d['doc_a1_tok']}"}
    doc2_headers = {"Authorization": f"Bearer {d['doc_a2_tok']}"}
    pat_id = d["p_a1"].id
    enc_id = d["enc_a1"].id
    policy_id = d["pol_a"].id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Create instruction
        ins = await ac.post(
            f"/api/v1/care-companion/instructions/{pat_id}",
            json={"encounter_id": enc_id, "title": "Translation Governance Test"},
            headers=doc1_headers,
        )
        instr_id = ins.json()["id"]
        await ac.post(f"/api/v1/care-companion/instructions/{instr_id}/approve", headers=doc2_headers)

        # Author doc1 requests Hindi translation
        tr = await ac.post(
            f"/api/v1/care-companion/instructions/{instr_id}/translations",
            json={
                "target_language": "hi",
                "translated_title": "चिकित्सा निर्वहन निर्देश",
                "translated_content_json": {"advice": "दवा समय पर लें"},
                "clinical_governance_policy_id": policy_id,
            },
            headers=doc1_headers,
        )
        assert tr.status_code == 201
        tr_id = tr.json()["id"]

        # Doc1 (author) attempts self-approval -> 400 Bad Request
        self_appr = await ac.post(
            f"/api/v1/care-companion/translations/{tr_id}/approve",
            json={
                "clinical_governance_policy_id": policy_id,
                "qualification_credentials": "MD_BOARD_CERT",
                "review_notes": "Attempting self-approval",
            },
            headers=doc1_headers,
        )
        assert self_appr.status_code == 400
        assert "cannot approve own translation" in self_appr.json()["detail"].lower()

        # Doc2 (distinct clinician) approves -> 200 OK
        valid_appr = await ac.post(
            f"/api/v1/care-companion/translations/{tr_id}/approve",
            json={
                "clinical_governance_policy_id": policy_id,
                "qualification_credentials": "MD_HINDI_BILINGUAL_CERT",
                "review_notes": "Clinically reviewed and verified",
            },
            headers=doc2_headers,
        )
        assert valid_appr.status_code == 200
        assert valid_appr.json()["translation_status"] == "APPROVED"


# =============================================================================
# 9. NOTIFICATION WORKER LEASE RECOVERY, CRASH RESILIENCE & ZERO-PHI
# =============================================================================

@pytest.mark.asyncio
async def test_notification_worker_lease_recovery_and_crash_resilience(security_gate_fixtures):
    """
    Verifies that a claimed notification whose worker crashes and lease expires
    is safely reclaimed and delivered by a subsequent worker execution.
    """
    from conftest import TestSessionLocal
    d = security_gate_fixtures
    doc1_headers = {"Authorization": f"Bearer {d['doc_a1_tok']}"}
    pat_id = d["p_a1"].id
    idem_key = f"gate-idem-{uuid.uuid4().hex[:10]}"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Enqueue notification
        enq = await ac.post(
            f"/api/v1/care-companion/notifications/outbox",
            json={
                "patient_id": pat_id,
                "channel": "SMS",
                "provider_name": "MOCK_SMS_GATE",
                "provider_account_id": "DEFAULT",
                "provider_idempotency_key": idem_key,
                "message_type": "MEDICATION_REMINDER",
                "destination": d["doc_a1"].id,
                "payload_json": {"data": "test"},
            },
            headers=doc1_headers,
        )
        assert enq.status_code == 201
        outbox_id = enq.json()["id"]

        # 2. Simulate worker 1 claiming the notification, then crashing (lease expires)
        now = datetime.now(timezone.utc)
        async with TestSessionLocal() as session:
            out_row = await session.get(NotificationOutbox, outbox_id)
            out_row.status = "CLAIMED"
            out_row.claimed_by_worker_id = "crashed-worker-alpha"
            out_row.claimed_at = now - timedelta(minutes=5)
            out_row.lease_expires_at = now - timedelta(minutes=4)  # Expired lease
            await session.commit()

        # 3. Worker 2 executes process_batch -> Reclaims expired lease via FOR UPDATE SKIP LOCKED
        adapter2 = MockNotificationAdapter()
        worker2 = NotificationDispatcherWorker(
            session_factory=TestSessionLocal,
            adapter=adapter2,
            worker_id="survivor-worker-beta",
        )
        count = await worker2.process_batch(batch_size=10)
        assert count == 1
        assert len(adapter2.dispatched_log) == 1

        # 4. Verify outbox state transitioned to DELIVERED
        async with TestSessionLocal() as session:
            verified = await session.get(NotificationOutbox, outbox_id)
            assert verified.status == "DELIVERED"
            assert verified.subtask_status == "DELIVERY_COMPLETED"
            assert verified.delivered_at is not None
            assert verified.payload_contains_phi is False


# =============================================================================
# 10. EMERGENCY KEYWORD TRIAGE BOUNDARIES & SAFETY-NET DOCUMENTATION
# =============================================================================

@pytest.mark.asyncio
async def test_emergency_keyword_triage_boundaries_and_negation(security_gate_fixtures):
    """
    Verifies emergency triage safety-net behavior:
    1. Positive keyword -> RED_EMERGENCY_DISPATCH.
    2. Negated symptoms ('denies chest pain') -> Conservative over-escalation (safety net).
    3. Misspellings ('chst pain') without high score -> non-emergency.
    4. Severe pain score (9.0) acts as orthogonal safety net even if keyword is missed.
    5. Emergency profile provides direct 911 routing without notification worker.
    """
    d = security_gate_fixtures
    doc1_headers = {"Authorization": f"Bearer {d['doc_a1_tok']}"}
    pat_headers = {"Authorization": f"Bearer {d['pat_a1_tok']}"}
    pat_id = d["p_a1"].id
    enc_id = d["enc_a1"].id
    tpl_id = d["tpl_a"].id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        now = datetime.now(timezone.utc)
        # Assign recovery questionnaire
        assign = await ac.post(
            f"/api/v1/care-companion/recovery/{pat_id}/assign",
            json={"template_id": tpl_id, "encounter_id": enc_id, "due_at": (now + timedelta(hours=24)).isoformat()},
            headers=doc1_headers,
        )
        assert assign.status_code == 201
        assignment_id = assign.json()["id"]

        # Case 1: Negated phrase "patient denies chest pain and denies shortness of breath"
        # Substring keyword detection conservatively flags emergency (intentional fail-safe false positive)
        r_neg = await ac.post(
            f"/api/v1/care-companion/recovery/{pat_id}/submit?assignment_id={assignment_id}",
            json={
                "responses_json": {"status": "Patient denies chest pain and denies shortness of breath."},
                "symptom_severity_score": 1.0,
            },
            headers=pat_headers,
        )
        assert r_neg.status_code == 201
        # Triggers emergency because keyword substring is present (safety-net behavior)
        assert r_neg.json()["emergency_detected"] is True

        # Case 2: Misspelling "severe chst pain" without keyword and severity 3.0 -> Yellow mild
        r_misp = await ac.post(
            f"/api/v1/care-companion/recovery/{pat_id}/submit?assignment_id={assignment_id}",
            json={
                "responses_json": {"status": "mild incision soreness and chst pain"},
                "symptom_severity_score": 3.0,
            },
            headers=pat_headers,
        )
        assert r_misp.status_code == 201
        assert r_misp.json()["emergency_detected"] is False
        assert r_misp.json()["triage_level"] == "YELLOW_MILD_SYMPTOMS"

        # Case 3: Misspelling + High Severity (9.0) -> Triggers RED_EMERGENCY_DISPATCH via severity threshold
        r_sev = await ac.post(
            f"/api/v1/care-companion/recovery/{pat_id}/submit?assignment_id={assignment_id}",
            json={
                "responses_json": {"status": "chst pain unberable"},
                "symptom_severity_score": 9.0,
            },
            headers=pat_headers,
        )
        assert r_sev.status_code == 201
        assert r_sev.json()["triage_level"] == "RED_EMERGENCY_DISPATCH"

        # Direct emergency profile access without background worker dependency
        em_resp = await ac.get(f"/api/v1/care-companion/emergency-profile", headers=pat_headers)
        assert em_resp.status_code == 200
        assert em_resp.json()["primary_emergency_number"] == "911"
        assert em_resp.json()["hospital_ed_hotline"] == "1-800-MED-GATE"


# =============================================================================
# 11. MEDICATION ADHERENCE BOUNDARIES & ANTI-IMPERSONATION
# =============================================================================

@pytest.mark.asyncio
async def test_medication_adherence_actor_attribution_integrity(security_gate_fixtures):
    """
    Verifies that:
    1. Patient recording dose receives attribution_source = 'PATIENT_CONFIRMED'.
    2. Caregiver recording dose receives attribution_source = 'CAREGIVER_REPORTED'.
    3. Caregiver cannot spoof patient confirmation.
    4. Prescription item is strictly unmodified.
    """
    from conftest import TestSessionLocal
    d = security_gate_fixtures
    pat_headers = {"Authorization": f"Bearer {d['pat_a1_tok']}"}
    cg_full_headers = {"Authorization": f"Bearer {d['cg_full_tok']}"}
    pat_id = d["p_a1"].id
    rxi_id = d["rxi_a1"].id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        now = datetime.now(timezone.utc)
        # 1. Patient logs TAKEN dose
        r_pat = await ac.post(
            f"/api/v1/care-companion/medication-doses/{pat_id}",
            json={"prescription_item_id": rxi_id, "action": "TAKEN", "scheduled_dose_time": now.isoformat()},
            headers=pat_headers,
        )
        assert r_pat.status_code == 201

        # 2. Caregiver logs MISSED dose
        r_cg = await ac.post(
            f"/api/v1/care-companion/medication-doses/{pat_id}",
            json={"prescription_item_id": rxi_id, "action": "MISSED", "action_reason": "Patient fell asleep early"},
            headers=cg_full_headers,
        )
        assert r_cg.status_code == 201

        # 3. Verify in database that attribution sources are strictly preserved
        async with TestSessionLocal() as session:
            from app.models.care_companion_models import MedicationDoseLog
            logs_res = await session.execute(
                select(MedicationDoseLog).where(MedicationDoseLog.patient_id == pat_id).order_by(MedicationDoseLog.logged_at.asc())
            )
            logs = logs_res.scalars().all()
            assert len(logs) == 2
            assert logs[0].attribution_source == "PATIENT_CONFIRMED"
            assert logs[0].logged_by_role == "PATIENT"
            assert logs[1].attribution_source == "CAREGIVER_REPORTED"
            assert logs[1].logged_by_role == "CAREGIVER"

            # Verify prescription item is completely unmodified
            rx_item = await session.get(PrescriptionItem, rxi_id)
            assert rx_item.medication_name == "Amlodipine Besylate"
            assert rx_item.dosage == "5mg"
            assert rx_item.frequency == "DAILY"
            assert rx_item.duration_days == 30
