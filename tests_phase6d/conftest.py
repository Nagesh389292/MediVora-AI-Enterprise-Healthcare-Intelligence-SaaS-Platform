"""
Isolated pytest fixtures for Phase 6D verification (`tests_phase6d/`).
Uses per-test temp SQLite databases (`tmp_path`) so neither `medivora.db` nor
PostgreSQL `medivora_e2e_db` / `medivora_test_db` is ever touched.
"""
from __future__ import annotations

import asyncio
import json
import shutil
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import AsyncGenerator, Dict

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import Base, get_db  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.intelligence.governance.workflow_service import GovernanceWorkflowService  # noqa: E402
from app.intelligence.models.loader import GovernedModelLoader  # noqa: E402
from app.intelligence.schemas.governance import (  # noqa: E402
    MLModelCreateRequest,
    MLModelVersionCreateRequest,
    ModelApprovalEventRequest,
)
from app.main import app  # noqa: E402
from app.models.all_models import (  # noqa: E402
    Condition,
    Encounter,
    LabOrder,
    LabResult,
    Organization,
    Patient,
    Prescription,
    User,
    VitalSign,
)

EVAL_REPORT = ROOT_DIR / "docs" / "ml" / "model_evaluation_report.json"

_PW_HASH_CACHE: Dict[str, str] = {}


def _cached_hash_password(raw: str) -> str:
    if raw not in _PW_HASH_CACHE:
        _PW_HASH_CACHE[raw] = hash_password(raw)
    return _PW_HASH_CACHE[raw]


@pytest.fixture(scope="session")
def _phase6d_sqlite_template(tmp_path_factory) -> Path:
    tpl_dir = tmp_path_factory.mktemp("phase6d_tpl")
    tpl_db = tpl_dir / "template.db"

    async def _build() -> None:
        engine = create_async_engine(f"sqlite+aiosqlite:///{tpl_db.as_posix()}", echo=False)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        finally:
            await engine.dispose()

    asyncio.run(_build())
    return tpl_db


@pytest.fixture(autouse=True)
def _reset_loader_cache():
    GovernedModelLoader.clear_model_cache()
    yield
    GovernedModelLoader.clear_model_cache()


@pytest_asyncio.fixture
async def phase6d_db(tmp_path, _phase6d_sqlite_template: Path) -> AsyncGenerator[AsyncSession, None]:
    db_file = tmp_path / f"phase6d_test_{uuid.uuid4().hex[:8]}.db"
    shutil.copyfile(_phase6d_sqlite_template, db_file)
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}", echo=False)

    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as sess:
            try:
                yield sess
                await sess.commit()
            except Exception:
                await sess.rollback()
                raise

    app.dependency_overrides[get_db] = override_get_db
    try:
        async with session_factory() as session:
            yield session
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


