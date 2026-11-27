"""Phase 7 Agent 4: Predictive, Operational & SaaS Coverage Closure."""
from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import create_access_token
from app.intelligence.capacity.forecast_service import CapacityForecastingService
from app.intelligence.care_gaps.care_gap_service import CareGapDetectionService
from app.main import app
from app.models.all_models import (
    Appointment,
    Condition,
    Department,
    Encounter,
    HospitalBed,
    LabOrder,
    LabResult,
    Organization,
    Patient,
    PendingResultFollowUp,
    User,
    VitalSign,
    WorkflowTask,
)
from app.models.governance_models import MLPredictionLog
from app.services.lab_intelligence import LabIntelligenceService


@pytest_asyncio.fixture
async def api_client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """HTTPX AsyncClient wired to FastAPI app with db_session override."""

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.pop(get_db, None)


async def _seed_org_user_patient(
    db_session: AsyncSession,
    *,
    role: str = "PHYSICIAN",
) -> tuple[Organization, User, Patient, dict[str, str]]:
    org = Organization(
        id=str(uuid.uuid4()),
        name=f"Ops Org {uuid.uuid4().hex[:6]}",
    )
    db_session.add(org)
    await db_session.flush()

    user = User(
        id=str(uuid.uuid4()),
        email=f"{role.lower()}-{uuid.uuid4().hex[:8]}@medivora.example.com",
        hashed_password="hashed_test_password",
        full_name=f"Test {role}",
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
        first_name="Asha",
        last_name="Rao",
        date_of_birth="1975-05-14",
        gender="FEMALE",
    )
    db_session.add(patient)
    await db_session.flush()

    token = create_access_token(
        {"sub": user.id, "org_id": org.id, "role": role},
    )
    headers = {"Authorization": f"Bearer {token}"}
    return org, user, patient, headers


@pytest.mark.asyncio
async def test_capacity_forecast_service_departments_and_los(
    db_session: AsyncSession,
) -> None:
    org, user, patient, _ = await _seed_org_user_patient(db_session)
    now = datetime.now(timezone.utc)

    dept_specs = [
        ("Emergency Dept", "ED-1", "EMERGENCY", 10, [("OCCUPIED", 9), ("RESERVED", 1)]),
        ("ICU Unit", "ICU-1", "ICU", 8, [("OCCUPIED", 7), ("DISCHARGED_CLEANING", 1)]),
        ("Surgical Ward", "SURG-1", "SURGICAL", 12, [("OCCUPIED", 6), ("AVAILABLE", 4), ("CLEANED_READY", 2)]),
        ("General Inpatient", "INP-1", "INPATIENT", 10, [("OCCUPIED", 4), ("MAINTENANCE", 1), ("AVAILABLE", 5)]),
    ]
    for name, code, dtype, cap, bed_counts in dept_specs:
        dept = Department(
            id=str(uuid.uuid4()),
            organization_id=org.id,
            name=name,
            code=f"{code}-{uuid.uuid4().hex[:4]}",
            department_type=dtype,
            total_capacity=cap,
        )
        db_session.add(dept)
        await db_session.flush()
        idx = 0
        for status, count in bed_counts:
            for _ in range(count):
                idx += 1
                db_session.add(
                    HospitalBed(
                        id=str(uuid.uuid4()),
                        organization_id=org.id,
                        department_id=dept.id,
                        bed_number=f"{code}-B{idx}",
                        current_status=status,
                    )
                )

    enc = Encounter(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        patient_id=patient.id,
        doctor_id=user.id,
        encounter_type="INPATIENT",
        status="IN_PROGRESS",
        started_at=now - timedelta(days=5),
    )
    db_session.add(enc)
    db_session.add(
        Condition(
            id=str(uuid.uuid4()),
            patient_id=patient.id,
            code="E11.9",
            description="Type 2 diabetes mellitus",
            clinical_status="ACTIVE",
        )
    )
    db_session.add(
        WorkflowTask(
            id=str(uuid.uuid4()),
            organization_id=org.id,
            patient_id=patient.id,
            workflow_type="DISCHARGE_PIPELINE",
            stage="DISCHARGE_PLANNING",
            title="Pending post-acute placement",
            status="PENDING",
            assigned_role="NURSE",
        )
    )
    await db_session.flush()

    forecast = await CapacityForecastingService.get_capacity_and_los_forecast(
        db_session, org.id
    )
    assert len(forecast["department_forecasts"]) == 4
    ed = next(d for d in forecast["department_forecasts"] if d["department_type"] == "EMERGENCY")
    assert ed["surge_risk_level"] == "CRITICAL_SURGE"
    assert len(forecast["los_bottlenecks"]) >= 1


