"""
MediVora Sentinel — Automated Verification Suite
Validates 300-bed census, bed turnover lifecycle, dependency analyzer root blocker attribution,
safety surveillance (NEWS2), surgical readiness checklist, and revenue integrity against PostgreSQL.
"""

import asyncio
import pytest
import pytest_asyncio
from datetime import datetime, timezone, timedelta
from httpx import AsyncClient, ASGITransport
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.main import app
from app.core.database import Base
from app.core.security import hash_password, create_access_token
from app.models.all_models import (
    Organization, User, Patient, Department, HospitalBed, AuditLog, HospitalEvent,
    WorkflowTask, WorkflowDependency, SafetySurveillanceAlert, SurgicalCase
)
from app.services.seed_300bed_hospital import seed_300bed_hospital_data
from app.services.sentinel_service import SentinelHospitalService


@pytest_asyncio.fixture(loop_scope="function")
async def sentinel_fixtures(init_test_db):
    """Provisions hospital organization, staff, 300-bed topology, and cross-org control tenant."""
    from conftest import TestSessionLocal

    async with TestSessionLocal() as session:
        # Organization 1 (Seeded Hospital)
        org = Organization(id="org-sentinel-1", name="MediVora Apex Medical Center", license_number="HOSP-APEX-001")
        org_empty = Organization(id="org-sentinel-empty", name="Empty Verification Hospital", license_number="HOSP-EMPTY-002")
        session.add_all([org, org_empty])
        await session.flush()

        # Users
        doc = User(
            id="doc-sentinel-1", organization_id=org.id, email="dr.sharma@apex.medivora.com",
            hashed_password=hash_password("Doctor@123"), full_name="Dr. Vikram Sharma", role="DOCTOR", is_active=True
        )
        nurse = User(
            id="nurse-sentinel-1", organization_id=org.id, email="nurse.anita@apex.medivora.com",
            hashed_password=hash_password("Nurse@123"), full_name="Nurse Anita Roy", role="NURSE", is_active=True
        )
        admin = User(
            id="admin-sentinel-1", organization_id=org.id, email="director@apex.medivora.com",
            hashed_password=hash_password("Admin@123"), full_name="Hospital Director", role="ADMIN", is_active=True
        )
        patient_role_user = User(
            id="pat-user-sentinel-1", organization_id=org.id, email="patient.sentinel@apex.medivora.com",
            hashed_password=hash_password("Patient@123"), full_name="Rajesh Malhotra", role="PATIENT", is_active=True
        )
        other_org_doc = User(
            id="doc-sentinel-empty", organization_id=org_empty.id, email="dr.other@empty.medivora.com",
            hashed_password=hash_password("Doctor@123"), full_name="Dr. Other Tenant", role="DOCTOR", is_active=True
        )
        session.add_all([doc, nurse, admin, patient_role_user, other_org_doc])
        await session.flush()

        # Patients
        pat1 = Patient(
            id="pat-sent-1", organization_id=org.id, user_id=patient_role_user.id, mrn="MRN-SENT-001",
            first_name="Rajesh", last_name="Malhotra", date_of_birth="1968-05-14", gender="MALE"
        )
        pat2 = Patient(
            id="pat-sent-2", organization_id=org.id, mrn="MRN-SENT-002",
            first_name="Priya", last_name="Nair", date_of_birth="1984-11-20", gender="FEMALE"
        )
        session.add_all([pat1, pat2])
        await session.flush()

        # Departments
        ed = Department(id="dept-ed-1", organization_id=org.id, name="Emergency Department", code="ED", department_type="EMERGENCY", floor="Ground", total_capacity=30)
        card = Department(id="dept-card-1", organization_id=org.id, name="Cardiology Inpatient Ward", code="CARD", department_type="INPATIENT", floor="3rd Floor", total_capacity=50)
        session.add_all([ed, card])
        await session.flush()

        # Beds
        bed1 = HospitalBed(id="bed-card-01", organization_id=org.id, department_id=card.id, bed_number="CARD-01", bed_type="GENERAL", current_status="OCCUPIED", current_patient_id=pat1.id)
        bed2 = HospitalBed(id="bed-card-02", organization_id=org.id, department_id=card.id, bed_number="CARD-02", bed_type="GENERAL", current_status="DISCHARGED_CLEANING")
        bed3 = HospitalBed(id="bed-card-03", organization_id=org.id, department_id=card.id, bed_number="CARD-03", bed_type="GENERAL", current_status="AVAILABLE")
        session.add_all([bed1, bed2, bed3])
        await session.flush()

        # Explicitly populate SYNTHETIC_DEMO operational records (GET endpoints never auto-seed)
        await seed_300bed_hospital_data(session, org.id, actor_user_id=admin.id)

        # Tokens
        doc_token, _ = create_access_token(subject=doc.id)
        nurse_token, _ = create_access_token(subject=nurse.id)
        admin_token, _ = create_access_token(subject=admin.id)
        patient_token, _ = create_access_token(subject=patient_role_user.id)
        other_doc_token, _ = create_access_token(subject=other_org_doc.id)

        await session.commit()

        return {
            "org": org, "org_empty": org_empty, "doc": doc, "nurse": nurse, "admin": admin,
            "pat1": pat1, "pat2": pat2, "ed": ed, "card": card,
            "bed1": bed1, "bed2": bed2, "bed3": bed3,
            "doc_token": doc_token, "nurse_token": nurse_token, "admin_token": admin_token,
            "patient_token": patient_token, "other_doc_token": other_doc_token,
        }


