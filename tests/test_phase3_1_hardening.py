"""
MediVora AI — Phase 3.1 Security & Operational Resilience Hardening Suite
Validates BOLA/IDOR fixes, caregiver delegation & consent scoping, refresh token revocation/rotation,
auth rate limiting, production secret validation, SQL echo / log PHI suppression, concurrency locks,
alert deduplication, and atomic rollback when notifications/events fail.
"""

import asyncio
import base64
import json
import pytest
import pytest_asyncio
from datetime import datetime, timezone, timedelta
from httpx import AsyncClient, ASGITransport
from sqlalchemy import func
from sqlalchemy.future import select

from app.main import app
from app.core.config import Settings, settings
from app.core.rate_limiter import auth_rate_limiter
from app.core.security import hash_password, create_access_token, decode_token
from app.models.all_models import (
    Organization, User, Patient, Encounter, ClinicalNote, VitalSign,
    Appointment, LabOrder, AuditLog, HospitalEvent, WorkflowTask,
    SafetySurveillanceAlert, PendingResultFollowUp,
    CaregiverAuthorization, PatientConsentRecord,
)
from app.services.patient_journey_service import (
    PatientJourneyService,
    NotificationDeliveryError,
)
from app.services.sentinel_service import SentinelHospitalService


@pytest_asyncio.fixture(loop_scope="function")
async def hardening_fixtures(init_test_db):
    from conftest import TestSessionLocal

    auth_rate_limiter.reset()
    try:
        async with TestSessionLocal() as session:
            org1 = Organization(id="org-h1", name="Alpha General Hospital", license_number="HOSP-H1")
            org2 = Organization(id="org-h2", name="Beta Medical Clinic", license_number="HOSP-H2")
            session.add_all([org1, org2])
            await session.flush()

            doc1 = User(
                id="h-doc-1", organization_id=org1.id, email="doc1@alpha.medivora.com",
                hashed_password=hash_password("Doctor@123"), full_name="Dr. Alpha One", role="DOCTOR", is_active=True
            )
            doc2 = User(
                id="h-doc-2", organization_id=org2.id, email="doc2@beta.medivora.com",
                hashed_password=hash_password("Doctor@123"), full_name="Dr. Beta Two", role="DOCTOR", is_active=True
            )
            lab1 = User(
                id="h-lab-1", organization_id=org1.id, email="lab1@alpha.medivora.com",
                hashed_password=hash_password("LabTech@123"), full_name="Lab Alpha", role="LAB_TECH", is_active=True
            )
            pat1_user = User(
                id="h-pat-u1", organization_id=org1.id, email="pat1@alpha.medivora.com",
                hashed_password=hash_password("Patient@123"), full_name="Meera Krishnan", role="PATIENT", is_active=True
            )
            cg_user = User(
                id="h-cg-u1", organization_id=org1.id, email="cg1@alpha.medivora.com",
                hashed_password=hash_password("Caregiver@123"), full_name="Arjun Krishnan", role="CAREGIVER", is_active=True
            )
            session.add_all([doc1, doc2, lab1, pat1_user, cg_user])
            await session.flush()

            pat1 = Patient(
                id="h-pat-1", organization_id=org1.id, user_id=pat1_user.id, mrn="MRN-H-001",
                first_name="Meera", last_name="Krishnan", date_of_birth="1980-04-12", gender="FEMALE",
                allergy_status="KNOWN_ALLERGY"
            )
            pat2 = Patient(
                id="h-pat-2", organization_id=org1.id, mrn="MRN-H-002",
                first_name="Vikram", last_name="Das", date_of_birth="1975-09-02", gender="MALE"
            )
            session.add_all([pat1, pat2])
            await session.flush()

            now = datetime.now(timezone.utc)
            enc1 = Encounter(
                id="h-enc-1", organization_id=org1.id, patient_id=pat1.id, doctor_id=doc1.id,
                encounter_type="OUTPATIENT", status="IN_PROGRESS", chief_complaint="Routine review",
                started_at=now - timedelta(hours=2)
            )
            session.add(enc1)
            await session.flush()

            session.add(ClinicalNote(
                id="h-cn-1", encounter_id=enc1.id,
                subjective="SECRET_SOAP_TEXT_DO_NOT_EXPOSE_TO_CAREGIVER",
                objective="Objective exam normal", assessment="Stable", plan="Continue therapy"
            ))
            session.add(VitalSign(
                id="h-vs-1", patient_id=pat1.id, encounter_id=enc1.id,
                systolic_bp=122, diastolic_bp=80, heart_rate=74, recorded_at=now - timedelta(hours=1)
            ))
            appt1 = Appointment(
                id="h-appt-1", organization_id=org1.id, patient_id=pat1.id, doctor_id=doc1.id,
                scheduled_start=now + timedelta(days=1), scheduled_end=now + timedelta(days=1, hours=1),
                status="SCHEDULED", reason_for_visit="Follow up"
            )
            appt2 = Appointment(
                id="h-appt-2", organization_id=org1.id, patient_id=pat2.id, doctor_id=doc1.id,
                scheduled_start=now + timedelta(days=2), scheduled_end=now + timedelta(days=2, hours=1),
                status="SCHEDULED", reason_for_visit="Other patient visit"
            )
            lo1 = LabOrder(
                id="h-lo-1", organization_id=org1.id, patient_id=pat1.id, encounter_id=enc1.id,
                ordered_by=doc1.id, specimen_type="Blood", status="COMPLETED", priority="URGENT"
            )
            wt1 = WorkflowTask(
                id="h-wt-1", organization_id=org1.id, patient_id=pat1.id, encounter_id=enc1.id,
                workflow_type="DISCHARGE_PIPELINE", stage="PHARMACY_CLEARANCE",
                title="Verify Anticoagulant Counseling", status="PENDING",
                assigned_role="DOCTOR", assigned_user_id=doc1.id, sla_minutes=45, created_at=now - timedelta(minutes=10)
            )
            prf1 = PendingResultFollowUp(
                id="h-prf-1", organization_id=org1.id, patient_id=pat1.id, encounter_id=enc1.id,
                lab_order_id=lo1.id, test_name="INR Coagulation", ordering_doctor_id=doc1.id,
                status="PENDING_REVIEW", urgency="CRITICAL", created_at=now - timedelta(hours=1)
            )
            session.add_all([appt1, appt2, lo1, wt1, prf1])
            await session.commit()

            doc1_tok, _ = create_access_token(subject=doc1.id)
            doc2_tok, _ = create_access_token(subject=doc2.id)
            lab1_tok, _ = create_access_token(subject=lab1.id)
            pat1_tok, _ = create_access_token(subject=pat1_user.id)
            cg_tok, _ = create_access_token(subject=cg_user.id)

            return {
                "org1": org1, "org2": org2,
                "doc1": doc1, "doc2": doc2, "lab1": lab1,
                "pat1_user": pat1_user, "cg_user": cg_user,
                "pat1": pat1, "pat2": pat2, "enc1": enc1,
                "appt1": appt1, "appt2": appt2, "lo1": lo1, "wt1": wt1, "prf1": prf1,
                "doc1_tok": doc1_tok, "doc2_tok": doc2_tok, "lab1_tok": lab1_tok,
                "pat1_tok": pat1_tok, "cg_tok": cg_tok,
            }
    finally:
        pass


