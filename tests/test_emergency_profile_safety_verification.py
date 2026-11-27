"""
MediVora Phase 4 — Task 1: Core Safety, Defect Remediation & Test Isolation Suite
Verifies:
1. Emergency Profile Defaults: Zero hardcoded emergency numbers (no default 911),
   explicit jurisdiction configuration, and verified number-free emergency fallback directives.
2. Number-Free Emergency Fallback: Inactive, unconfigured, or service-fail profiles return
   "In case of a medical emergency, seek urgent medical care immediately or contact your local emergency services."
3. Scoring Semantics & Cross-Misuse Prevention:
   - Educational comprehension score strictly in [0.0, 1.0] (<0.70 triggers nursing review).
   - Recovery symptom severity score strictly in [0.0, 10.0] (>=8.0 is an unvalidated internal escalation heuristic).
   - Cross-workflow score misuse is rejected with ValueError.
4. Test Data Isolation & Cleanup: Test fixtures cleanly remove generated entities on teardown.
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
    HospitalEmergencyProfile, PatientInstruction, CareEscalation,
    RecoveryQuestionnaireTemplate, RecoveryCheckinAssignment,
    PatientUnderstandingCheck, RecoveryCheckinSubmission,
)
from app.services.care_companion_service import CareCompanionService
from conftest import TestSessionLocal


NUMBER_FREE_DIRECTIVE = (
    "In case of a medical emergency, seek urgent medical care immediately or contact your local emergency services."
)


@pytest_asyncio.fixture
async def emergency_test_setup(init_test_db):
    """Provisions isolated test organization and user, with verified teardown."""
    unique_id = uuid.uuid4().hex[:6]
    now = datetime.now(timezone.utc)
    org_id = f"org-em-test-{unique_id}"
    doc_id = f"usr-doc-em-{unique_id}"

    async with TestSessionLocal() as session:
        org = Organization(
            id=org_id,
            name=f"Emergency Safety Hospital {unique_id}",
            license_number=f"LIC-EM-{unique_id}",
        )
        doctor = User(
            id=doc_id,
            organization_id=org_id,
            email=f"doc_em_{unique_id}@hospital.org",
            hashed_password=hash_password("DocPass123!"),
            full_name="Dr. Emergency Safety",
            role="DOCTOR",
            is_active=True,
        )
        session.add_all([org, doctor])
        await session.commit()

    token, _ = create_access_token(subject=doc_id)

    yield {
        "org_id": org_id,
        "doc_id": doc_id,
        "token": token,
        "unique_id": unique_id,
    }

    # Safe Fixture Teardown: Clean up test organization and user
    async with TestSessionLocal() as session:
        await session.execute(delete(RecoveryCheckinSubmission).where(RecoveryCheckinSubmission.organization_id == org_id))
        await session.execute(delete(CareEscalation).where(CareEscalation.organization_id == org_id))
        await session.execute(delete(RecoveryCheckinAssignment).where(RecoveryCheckinAssignment.organization_id == org_id))
        await session.execute(delete(RecoveryQuestionnaireTemplate).where(RecoveryQuestionnaireTemplate.organization_id == org_id))
        await session.execute(delete(PatientUnderstandingCheck).where(PatientUnderstandingCheck.organization_id == org_id))
        await session.execute(delete(PatientInstruction).where(PatientInstruction.organization_id == org_id))
        await session.execute(delete(Patient).where(Patient.organization_id == org_id))
        await session.execute(delete(HospitalEmergencyProfile).where(HospitalEmergencyProfile.organization_id == org_id))
        await session.execute(delete(AuditLog).where(AuditLog.organization_id == org_id))
        await session.execute(delete(User).where(User.organization_id == org_id))
        await session.execute(delete(Organization).where(Organization.id == org_id))
        await session.commit()


@pytest.mark.asyncio
async def test_active_configured_profile(emergency_test_setup):
    """Case 1: Fully configured active profile returns verified emergency hotline with zero hardcoded 911 assumptions."""
    d = emergency_test_setup
    headers = {"Authorization": f"Bearer {d['token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Create explicit, verified active profile (e.g. India Telangana 112/108)
        put_res = await ac.put(
            "/api/v1/care-companion/emergency-profile",
            headers=headers,
            json={
                "jurisdiction_code": "IN-TS",
                "primary_emergency_number": "112",
                "ambulance_dispatch_number": "108",
                "hospital_ed_hotline": "+91-40-2360-7777",
                "er_routing_path": "ED_TRIAGE_DESK",
                "is_active": True,
            },
        )
        assert put_res.status_code == 200
        data = put_res.json()
        assert data["jurisdiction_code"] == "IN-TS"
        assert data["primary_emergency_number"] == "112"
        assert data["ambulance_dispatch_number"] == "108"
        assert data["hospital_ed_hotline"] == "+91-40-2360-7777"
        assert data["is_active"] is True
        # Verify NO hardcoded 911 in response
        assert "911" not in str(data)


@pytest.mark.asyncio
async def test_inactive_profile_triggers_number_free_fallback(emergency_test_setup):
    """Case 2: When profile is inactive (is_active=False), system mandates number-free fallback directive."""
    d = emergency_test_setup
    headers = {"Authorization": f"Bearer {d['token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Deactivate profile
        put_res = await ac.put(
            "/api/v1/care-companion/emergency-profile",
            headers=headers,
            json={
                "jurisdiction_code": "IN-TS",
                "is_active": False,
            },
        )
        assert put_res.status_code == 200
        data = put_res.json()
        assert data["is_active"] is False

        # Query profile and verify number-free fallback is present in banners
        get_res = await ac.get("/api/v1/care-companion/emergency-profile", headers=headers)
        assert get_res.status_code == 200
        get_data = get_res.json()
        assert get_data["is_active"] is False
        assert NUMBER_FREE_DIRECTIVE in get_data["localized_emergency_banners_json"]["en"]


@pytest.mark.asyncio
async def test_unconfigured_profile_default_safeguard(emergency_test_setup):
    """Case 3: Organization with no existing profile safely defaults to inactive, number-free fallback."""
    d = emergency_test_setup
    headers = {"Authorization": f"Bearer {d['token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        get_res = await ac.get("/api/v1/care-companion/emergency-profile", headers=headers)
        assert get_res.status_code == 200
        data = get_res.json()
        assert data["organization_id"] == d["org_id"]
        assert data["is_active"] is False
        assert data["jurisdiction_code"] == "UNCONFIGURED"
        # Zero hardcoded emergency numbers
        assert "911" not in (data.get("primary_emergency_number") or "")
        # Number-free fallback directive present in all languages
        assert NUMBER_FREE_DIRECTIVE in data["localized_emergency_banners_json"]["en"]
        assert "चिकित्सीय आपात स्थिति" in data["localized_emergency_banners_json"]["hi"]
        assert "వైద్య అత్యవసర" in data["localized_emergency_banners_json"]["te"]


@pytest.mark.asyncio
async def test_unauthenticated_emergency_config_denied(emergency_test_setup):
    """Case 4: Emergency profile cannot be updated without proper doctor/admin authorization."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        put_res = await ac.put(
            "/api/v1/care-companion/emergency-profile",
            json={"jurisdiction_code": "US-CA"},
        )
        assert put_res.status_code in (401, 403)