async def approve_version_as_governed(
    db: AsyncSession,
    org_id: str,
    model_id: str,
    creator_id: str,
    admin_id: str,
    doctor_id: str,
    *,
    version: str,
    target_endpoint: str,
    artifact_uri: str,
    artifact_sha256: str,
    feature_set_version: str = "feat-v1.0.0",
    deployment_stage: str = "CHAMPION",
    manifest_signature: str | None = None,
) -> object:
    ver = await GovernanceWorkflowService.create_model_version(
        db,
        org_id,
        creator_id,
        MLModelVersionCreateRequest(
            model_id=model_id,
            version=version,
            model_purpose=f"{target_endpoint} risk stratification",
            target_endpoint=target_endpoint,
            target_definition="Synthea 30d outcome proxy",
            intended_use_specification="Decision support only (SYNTHETIC_WORKFLOW_VALIDATION_ONLY)",
            prohibited_use_limitations="No autonomous clinical actions",
            artifact_uri=artifact_uri,
            artifact_sha256=artifact_sha256,
            feature_set_version=feature_set_version,
            hyperparameters={"family": "logistic_regression_baseline"},
            training_dataset_summary={"source": "Synthea"},
            evaluation_metrics={"auroc": 0.83},
            training_code_repository="https://github.com/medivora-ai/phase6d",
            training_code_commit_hash="0" * 40,
            training_environment_spec={"python": "3.13"},
            training_dataset_uri="ml/data/phase5_ground_truth_cohort.csv",
            training_dataset_sha256="0" * 64,
        ),
    )
    await GovernanceWorkflowService.transition_model_version(db, org_id, ver.id, "EVALUATED")
    await GovernanceWorkflowService.transition_model_version(db, org_id, ver.id, "CANDIDATE")
    await GovernanceWorkflowService.record_approval_event(
        db,
        org_id,
        ver.id,
        admin_id,
        ModelApprovalEventRequest(event_type="SUBMITTED_FOR_REVIEW", review_decision="SUBMITTED", review_notes="Submit"),
    )
    await GovernanceWorkflowService.record_approval_event(
        db,
        org_id,
        ver.id,
        admin_id,
        ModelApprovalEventRequest(event_type="TECHNICAL_APPROVAL", review_decision="APPROVED", review_notes="Tech ok"),
    )
    await GovernanceWorkflowService.record_approval_event(
        db,
        org_id,
        ver.id,
        doctor_id,
        ModelApprovalEventRequest(
            event_type="CLINICAL_APPROVAL",
            review_decision="APPROVED",
            review_notes="Clin ok",
            ethical_bias_attestation="Checked subgroup uncertainty",
        ),
    )
    ver.deployment_stage = deployment_stage
    if manifest_signature is not None:
        ver.manifest_signature = manifest_signature
    await db.commit()
    await db.refresh(ver)
    return ver