@pytest.mark.asyncio
async def test_dashboard_metrics_blocks_patient_and_caregiver(hardening_fixtures):
    """Patients and caregivers must receive 403 on org-wide /dashboard/metrics to block alert/audit leaks."""
    d = hardening_fixtures
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        assert (await ac.get("/api/v1/dashboard/metrics", headers={"Authorization": f"Bearer {d['pat1_tok']}"})).status_code == 403
        assert (await ac.get("/api/v1/dashboard/metrics", headers={"Authorization": f"Bearer {d['cg_tok']}"})).status_code == 403
        assert (await ac.get("/api/v1/dashboard/metrics", headers={"Authorization": f"Bearer {d['doc1_tok']}"})).status_code == 200


@pytest.mark.asyncio
async def test_caregiver_scoping_on_patients_appointments_and_clinical_soap_boundaries(hardening_fixtures):
    """Verify CAREGIVER sees zero non-delegated patients/appointments and cannot scrape SOAP/charts/vitals/labs."""
    d = hardening_fixtures
    pat_h = {"Authorization": f"Bearer {d['pat1_tok']}"}
    cg_h = {"Authorization": f"Bearer {d['cg_tok']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Before delegation: empty lists, 403 on detail
        pts_empty = await ac.get("/api/v1/patients", headers=cg_h)
        assert pts_empty.status_code == 200
        assert pts_empty.json()["total"] == 0
        appts_empty = await ac.get("/api/v1/appointments", headers=cg_h)
        assert appts_empty.status_code == 200
        assert appts_empty.json() == []

        # 2. Grant APPOINTMENTS_ONLY for pat1 (NOT pat2)
        g1 = await ac.post(
            f"/api/v1/patient-journey/caregivers/{d['pat1'].id}",
            json={"caregiver_email": d["cg_user"].email, "relationship_type": "SPOUSE", "permissions": "APPOINTMENTS_ONLY"},
            headers=pat_h,
        )
        assert g1.status_code == 201

        pts_cg = await ac.get("/api/v1/patients", headers=cg_h)
        assert pts_cg.status_code == 200
        assert [p["id"] for p in pts_cg.json()["items"]] == [d["pat1"].id]

        appts_cg = await ac.get("/api/v1/appointments", headers=cg_h)
        assert appts_cg.status_code == 200
        assert [a["id"] for a in appts_cg.json()] == [d["appt1"].id]

        # APPOINTMENTS_ONLY caregiver denied patient profile, vitals, labs, SOAP notes, and chart
        assert (await ac.get(f"/api/v1/patients/{d['pat1'].id}", headers=cg_h)).status_code == 403
        assert (await ac.get(f"/api/v1/patients/{d['pat1'].id}/chart", headers=cg_h)).status_code == 403
        assert (await ac.get(f"/api/v1/encounters/{d['enc1'].id}", headers=cg_h)).status_code == 403
        assert (await ac.get(f"/api/v1/vitals/patient/{d['pat1'].id}", headers=cg_h)).status_code == 403
        assert (await ac.get(f"/api/v1/labs/orders/{d['lo1'].id}", headers=cg_h)).status_code == 403

        # 3. Upgrade to FULL_CARE_DELEGATE -> patient profile & passport permitted; raw SOAP & chart remain denied
        g2 = await ac.post(
            f"/api/v1/patient-journey/caregivers/{d['pat1'].id}",
            json={"caregiver_email": d["cg_user"].email, "relationship_type": "SPOUSE", "permissions": "FULL_CARE_DELEGATE"},
            headers=pat_h,
        )
        assert g2.status_code == 201
        assert (await ac.get(f"/api/v1/patients/{d['pat1'].id}", headers=cg_h)).status_code == 200
        assert (await ac.get(f"/api/v1/patients/{d['pat1'].id}/chart", headers=cg_h)).status_code == 403
        assert (await ac.get(f"/api/v1/encounters/{d['enc1'].id}", headers=cg_h)).status_code == 403

        # 4. Revoke CAREGIVER_ACCESS consent -> lists drop immediately to empty
        c_rev = await ac.post(
            f"/api/v1/patient-journey/consent/{d['pat1'].id}",
            json={"consent_type": "CAREGIVER_ACCESS", "granted": False, "notes": "Revoke caregiver access"},
            headers=pat_h,
        )
        assert c_rev.status_code == 201
        assert (await ac.get("/api/v1/patients", headers=cg_h)).json()["total"] == 0
        assert (await ac.get("/api/v1/appointments", headers=cg_h)).json() == []


@pytest.mark.asyncio
async def test_cross_org_encounter_complete_and_appointment_doctor_idor_blocked(hardening_fixtures):
    """Cross-org doctor cannot complete encounters or be attached to appointments; status updates are audited."""
    from conftest import TestSessionLocal

    d = hardening_fixtures
    doc1_h = {"Authorization": f"Bearer {d['doc1_tok']}"}
    doc2_h = {"Authorization": f"Bearer {d['doc2_tok']}"}
    lab1_h = {"Authorization": f"Bearer {d['lab1_tok']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Cross-org doctor complete_encounter MUST fail with 403
        cross_comp = await ac.put(f"/api/v1/encounters/{d['enc1'].id}/complete", headers=doc2_h)
        assert cross_comp.status_code == 403

        # LAB_TECH requesting non-existent encounter fails closed with 403 before 404 enumeration
        lab_enc = await ac.get("/api/v1/encounters/does-not-exist", headers=lab1_h)
        assert lab_enc.status_code == 403

        # Doctor in org1 cannot schedule appointment referencing doctor in org2
        cross_appt = await ac.post(
            "/api/v1/appointments",
            json={
                "patient_id": d["pat1"].id,
                "doctor_id": d["doc2"].id,
                "scheduled_start": (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(),
                "scheduled_end": (datetime.now(timezone.utc) + timedelta(days=3, hours=1)).isoformat(),
                "reason_for_visit": "Cross-org doctor test",
            },
            headers=doc1_h,
        )
        assert cross_appt.status_code == 404

        # Valid appointment status update creates AuditLog
        upd = await ac.put(f"/api/v1/appointments/{d['appt1'].id}/status?new_status=COMPLETED", headers=doc1_h)
        assert upd.status_code == 200

    async with TestSessionLocal() as session:
        enc_row = (await session.execute(select(Encounter).where(Encounter.id == d["enc1"].id))).scalars().first()
        assert enc_row.status == "IN_PROGRESS"
        audit_row = (
            await session.execute(
                select(AuditLog).where(
                    AuditLog.resource_id == d["appt1"].id,
                    AuditLog.action == "UPDATE_APPOINTMENT_STATUS",
                )
            )
        ).scalars().first()
        assert audit_row is not None
        assert audit_row.details["new_status"] == "COMPLETED"


@pytest.mark.asyncio
async def test_refresh_token_revocation_rotation_and_auth_rate_limiting(hardening_fixtures):
    """Refresh tokens rotate cleanly, revoked/consumed refresh tokens return 401, and repeated failures hit 429."""
    d = hardening_fixtures
    auth_rate_limiter.reset()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            login_res = await ac.post("/api/v1/auth/login", json={"email": d["doc1"].email, "password": "Doctor@123"})
            assert login_res.status_code == 200
            tok1 = login_res.json()

            # Rotate refresh token once -> succeeds and issues new pair
            ref1 = await ac.post("/api/v1/auth/refresh", json={"refresh_token": tok1["refresh_token"]})
            assert ref1.status_code == 200
            tok2 = ref1.json()
            assert tok2["refresh_token"] != tok1["refresh_token"]

            # Replaying already-consumed refresh token MUST fail with 401
            replay = await ac.post("/api/v1/auth/refresh", json={"refresh_token": tok1["refresh_token"]})
            assert replay.status_code == 401

            # Logout revoking both active access and refresh tokens
            logout_res = await ac.post(
                "/api/v1/auth/logout",
                json={"refresh_token": tok2["refresh_token"]},
                headers={"Authorization": f"Bearer {tok2['access_token']}"},
            )
            assert logout_res.status_code == 200
            assert (await ac.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok2['access_token']}"})).status_code == 401
            assert (await ac.post("/api/v1/auth/refresh", json={"refresh_token": tok2["refresh_token"]})).status_code == 401

            # Brute-force bad password threshold triggers 429 Too Many Requests
            for _ in range(settings.AUTH_RATE_LIMIT_MAX_FAILURES):
                bad = await ac.post("/api/v1/auth/login", json={"email": d["doc1"].email, "password": "WrongPassword!"})
                assert bad.status_code == 401

            throttled = await ac.post("/api/v1/auth/login", json={"email": d["doc1"].email, "password": "WrongPassword!"})
            assert throttled.status_code == 429
            assert "Retry-After" in throttled.headers
    finally:
        auth_rate_limiter.reset()


@pytest.mark.asyncio
async def test_security_defaults_alg_none_rejection_and_audit_log_minimization(hardening_fixtures):
    """Verify SQL_ECHO=False default, production secret guard, alg=none JWT rejection, and minimized AuditLog PHI."""
    from conftest import TestSessionLocal

    d = hardening_fixtures
    assert settings.SQL_ECHO is False

    insecure_prod = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="medivora-super-secret-key-change-in-production-min-32-chars",
    )
    with pytest.raises(RuntimeError):
        insecure_prod.validate_production_secrets()

    secure_prod = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="production-rotated-strong-secret-key-at-least-32-chars",
    )
    secure_prod.validate_production_secrets()

    # Forged alg=none JWT must be rejected
    hdr = base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).decode().rstrip("=")
    pld = base64.urlsafe_b64encode(json.dumps({"sub": d["doc1"].id, "exp": 9999999999}).encode()).decode().rstrip("=")
    assert decode_token(f"{hdr}.{pld}.") is None

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        create_res = await ac.post(
            "/api/v1/patients",
            json={"first_name": "SensitiveFirstName", "last_name": "SensitiveLastName", "date_of_birth": "1990-01-01", "gender": "FEMALE"},
            headers={"Authorization": f"Bearer {d['doc1_tok']}"},
        )
        assert create_res.status_code == 201
        created_id = create_res.json()["id"]

    async with TestSessionLocal() as session:
        audit = (
            await session.execute(
                select(AuditLog).where(AuditLog.resource_id == created_id, AuditLog.action == "CREATE_PATIENT")
            )
        ).scalars().first()
        assert audit is not None
        assert "SensitiveFirstName" not in str(audit.details)
        assert "SensitiveLastName" not in str(audit.details)