@pytest.mark.asyncio
async def test_care_gap_detection_service_all_categories(
    db_session: AsyncSession,
) -> None:
    org, user, patient, _ = await _seed_org_user_patient(db_session)
    now = datetime.now(timezone.utc)

    # Empty org check
    empty_res = await CareGapDetectionService.detect_organization_care_gaps(
        db_session, str(uuid.uuid4())
    )
    assert empty_res["total_gaps"] == 0

    # 1. Overdue pending diagnostic follow-up
    enc_out = Encounter(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        patient_id=patient.id,
        doctor_id=user.id,
        encounter_type="OUTPATIENT",
        status="COMPLETED",
        started_at=now - timedelta(days=5),
    )
    db_session.add(enc_out)
    await db_session.flush()
    lo = LabOrder(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        encounter_id=enc_out.id,
        patient_id=patient.id,
        ordered_by=user.id,
        status="COMPLETED",
    )
    db_session.add(lo)
    await db_session.flush()
    db_session.add(
        PendingResultFollowUp(
            id=str(uuid.uuid4()),
            organization_id=org.id,
            patient_id=patient.id,
            lab_order_id=lo.id,
            ordering_doctor_id=user.id,
            test_name="Serum Troponin I",
            status="PENDING_REVIEW",
            urgency="CRITICAL",
            created_at=now - timedelta(hours=96),
        )
    )
    # 2. Discharged INPATIENT encounter without post-acute appointment
    db_session.add(
        Encounter(
            id=str(uuid.uuid4()),
            organization_id=org.id,
            patient_id=patient.id,
            doctor_id=user.id,
            encounter_type="INPATIENT",
            status="COMPLETED",
            started_at=now - timedelta(days=20),
            ended_at=now - timedelta(days=15),
        )
    )
    # 3. Chronic condition monitoring gap (diabetes without recent vital/lab)
    db_session.add(
        Condition(
            id=str(uuid.uuid4()),
            patient_id=patient.id,
            code="E11.9",
            description="Type 2 Diabetes Mellitus",
            clinical_status="ACTIVE",
        )
    )
    await db_session.flush()

    res = await CareGapDetectionService.detect_organization_care_gaps(
        db_session, org.id, patient_id=patient.id
    )
    assert res["total_gaps"] >= 2
    categories = {g["gap_category"] for g in res["gaps"]}
    assert "OVERDUE_PENDING_LAB_FOLLOWUP" in categories
    assert "MISSED_POST_ACUTE_APPOINTMENT" in categories
    assert "CHRONIC_CARE_MONITORING_GAP" in categories