@pytest_asyncio.fixture
async def seeded_phase6d_context(phase6d_db: AsyncSession):
    """Creates Tenant A + Tenant B actors, patient, discharged encounter at T-35d, vitals/labs, and CHAMPION Model A."""
    org_a = Organization(id="org-p6d-a", name="Phase6D Hospital A")
    org_b = Organization(id="org-p6d-b", name="Phase6D Hospital B")
    phase6d_db.add_all([org_a, org_b])

    pw_hash = _cached_hash_password("TestPass123!")
    creator = User(
        id="usr-p6d-creator",
        organization_id=org_a.id,
        email="creator@p6d.org",
        hashed_password=pw_hash,
        full_name="ML Creator",
        role="DOCTOR",
        is_active=True,
    )
    admin = User(
        id="usr-p6d-admin",
        organization_id=org_a.id,
        email="admin@p6d.org",
        hashed_password=pw_hash,
        full_name="Tech Admin",
        role="ADMIN",
        is_active=True,
    )
    doctor = User(
        id="usr-p6d-doc",
        organization_id=org_a.id,
        email="doc@p6d.org",
        hashed_password=pw_hash,
        full_name="Clinical Reviewer",
        role="DOCTOR",
        is_active=True,
    )
    registrar = User(
        id="usr-p6d-reg",
        organization_id=org_a.id,
        email="reg@p6d.org",
        hashed_password=pw_hash,
        full_name="Outcome Registrar",
        role="REGISTRAR",
        is_active=True,
    )
    phase6d_db.add_all([creator, admin, doctor, registrar])

    patient = Patient(
        id="pat-p6d-1",
        organization_id=org_a.id,
        mrn="MRN-P6D-001",
        first_name="Asha",
        last_name="Verma",
        date_of_birth="1952-03-14",
        gender="FEMALE",
    )
    phase6d_db.add(patient)

    now = datetime.now(timezone.utc)
    idx_ts = now - timedelta(days=35)
    enc = Encounter(
        id="enc-p6d-1",
        organization_id=org_a.id,
        patient_id=patient.id,
        doctor_id=doctor.id,
        encounter_type="INPATIENT",
        status="COMPLETED",
        chief_complaint="Acute decompensated heart failure",
        started_at=idx_ts - timedelta(days=3),
        ended_at=idx_ts,
    )
    prior_1 = Encounter(
        id="enc-p6d-prior1",
        organization_id=org_a.id,
        patient_id=patient.id,
        doctor_id=doctor.id,
        encounter_type="INPATIENT",
        status="COMPLETED",
        started_at=idx_ts - timedelta(days=90),
        ended_at=idx_ts - timedelta(days=86),
    )
    prior_2 = Encounter(
        id="enc-p6d-prior2",
        organization_id=org_a.id,
        patient_id=patient.id,
        doctor_id=doctor.id,
        encounter_type="EMERGENCY",
        status="COMPLETED",
        started_at=idx_ts - timedelta(days=40),
        ended_at=idx_ts - timedelta(days=39),
    )
    phase6d_db.add_all([enc, prior_1, prior_2])

    vital_ok = VitalSign(
        id="vit-p6d-ok",
        patient_id=patient.id,
        encounter_id=enc.id,
        systolic_bp=158,
        diastolic_bp=94,
        heart_rate=108,
        respiratory_rate=24,
        bmi=31.2,
        recorded_at=idx_ts - timedelta(hours=3),
    )
    lab_order = LabOrder(
        id="lo-p6d-1",
        organization_id=org_a.id,
        patient_id=patient.id,
        encounter_id=enc.id,
        ordered_by=doctor.id,
        status="COMPLETED",
        order_date=idx_ts - timedelta(hours=6),
        collected_at=idx_ts - timedelta(hours=5),
    )
    lab_glu = LabResult(
        id="lr-p6d-glu",
        order_id=lab_order.id,
        test_name="Glucose",
        category="Biochemistry",
        result_value="148.0",
        unit="mg/dL",
        verified_at=idx_ts - timedelta(hours=4),
    )
    lab_cr = LabResult(
        id="lr-p6d-cr",
        order_id=lab_order.id,
        test_name="Creatinine",
        category="Biochemistry",
        result_value="1.4",
        unit="mg/dL",
        verified_at=idx_ts - timedelta(hours=4),
    )
    lab_bun = LabResult(
        id="lr-p6d-bun",
        order_id=lab_order.id,
        test_name="Urea Nitrogen",
        category="Biochemistry",
        result_value="22.0",
        unit="mg/dL",
        verified_at=idx_ts - timedelta(hours=4),
    )
    cond = Condition(
        id="cond-p6d-1",
        patient_id=patient.id,
        encounter_id=enc.id,
        description="Chronic heart failure",
        clinical_status="ACTIVE",
        recorded_at=idx_ts - timedelta(days=10),
    )
    rx = Prescription(
        id="rx-p6d-1",
        encounter_id=enc.id,
        patient_id=patient.id,
        doctor_id=doctor.id,
        status="ACTIVE",
        signed_at=idx_ts - timedelta(hours=2),
    )
    phase6d_db.add_all([vital_ok, lab_order, lab_glu, lab_cr, lab_bun, cond, rx])
    await phase6d_db.commit()

    report = json.loads(EVAL_REPORT.read_text(encoding="utf-8"))
    manifest = report["models"]["30D_UNPLANNED_READMISSION"]
    model = await GovernanceWorkflowService.create_model(
        phase6d_db,
        org_a.id,
        MLModelCreateRequest(
            model_name="medivora_readmission_30d",
            task_type="BINARY_CLASSIFICATION",
            clinical_domain="READMISSION",
            description="Phase 6D Test Model A",
        ),
    )
    ver = await approve_version_as_governed(
        phase6d_db,
        org_a.id,
        model.id,
        creator.id,
        admin.id,
        doctor.id,
        version="v1.0.0",
        target_endpoint="30D_UNPLANNED_READMISSION",
        artifact_uri=manifest["artifact_uri"],
        artifact_sha256=manifest["artifact_sha256"],
        feature_set_version=manifest["feature_set_version"],
        deployment_stage="CHAMPION",
    )

    return {
        "db": phase6d_db,
        "org_a": org_a,
        "org_b": org_b,
        "creator": creator,
        "admin": admin,
        "doctor": doctor,
        "registrar": registrar,
        "patient": patient,
        "encounter": enc,
        "index_ts": idx_ts,
        "model": model,
        "model_version": ver,
        "manifest": manifest,
    }