@pytest.mark.asyncio
async def test_service_resilience_number_free_fallback():
    """Case 5: Fail-safe fallback provides verified in-memory guidance even if DB/profile service fails."""
    fallback = CareCompanionService.get_number_free_fallback_profile(organization_id="org-failed-db")
    assert fallback["organization_id"] == "org-failed-db"
    assert fallback["is_active"] is False
    assert fallback["primary_emergency_number"] is None
    assert fallback["jurisdiction_code"] == "UNCONFIGURED"
    assert NUMBER_FREE_DIRECTIVE in fallback["localized_emergency_banners_json"]["en"]
    assert "911" not in str(fallback)


@pytest.mark.asyncio
async def test_scoring_boundary_and_cross_misuse_prevention(emergency_test_setup):
    """
    Case 6: Verifies strict semantic separation between:
    - Educational comprehension score (0.0 - 1.0 scale)
    - Recovery symptom severity score (0.0 - 10.0 scale, unvalidated escalation heuristic)
    Rejects out-of-bounds scores and cross-misuse attempts.
    """
    d = emergency_test_setup
    now = datetime.now(timezone.utc)
    org_id = d["org_id"]
    doc_id = d["doc_id"]

    async with TestSessionLocal() as session:
        # Create test patient and instruction
        pat = Patient(
            id=f"p-score-{d['unique_id']}",
            organization_id=org_id,
            mrn=f"MRN-SC-{d['unique_id']}",
            first_name="ScoreTest",
            last_name="Patient",
            gender="FEMALE",
            date_of_birth="1985-05-20",
            created_at=now,
        )
        session.add(pat)
        await session.flush()

        instr = await CareCompanionService.create_instruction(
            session=session,
            organization_id=org_id,
            patient_id=pat.id,
            encounter_id=None,
            title="Post-op Recovery",
            clinical_summary_plain="Post-operative recovery instructions",
            structured_action_plan_json={"diet": "soft food"},
            red_flag_warnings_json={"warning": "Severe chest pain or difficulty breathing"},
            emergency_instructions_plain="In case of emergency seek urgent care",
            author_user_id=doc_id,
        )
        tpl = RecoveryQuestionnaireTemplate(
            id=f"tpl-score-{d['unique_id']}",
            organization_id=org_id,
            template_code=f"POST_OP_SCORE_{d['unique_id']}",
            title="General Recovery Survey",
            specialty="POST_SURGICAL",
            questions_json=[{"id": "q1", "text": "Rate your symptom severity from 0 to 10"}],
            escalations_config_json={"critical_threshold": 8.0},
            is_active=True,
            created_at=now,
        )
        session.add(tpl)
        await session.flush()

        asgn = RecoveryCheckinAssignment(
            id=f"asgn-score-{d['unique_id']}",
            organization_id=org_id,
            patient_id=pat.id,
            template_id=tpl.id,
            assigned_by_user_id=doc_id,
            cadence_hours=24,
            status="ACTIVE",
            next_due_at=now,
            created_at=now,
        )
        session.add(asgn)
        await session.commit()

        # 1. Test comprehension score: passing 8.0 (symptom severity scale) must FAIL with ValueError
        with pytest.raises(ValueError) as exc_info:
            await CareCompanionService.record_understanding_check(
                session=session,
                organization_id=org_id,
                patient_id=pat.id,
                instruction_id=instr.id,
                actor_user_id=doc_id,
                actor_role="PATIENT",
                questions_json={"domain": "MEDICATIONS"},
                responses_json={"answer": "Understood"},
                comprehension_score=8.0,  # Invalid: 8.0 belongs to recovery symptom scale, not comprehension!
            )
        assert "Invalid comprehension_score" in str(exc_info.value)
        assert "must be in range [0.0, 1.0]" in str(exc_info.value)

        # 2. Test comprehension score: valid score 0.65 (< 0.70) triggers COMPREHENSION_DEFICIT
        check, esc = await CareCompanionService.record_understanding_check(
            session=session,
            organization_id=org_id,
            patient_id=pat.id,
            instruction_id=instr.id,
            actor_user_id=doc_id,
            actor_role="PATIENT",
            questions_json={"domain": "MEDICATIONS"},
            responses_json={"answer": "Somewhat unclear"},
            comprehension_score=0.65,
        )
        assert check.overall_status == "ASSISTANCE_REQUESTED"
        assert esc is not None
        assert esc.escalation_type == "COMPREHENSION_DEFICIT"
        assert esc.assigned_role == "NURSING_NAVIGATOR"

        # 3. Test recovery symptom score: passing 15.0 must FAIL with ValueError
        with pytest.raises(ValueError) as exc_info:
            await CareCompanionService.submit_recovery_checkin(
                session=session,
                organization_id=org_id,
                patient_id=pat.id,
                assignment_id=asgn.id,
                submitted_by_user_id=doc_id,
                submitted_by_role="PATIENT",
                answers_json={"symptom_severity_score": 15.0},
            )
        assert "Invalid symptom_severity_score" in str(exc_info.value)
        assert "must be in range [0.0, 10.0]" in str(exc_info.value)

        # 4. Test recovery symptom score: score >= 8.0 triggers unvalidated escalation heuristic
        sub, rec_esc = await CareCompanionService.submit_recovery_checkin(
            session=session,
            organization_id=org_id,
            patient_id=pat.id,
            assignment_id=asgn.id,
            submitted_by_user_id=doc_id,
            submitted_by_role="PATIENT",
            answers_json={"symptom_severity_score": 8.5},
        )
        assert sub.triage_outcome == "RED_EMERGENCY_DISPATCH"
        assert rec_esc is not None
        assert rec_esc.escalation_type == "SYMPTOM_ELEVATION"
        assert rec_esc.severity == "HIGH"
        assert "Unvalidated symptom escalation heuristic" in rec_esc.reason_summary

        # Cleanup test entities
        await session.execute(delete(RecoveryCheckinSubmission).where(RecoveryCheckinSubmission.organization_id == org_id))
        await session.execute(delete(CareEscalation).where(CareEscalation.organization_id == org_id))
        await session.execute(delete(PatientUnderstandingCheck).where(PatientUnderstandingCheck.organization_id == org_id))
        await session.execute(delete(RecoveryCheckinAssignment).where(RecoveryCheckinAssignment.organization_id == org_id))
        await session.execute(delete(RecoveryQuestionnaireTemplate).where(RecoveryQuestionnaireTemplate.organization_id == org_id))
        await session.execute(delete(PatientInstruction).where(PatientInstruction.organization_id == org_id))
        await session.execute(delete(Patient).where(Patient.organization_id == org_id))
        await session.commit()