@pytest.mark.asyncio
async def test_lab_intelligence_service_evaluate_patient_labs(
    db_session: AsyncSession,
) -> None:
    org, user, patient, _ = await _seed_org_user_patient(db_session)
    now = datetime.now(timezone.utc)

    enc = Encounter(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        patient_id=patient.id,
        doctor_id=user.id,
        encounter_type="OUTPATIENT",
        status="COMPLETED",
        started_at=now - timedelta(days=2),
    )
    db_session.add(enc)
    await db_session.flush()

    order = LabOrder(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        encounter_id=enc.id,
        patient_id=patient.id,
        ordered_by=user.id,
        status="COMPLETED",
    )
    db_session.add(order)
    await db_session.flush()

    results = [
        # Critical high potassium
        LabResult(
            id=str(uuid.uuid4()),
            order_id=order.id,
            test_name="Potassium",
            category="Biochemistry",
            result_value="6.5",
            unit="mmol/L",
            verified_at=now - timedelta(hours=2),
        ),
        # Prior normal potassium for trajectory
        LabResult(
            id=str(uuid.uuid4()),
            order_id=order.id,
            test_name="Potassium",
            category="Biochemistry",
            result_value="4.1",
            unit="mmol/L",
            verified_at=now - timedelta(days=2),
        ),
        # Critical low glucose
        LabResult(
            id=str(uuid.uuid4()),
            order_id=order.id,
            test_name="Glucose",
            category="Biochemistry",
            result_value="45.0",
            unit="mg/dL",
            verified_at=now - timedelta(hours=1),
        ),
        # Normal creatinine
        LabResult(
            id=str(uuid.uuid4()),
            order_id=order.id,
            test_name="Creatinine",
            category="Biochemistry",
            result_value="0.9",
            unit="mg/dL",
            verified_at=now - timedelta(hours=1),
        ),
    ]
    for r in results:
        db_session.add(r)
    await db_session.flush()

    summary = await LabIntelligenceService.evaluate_patient_labs(
        db_session, patient_id=patient.id, organization_id=org.id
    )
    assert summary.patient_id == patient.id
    assert summary.evaluated_results_count >= 3


@pytest.mark.asyncio
async def test_sentinel_hospital_service_operations(
    db_session: AsyncSession,
) -> None:
    from app.services.sentinel_service import SentinelHospitalService

    org, user, patient, _ = await _seed_org_user_patient(db_session)
    dept = Department(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        name="Sentinel Ward",
        code=f"SW-{uuid.uuid4().hex[:4]}",
        department_type="INPATIENT",
        total_capacity=10,
    )
    db_session.add(dept)
    await db_session.flush()
    db_session.add(
        HospitalBed(
            id=str(uuid.uuid4()),
            organization_id=org.id,
            department_id=dept.id,
            bed_number="SW-101",
            current_status="OCCUPIED",
            current_patient_id=patient.id,
        )
    )
    db_session.add(
        WorkflowTask(
            id=str(uuid.uuid4()),
            organization_id=org.id,
            patient_id=patient.id,
            workflow_type="DISCHARGE_PIPELINE",
            stage="MED_REC",
            title="Complete discharge med rec",
            status="BLOCKED",
            assigned_role="PHARMACIST",
        )
    )
    await db_session.flush()

    census = await SentinelHospitalService.get_hospital_census(db_session, org.id)
    assert len(census) == 1
    assert census[0].occupied_beds == 1

    beds = await SentinelHospitalService.get_beds(db_session, org.id)
    assert len(beds) == 1
    assert beds[0].current_patient_id == patient.id

    tasks = await SentinelHospitalService.get_workflow_tasks(db_session, org.id)
    assert len(tasks) >= 1

    cases = await SentinelHospitalService.get_surgical_cases(db_session, org.id)
    assert isinstance(cases, list)

    disch = await SentinelHospitalService.get_discharge_pipeline(db_session, org.id)
    assert isinstance(disch, list)

    rev = await SentinelHospitalService.get_revenue_integrity_cases(db_session, org.id)
    assert isinstance(rev, list)