@pytest.mark.asyncio
async def test_concurrent_task_resolution_followup_and_alert_dedup_resilience(hardening_fixtures):
    """Concurrent resolution/followup calls allow exactly one winner, and concurrent safety alerts deduplicate cleanly."""
    from conftest import TestSessionLocal

    d = hardening_fixtures
    doc1_h = {"Authorization": f"Bearer {d['doc1_tok']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r1, r2 = await asyncio.gather(
            ac.post(f"/api/v1/sentinel/tasks/{d['wt1'].id}/resolve", json={"action_note": "Verified with patient and chart."}, headers=doc1_h),
            ac.post(f"/api/v1/sentinel/tasks/{d['wt1'].id}/resolve", json={"action_note": "Concurrent second resolve attempt."}, headers=doc1_h),
        )
        statuses = sorted([r1.status_code, r2.status_code])
        assert statuses == [200, 400]

        g1, g2 = await asyncio.gather(
            ac.post(f"/api/v1/patient-journey/guardian/{d['prf1'].id}/action", json={"action_note": "Clinician contacted patient.", "notify_patient": True}, headers=doc1_h),
            ac.post(f"/api/v1/patient-journey/guardian/{d['prf1'].id}/action", json={"action_note": "Duplicate concurrent close.", "notify_patient": True}, headers=doc1_h),
        )
        assert sorted([g1.status_code, g2.status_code]) == [200, 400]

    # Concurrent safety surveillance alerts for same patient+category serialize and produce 1 ACTIVE row
    async def _raise_alert():
        async with TestSessionLocal() as s:
            alert, _ = await SentinelHospitalService.create_or_update_safety_alert(
                s,
                organization_id=d["org1"].id,
                patient_id=d["pat1"].id,
                alert_category="NEWS2_DETERIORATION",
                severity="CRITICAL",
                trigger_features={"news2": 8},
                risk_score=8.0,
            )
            await s.commit()
            return alert.id

    a1, a2 = await asyncio.gather(_raise_alert(), _raise_alert())
    assert a1 == a2

    async with TestSessionLocal() as session:
        audit_cnt = (
            await session.execute(
                select(func.count(AuditLog.id)).where(
                    AuditLog.resource_id == d["wt1"].id, AuditLog.action == "RESOLVE_WORKFLOW_TASK"
                )
            )
        ).scalar()
        assert audit_cnt == 1

        alert_cnt = (
            await session.execute(
                select(func.count(SafetySurveillanceAlert.id)).where(
                    SafetySurveillanceAlert.patient_id == d["pat1"].id,
                    SafetySurveillanceAlert.alert_category == "NEWS2_DETERIORATION",
                )
            )
        ).scalar()
        assert alert_cnt == 1