@pytest.mark.asyncio
async def test_hospital_operations_summary_and_census(sentinel_fixtures):
    """Verifies executive command centre metrics and bed census calculations."""
    data = sentinel_fixtures
    headers = {"Authorization": f"Bearer {data['admin_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get("/api/v1/sentinel/operations/summary", headers=headers)
        assert res.status_code == 200
        body = res.json()
        assert body["total_beds"] >= 3
        assert body["occupied_beds"] >= 1
        assert "departments" in body
        assert "top_bottlenecks" in body


@pytest.mark.asyncio
async def test_bed_turnover_lifecycle_transitions(sentinel_fixtures):
    """Verifies nursing/housekeeping bed status workflow: DISCHARGED_CLEANING -> CLEANED_READY -> AVAILABLE."""
    data = sentinel_fixtures
    nurse_headers = {"Authorization": f"Bearer {data['nurse_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Step 1: Housekeeping completes cleaning -> Mark CLEANED_READY
        res1 = await ac.put(
            f"/api/v1/sentinel/beds/{data['bed2'].id}/status",
            json={"new_status": "CLEANED_READY", "notes": "Deep terminal cleaning completed with UV sterilization"},
            headers=nurse_headers
        )
        assert res1.status_code == 200
        assert res1.json()["current_status"] == "CLEANED_READY"

        # Step 2: Nurse marks bed ready for admission -> AVAILABLE
        res2 = await ac.put(
            f"/api/v1/sentinel/beds/{data['bed2'].id}/status",
            json={"new_status": "AVAILABLE", "notes": "Bed inspected and ready for patient intake"},
            headers=nurse_headers
        )
        assert res2.status_code == 200
        assert res2.json()["current_status"] == "AVAILABLE"


@pytest.mark.asyncio
async def test_dependency_analyzer_root_blocker_detection(sentinel_fixtures):
    """
    HOSPITAL DEPENDENCY INTELLIGENCE:
    Verifies that the dependency analyzer traces root causes and affected downstream workflows.
    """
    data = sentinel_fixtures
    headers = {"Authorization": f"Bearer {data['doc_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get("/api/v1/sentinel/bottlenecks", headers=headers)
        assert res.status_code == 200
        bottlenecks = res.json()
        assert len(bottlenecks) >= 1
        top_node = bottlenecks[0]
        assert "task_id" in top_node
        assert "downstream_blocked_workflows" in top_node
        assert top_node["impact_level"] in ("CRITICAL", "HIGH", "MEDIUM")


@pytest.mark.asyncio
async def test_patient_safety_surveillance_and_acknowledgement(sentinel_fixtures):
    """Verifies NEWS2 early deterioration alert retrieval and physician bedside intervention acknowledgement."""
    data = sentinel_fixtures
    doc_headers = {"Authorization": f"Bearer {data['doc_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get("/api/v1/sentinel/safety-alerts", headers=doc_headers)
        assert res.status_code == 200
        alerts = res.json()
        assert len(alerts) >= 1

        alert_to_ack = alerts[0]
        ack_res = await ac.post(
            f"/api/v1/sentinel/safety-alerts/{alert_to_ack['id']}/acknowledge",
            json={"action_taken": "Bedside clinical reassessment conducted: IV fluid bolus initiated, repeat ABG ordered"},
            headers=doc_headers
        )
        assert ack_res.status_code == 200
        assert ack_res.json()["status"] == "SUCCESS"


@pytest.mark.asyncio
async def test_surgical_theatre_readiness_checklist(sentinel_fixtures):
    """Verifies 5-point surgical pre-operative checklist and missing dependency detection."""
    data = sentinel_fixtures
    headers = {"Authorization": f"Bearer {data['doc_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get("/api/v1/sentinel/surgeries", headers=headers)
        assert res.status_code == 200
        cases = res.json()
        assert len(cases) >= 1
        for c in cases:
            assert "readiness_percentage" in c
            assert "is_ready_for_wheel_in" in c
            if not c["is_ready_for_wheel_in"]:
                assert len(c["missing_dependencies"]) > 0


@pytest.mark.asyncio
async def test_discharge_pipeline_and_revenue_integrity(sentinel_fixtures):
    """Verifies the 6-stage discharge coordination pipeline and pre-auth documentation audit."""
    data = sentinel_fixtures
    headers = {"Authorization": f"Bearer {data['admin_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Discharge pipeline
        d_res = await ac.get("/api/v1/sentinel/discharge/pipeline", headers=headers)
        assert d_res.status_code == 200
        pipe = d_res.json()
        assert len(pipe) >= 1

        # Revenue integrity
        r_res = await ac.get("/api/v1/sentinel/revenue/cases", headers=headers)
        assert r_res.status_code == 200
        rev = r_res.json()
        assert isinstance(rev, list)


@pytest.mark.asyncio
async def test_get_endpoints_never_autoseed_and_demo_seed_idempotency(sentinel_fixtures):
    """Verifies GET endpoints are read-only, PATIENT gets 403, and demo-seed enforces 300-bed invariants idempotently."""
    from conftest import TestSessionLocal

    data = sentinel_fixtures
    empty_headers = {"Authorization": f"Bearer {data['other_doc_token']}"}
    pat_headers = {"Authorization": f"Bearer {data['patient_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Empty org GET endpoints must remain empty (no silent write on read)
        for path in [
            "/api/v1/sentinel/operations/summary",
            "/api/v1/sentinel/census",
            "/api/v1/sentinel/bottlenecks",
            "/api/v1/sentinel/safety-alerts",
            "/api/v1/sentinel/surgeries",
        ]:
            res = await ac.get(path, headers=empty_headers)
            assert res.status_code == 200
            body = res.json()
            if path.endswith("/summary"):
                assert body["total_beds"] == 0
                assert body["occupied_beds"] == 0
            else:
                assert body == []

        # 2. Unauthorized role (PATIENT) cannot access Sentinel endpoints or trigger demo-seed
        for method, path in [
            ("get", "/api/v1/sentinel/operations/summary"),
            ("get", "/api/v1/sentinel/tasks"),
            ("post", "/api/v1/sentinel/demo-seed"),
        ]:
            r = await getattr(ac, method)(path, headers=pat_headers)
            assert r.status_code == 403

        # 3. Explicit POST /sentinel/demo-seed on empty org + repeat idempotency check
        seed1 = await ac.post("/api/v1/sentinel/demo-seed", headers=empty_headers)
        assert seed1.status_code == 200
        s1_body = seed1.json()
        assert s1_body["synthetic_label"] == "SYNTHETIC_DEMO"
        assert s1_body["total_capacity"] == 300

        seed2 = await ac.post("/api/v1/sentinel/demo-seed", headers=empty_headers)
        assert seed2.status_code == 200
        assert seed2.json()["beds_added"] == 0

        sum_res = await ac.get("/api/v1/sentinel/operations/summary", headers=empty_headers)
        assert sum_res.status_code == 200
        summary = sum_res.json()
        assert summary["total_beds"] == 300
        assert summary["occupied_beds"] <= summary["total_beds"]

    # 4. Concurrent seed execution safety + single-bed-per-patient + AuditLog check
    async def _run_concurrent_seed():
        async with TestSessionLocal() as s:
            res = await seed_300bed_hospital_data(s, data["org_empty"].id, actor_user_id=None)
            await s.commit()
            return res

    r_a, r_b = await asyncio.gather(_run_concurrent_seed(), _run_concurrent_seed())
    assert r_a["beds_added"] == 0
    assert r_b["beds_added"] == 0

    async with TestSessionLocal() as check_s:
        bed_res = await check_s.execute(
            select(HospitalBed).where(HospitalBed.organization_id == data["org"].id)
        )
        org1_beds = bed_res.scalars().all()
        assert len(org1_beds) == 300
        occupied_pats = [b.current_patient_id for b in org1_beds if b.current_patient_id]
        assert len(occupied_pats) == len(set(occupied_pats))

        audit_count = (
            await check_s.execute(
                select(func.count(AuditLog.id)).where(
                    AuditLog.organization_id == data["org_empty"].id,
                    AuditLog.action == "SYNTHETIC_DEMO_SEED",
                )
            )
        ).scalar()
        assert audit_count >= 1


@pytest.mark.asyncio
async def test_workflow_task_lifecycle_dependencies_escalation_and_audit(sentinel_fixtures):
    """Verifies task creation, ownership assignment, SLA escalation without duplicates, hard dependency blocks, and audit logging."""
    from conftest import TestSessionLocal

    data = sentinel_fixtures
    doc_headers = {"Authorization": f"Bearer {data['doc_token']}"}
    nurse_headers = {"Authorization": f"Bearer {data['nurse_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Create prerequisite Task A and dependent Task B
        t_a_res = await ac.post(
            "/api/v1/sentinel/tasks",
            json={
                "workflow_type": "CRITICAL_RESULT_REVIEW",
                "stage": "LAB_VALIDATION",
                "title": "Validate Critical Serum Potassium Sample",
                "patient_id": data["pat1"].id,
                "assigned_department_id": data["ed"].id,
                "assigned_role": "DOCTOR",
                "sla_minutes": 15,
            },
            headers=doc_headers,
        )
        assert t_a_res.status_code == 201
        task_a = t_a_res.json()
        assert task_a["status"] == "PENDING"

        t_b_res = await ac.post(
            "/api/v1/sentinel/tasks",
            json={
                "workflow_type": "DISCHARGE_PIPELINE",
                "stage": "DOCTOR_DISCHARGE_APPROVAL",
                "title": "Finalize Inpatient Discharge Sign-Off",
                "patient_id": data["pat1"].id,
                "assigned_department_id": data["card"].id,
                "assigned_role": "DOCTOR",
                "sla_minutes": 30,
                "depends_on_task_ids": [task_a["id"]],
            },
            headers=doc_headers,
        )
        assert t_b_res.status_code == 201
        task_b = t_b_res.json()
        assert task_b["status"] == "BLOCKED"
        assert task_b["root_dependency_task_id"] == task_a["id"]

        # 2. Resolving Task B while prerequisite A is incomplete must fail (400)
        blocked_res = await ac.post(
            f"/api/v1/sentinel/tasks/{task_b['id']}/resolve",
            json={"action_note": "Attempting premature discharge completion"},
            headers=doc_headers,
        )
        assert blocked_res.status_code == 400
        assert "prerequisite" in blocked_res.json()["detail"].lower()

        # 3. Assign Task A to Dr. Sharma
        assign_res = await ac.put(
            f"/api/v1/sentinel/tasks/{task_a['id']}/assign",
            json={"assigned_user_id": data["doc"].id},
            headers=nurse_headers,
        )
        assert assign_res.status_code == 200
        assert assign_res.json()["assigned_user_id"] == data["doc"].id
        assert assign_res.json()["status"] == "IN_PROGRESS"

    # Make Task A overdue in DB and test /escalate-overdue idempotency (no duplicate escalation)
    async with TestSessionLocal() as session:
        t_obj = (await session.execute(select(WorkflowTask).where(WorkflowTask.id == task_a["id"]))).scalars().first()
        t_obj.due_at = datetime.now(timezone.utc) - timedelta(minutes=25)
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        esc1 = await ac.post("/api/v1/sentinel/tasks/escalate-overdue", headers=nurse_headers)
        assert esc1.status_code == 200
        esc1_ids = [t["id"] for t in esc1.json()]
        assert task_a["id"] in esc1_ids

        # Second overdue sweep must NOT re-escalate already escalated task_a
        esc2 = await ac.post("/api/v1/sentinel/tasks/escalate-overdue", headers=nurse_headers)
        assert esc2.status_code == 200
        esc2_ids = [t["id"] for t in esc2.json()]
        assert task_a["id"] not in esc2_ids

        # Manual escalation returns idempotent ESCALATED without error on active task
        esc_single = await ac.post(
            f"/api/v1/sentinel/tasks/{task_a['id']}/escalate",
            json={"reason": "On-call nephrologist notified"},
            headers=doc_headers,
        )
        assert esc_single.status_code == 200
        assert esc_single.json()["status"] == "ESCALATED"

        # 4. Resolve Task A with clinical evidence -> unblocks Task B to PENDING
        res_a = await ac.post(
            f"/api/v1/sentinel/tasks/{task_a['id']}/resolve",
            json={"action_note": "Verified repeat serum potassium 4.1 mmol/L; false hemolysis ruled out."},
            headers=doc_headers,
        )
        assert res_a.status_code == 200
        assert res_a.json()["status"] == "COMPLETED"
        assert res_a.json()["completed_at"] is not None

        # Verify Task B is now unblocked and can be resolved cleanly
        tasks_list = (await ac.get("/api/v1/sentinel/tasks", headers=doc_headers)).json()
        refreshed_b = next(t for t in tasks_list if t["id"] == task_b["id"])
        assert refreshed_b["status"] == "PENDING"

        res_b = await ac.post(
            f"/api/v1/sentinel/tasks/{task_b['id']}/resolve",
            json={"action_note": "Discharge summary signed off following lab clearance."},
            headers=doc_headers,
        )
        assert res_b.status_code == 200
        assert res_b.json()["status"] == "COMPLETED"

    async with TestSessionLocal() as verify_s:
        audits = (
            await verify_s.execute(
                select(AuditLog).where(
                    AuditLog.resource_type == "workflow_tasks",
                    AuditLog.resource_id == task_a["id"],
                )
            )
        ).scalars().all()
        actions = [a.action for a in audits]
        assert "ASSIGN_WORKFLOW_TASK" in actions
        assert actions.count("AUTO_ESCALATE_WORKFLOW_TASK") == 1
        assert "RESOLVE_WORKFLOW_TASK" in actions

        events = (
            await verify_s.execute(
                select(HospitalEvent).where(
                    HospitalEvent.organization_id == data["org"].id,
                    HospitalEvent.event_type == "WORKFLOW_TASK_RESOLVED",
                )
            )
        ).scalars().all()
        assert len(events) >= 2


@pytest.mark.asyncio
async def test_surgical_checklist_update_and_alert_dedup_and_isolation(sentinel_fixtures):
    """Verifies 5-point surgical checklist readiness transitions, duplicate alert suppression, and cross-org 404 isolation."""
    from conftest import TestSessionLocal

    data = sentinel_fixtures
    doc_headers = {"Authorization": f"Bearer {data['doc_token']}"}
    other_headers = {"Authorization": f"Bearer {data['other_doc_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Surgical checklist update transitions non-ready surgery -> READY_FOR_THEATRE
        s_res = await ac.get("/api/v1/sentinel/surgeries", headers=doc_headers)
        assert s_res.status_code == 200
        cases = s_res.json()
        incomplete = next((c for c in cases if not c["is_ready_for_wheel_in"]), cases[0])

        upd_res = await ac.put(
            f"/api/v1/sentinel/surgeries/{incomplete['id']}/checklist",
            json={
                "consent_verified": True,
                "preop_labs_verified": True,
                "anesthesia_cleared": True,
                "equipment_sterilized": True,
                "postop_pacu_bed_reserved": True,
            },
            headers=doc_headers,
        )
        assert upd_res.status_code == 200
        updated_case = upd_res.json()
        assert updated_case["readiness_percentage"] == 100
        assert updated_case["is_ready_for_wheel_in"] is True
        assert updated_case["status"] == "READY_FOR_THEATRE"
        assert updated_case["missing_dependencies"] == []

        # 2. Duplicate safety alert prevention via service deduplication + cross-org 404 isolation
        alerts = (await ac.get("/api/v1/sentinel/safety-alerts", headers=doc_headers)).json()
        assert len(alerts) >= 1
        cross_ack = await ac.post(
            f"/api/v1/sentinel/safety-alerts/{alerts[0]['id']}/acknowledge",
            json={"action_taken": "Unauthorized cross-org ack attempt"},
            headers=other_headers,
        )
        assert cross_ack.status_code == 404

    async with TestSessionLocal() as session:
        a1, created1 = await SentinelHospitalService.create_or_update_safety_alert(
            session,
            organization_id=data["org"].id,
            patient_id=data["pat2"].id,
            alert_category="SEPSIS_WATCH",
            severity="WARNING",
            risk_score=5.5,
            trigger_features={"lactate": 2.4, "temp": 38.6},
            assigned_clinician_id=data["doc"].id,
        )
        a2, created2 = await SentinelHospitalService.create_or_update_safety_alert(
            session,
            organization_id=data["org"].id,
            patient_id=data["pat2"].id,
            alert_category="SEPSIS_WATCH",
            severity="CRITICAL",
            risk_score=7.5,
            trigger_features={"lactate": 3.9, "temp": 39.2},
            assigned_clinician_id=data["doc"].id,
        )
        await session.commit()

        assert created1 is True
        assert created2 is False
        assert a1.id == a2.id
        assert a2.severity == "CRITICAL"
        assert a2.risk_score == 7.5