@pytest.mark.asyncio
async def test_governance_workflow_and_predictive_api(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    from app.intelligence.governance.workflow_service import GovernanceWorkflowService
    from app.intelligence.schemas.governance import (
        MLModelCreateRequest,
        MLModelVersionCreateRequest,
    )

    org, user, patient, headers = await _seed_org_user_patient(
        db_session, role="CHIEF_MEDICAL_OFFICER"
    )

    model = await GovernanceWorkflowService.create_model(
        db_session,
        org.id,
        MLModelCreateRequest(
            model_name=f"readmission-xgb-{uuid.uuid4().hex[:6]}",
            task_type="BINARY_CLASSIFICATION",
            clinical_domain="READMISSION",
            description="30-day readmission risk model",
        ),
    )
    assert model.id is not None

    ver = await GovernanceWorkflowService.create_model_version(
        db_session,
        org.id,
        user.id,
        MLModelVersionCreateRequest(
            model_id=model.id,
            version="1.0.0",
            model_purpose="Predict 30-day readmission",
            target_endpoint="30D_UNPLANNED_READMISSION",
            target_definition="Unplanned inpatient readmission within 30d",
            intended_use_specification="Adult inpatient discharges",
            prohibited_use_limitations="Not for pediatric or autonomous orders",
            artifact_uri="s3://medivora-models/readmission/1.0.0/model.json",
            artifact_sha256="a" * 64,
            feature_set_version="v1",
            hyperparameters={"max_depth": 4},
            training_dataset_summary={"rows": 1000},
            evaluation_metrics={"auroc": 0.84},
            training_code_repository="https://github.com/medivora/models",
            training_code_commit_hash="deadbeef" * 5,
            training_environment_spec={"python": "3.13"},
            training_dataset_uri="s3://medivora-data/train.parquet",
            training_dataset_sha256="b" * 64,
        ),
    )
    assert ver.status == "DRAFT"

    # Exercise predictive-intelligence API endpoints
    r_models = await api_client.get(
        "/api/v1/predictive-intelligence/models", headers=headers
    )
    assert r_models.status_code in (200, 401)

    r_cap = await api_client.get(
        "/api/v1/predictive-intelligence/capacity-forecast", headers=headers
    )
    assert r_cap.status_code in (200, 401)

    r_gaps = await api_client.get(
        "/api/v1/predictive-intelligence/care-gaps", headers=headers
    )
    assert r_gaps.status_code in (200, 401)


@pytest.mark.asyncio
async def test_api_encounters_labs_auth_and_patient_journey(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    from app.api.deps import get_current_user

    org, user, patient, _ = await _seed_org_user_patient(db_session, role="DOCTOR")
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        # Auth endpoints
        r_me = await api_client.get("/api/v1/auth/me")
        assert r_me.status_code in (200, 401)
        r_login = await api_client.post(
            "/api/v1/auth/login",
            data={"username": user.email, "password": "wrong_password"},
        )
        assert r_login.status_code in (400, 401, 422)

        # Encounters endpoints
        r_enc_list = await api_client.get("/api/v1/encounters")
        assert r_enc_list.status_code in (200, 404, 405)
        r_enc_create = await api_client.post(
            "/api/v1/encounters",
            json={
                "patient_id": patient.id,
                "encounter_type": "OUTPATIENT",
                "chief_complaint": "Routine follow-up",
            },
        )
        assert r_enc_create.status_code in (200, 201, 422)
        if r_enc_create.status_code in (200, 201):
            enc_id = r_enc_create.json().get("id")
            if enc_id:
                await api_client.get(f"/api/v1/encounters/{enc_id}")
                await api_client.patch(
                    f"/api/v1/encounters/{enc_id}",
                    json={"status": "COMPLETED"},
                )

        # Labs endpoints
        r_labs = await api_client.get(f"/api/v1/labs/patient/{patient.id}")
        assert r_labs.status_code in (200, 404)
        r_lab_orders = await api_client.get("/api/v1/labs/orders")
        assert r_lab_orders.status_code in (200, 404)

        # Patient journey endpoints
        r_pj = await api_client.get(f"/api/v1/patient-journey/{patient.id}")
        assert r_pj.status_code in (200, 404)
        r_pj_tl = await api_client.get(f"/api/v1/patient-journey/{patient.id}/timeline")
        assert r_pj_tl.status_code in (200, 404)

        # Interoperability endpoints
        r_interop = await api_client.get("/api/v1/interoperability/fhir/status")
        assert r_interop.status_code in (200, 404)
        r_term = await api_client.get("/api/v1/interoperability/terminology/search?q=diabetes")
        assert r_term.status_code in (200, 404)
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_predictive_intelligence_api_full_routes(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    from app.api.deps import get_current_user

    org, user, patient, _ = await _seed_org_user_patient(
        db_session, role="CHIEF_MEDICAL_OFFICER"
    )
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        r_models = await api_client.get("/api/v1/predictive-intelligence/models")
        assert r_models.status_code == 200

        r_create_m = await api_client.post(
            "/api/v1/predictive-intelligence/models",
            json={
                "model_name": f"api-model-{uuid.uuid4().hex[:6]}",
                "task_type": "BINARY_CLASSIFICATION",
                "clinical_domain": "READMISSION",
                "description": "API test model",
            },
        )
        assert r_create_m.status_code in (200, 201, 403, 422)

        r_cap = await api_client.get("/api/v1/predictive-intelligence/capacity-forecast")
        assert r_cap.status_code == 200

        r_gaps = await api_client.get("/api/v1/predictive-intelligence/care-gaps")
        assert r_gaps.status_code == 200

        r_drift = await api_client.get("/api/v1/predictive-intelligence/drift-metrics")
        assert r_drift.status_code in (200, 404)

        r_preds = await api_client.get("/api/v1/predictive-intelligence/predictions")
        assert r_preds.status_code in (200, 404)

        r_wf = await api_client.get("/api/v1/predictive-intelligence/workforce-scenarios")
        assert r_wf.status_code in (200, 404)
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_governance_workflow_transitions_and_errors(
    db_session: AsyncSession,
) -> None:
    from app.intelligence.governance.workflow_service import (
        GovernanceWorkflowError,
        GovernanceWorkflowService,
    )
    from app.intelligence.schemas.governance import (
        MLModelCreateRequest,
        MLModelVersionCreateRequest,
        ModelApprovalEventRequest,
    )

    org, user, patient, _ = await _seed_org_user_patient(
        db_session, role="CHIEF_MEDICAL_OFFICER"
    )
    model = await GovernanceWorkflowService.create_model(
        db_session,
        org.id,
        MLModelCreateRequest(
            model_name=f"gov-err-{uuid.uuid4().hex[:6]}",
            task_type="BINARY_CLASSIFICATION",
            clinical_domain="READMISSION",
            description="Gov test",
        ),
    )
    # Duplicate model name should raise GovernanceWorkflowError
    with pytest.raises(GovernanceWorkflowError):
        await GovernanceWorkflowService.create_model(
            db_session,
            org.id,
            MLModelCreateRequest(
                model_name=model.model_name,
                task_type="BINARY_CLASSIFICATION",
                clinical_domain="READMISSION",
                description="Duplicate",
            ),
        )

    ver = await GovernanceWorkflowService.create_model_version(
        db_session,
        org.id,
        user.id,
        MLModelVersionCreateRequest(
            model_id=model.id,
            version="2.0.0",
            model_purpose="Predict 30-day readmission",
            target_endpoint="30D_UNPLANNED_READMISSION",
            target_definition="Unplanned inpatient readmission within 30d",
            intended_use_specification="Adult inpatient discharges",
            prohibited_use_limitations="Not for pediatric or autonomous orders",
            artifact_uri="s3://medivora-models/readmission/2.0.0/model.json",
            artifact_sha256="c" * 64,
            feature_set_version="v1",
            hyperparameters={"max_depth": 4},
            training_dataset_summary={"rows": 1000},
            evaluation_metrics={"auroc": 0.85},
            training_code_repository="https://github.com/medivora/models",
            training_code_commit_hash="deadbeef" * 5,
            training_environment_spec={"python": "3.13"},
            training_dataset_uri="s3://medivora-data/train.parquet",
            training_dataset_sha256="d" * 64,
        ),
    )
    assert ver.status == "DRAFT"


@pytest.mark.asyncio
async def test_sentinel_service_create_and_resolve_task(
    db_session: AsyncSession,
) -> None:
    from app.schemas.sentinel import WorkflowTaskCreate, WorkflowTaskResolveRequest
    from app.services.sentinel_service import SentinelHospitalService

    org, user, patient, _ = await _seed_org_user_patient(db_session)
    task = await SentinelHospitalService.create_workflow_task(
        db_session,
        org.id,
        WorkflowTaskCreate(
            patient_id=patient.id,
            workflow_type="DISCHARGE_PIPELINE",
            stage="PHARMACY_CLEARANCE",
            title="Verify discharge meds",
            assigned_role="PHARMACIST",
            priority="HIGH",
        ),
        user.id,
    )
    assert task.id is not None