@pytest.mark.asyncio
async def test_failed_notification_and_event_rollback_never_silently_close_workflow(hardening_fixtures, monkeypatch):
    """If notification delivery or event write fails, workflow stays open via rollback rather than closing silently."""
    from conftest import TestSessionLocal

    d = hardening_fixtures
    doc1_h = {"Authorization": f"Bearer {d['doc1_tok']}"}

    async def _failing_notifier(*args, **kwargs):
        raise NotificationDeliveryError("Simulated SMS/portal notification outage")

    monkeypatch.setattr(PatientJourneyService, "_dispatch_followup_notification", _failing_notifier)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.post(
            f"/api/v1/patient-journey/guardian/{d['prf1'].id}/action",
            json={"action_note": "Attempt close during notification outage", "notify_patient": True},
            headers=doc1_h,
        )
        assert res.status_code == 503

    async with TestSessionLocal() as session:
        prf = (await session.execute(select(PendingResultFollowUp).where(PendingResultFollowUp.id == d["prf1"].id))).scalars().first()
        assert prf.status == "PENDING_REVIEW"
        assert prf.closed_at is None
        assert prf.patient_notified is False
        assert prf.clinician_action_note is None

        closed_events = (
            await session.execute(
                select(func.count(HospitalEvent.id)).where(
                    HospitalEvent.patient_id == d["pat1"].id,
                    HospitalEvent.event_type == "RESULT_FOLLOWUP_CLOSED",
                )
            )
        ).scalar()
        assert closed_events == 0

        # Also prove service-layer transaction rollback if Sentinel workflow event write fails
        def _boom_event(*args, **kwargs):
            raise RuntimeError("Simulated event bus persistence failure")

        monkeypatch.setattr("app.services.sentinel_service.record_hospital_event", _boom_event)
        from app.schemas.sentinel import WorkflowTaskResolveRequest

        with pytest.raises(RuntimeError):
            await SentinelHospitalService.resolve_workflow_task(
                session, d["wt1"].id, d["org1"].id, d["doc1"].id,
                WorkflowTaskResolveRequest(action_note="Attempt resolve during event error"),
            )

        wt = (await session.execute(select(WorkflowTask).where(WorkflowTask.id == d["wt1"].id))).scalars().first()
        assert wt.status == "PENDING"
        assert wt.completed_at is None
