"""
Isolated pytest fixtures for Phase 5 verification (`tests_phase5/`).
Uses per-test temp SQLite databases for API/workflow tests so neither `medivora.db`
nor PostgreSQL `medivora_db` / `medivora_test_db` state is mutated during test runs.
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
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import Base, get_db
from app.core.security import hash_password
from app.intelligence.governance.workflow_service import GovernanceWorkflowService
from app.intelligence.schemas.governance import (
    MLModelCreateRequest,
    MLModelVersionCreateRequest,
    ModelApprovalEventRequest,
)
from app.main import app
from app.models.all_models import (
    Condition,
    Encounter,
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
def _phase5_sqlite_template(tmp_path_factory) -> Path:
    tpl_dir = tmp_path_factory.mktemp("phase5_tpl")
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


@pytest_asyncio.fixture
async def phase5_db(tmp_path, _phase5_sqlite_template: Path) -> AsyncGenerator[AsyncSession, None]:
    db_file = tmp_path / f"phase5_test_{uuid.uuid4().hex[:8]}.db"
    shutil.copyfile(_phase5_sqlite_template, db_file)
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


@pytest_asyncio.fixture
async def seeded_org_context(phase5_db: AsyncSession):
    """Creates Tenant A + Tenant B actors, patient, discharged encounter, vitals, and an APPROVED Model A."""
    org_a = Organization(id="org-phase5-a", name="Phase5 Test Hospital A")
    org_b = Organization(id="org-phase5-b", name="Phase5 Test Hospital B")
    phase5_db.add_all([org_a, org_b])

    pw_hash = _cached_hash_password("TestPass123!")
    creator = User(
        id="usr-p5-creator",
        organization_id=org_a.id,
        email="creator@p5.org",
        hashed_password=pw_hash,
        full_name="ML Creator",
        role="DOCTOR",
        is_active=True,
    )
    admin = User(
        id="usr-p5-admin",
        organization_id=org_a.id,
        email="admin@p5.org",
        hashed_password=pw_hash,
        full_name="Tech Admin",
        role="ADMIN",
        is_active=True,
    )
    doctor = User(
        id="usr-p5-doc",
        organization_id=org_a.id,
        email="doc@p5.org",
        hashed_password=pw_hash,
        full_name="Clinical Reviewer",
        role="DOCTOR",
        is_active=True,
    )
    quality = User(
        id="usr-p5-qual",
        organization_id=org_a.id,
        email="quality@p5.org",
        hashed_password=pw_hash,
        full_name="Quality Director",
        role="QUALITY_DIRECTOR",
        is_active=True,
    )
    lab = User(
        id="usr-p5-lab",
        organization_id=org_a.id,
        email="lab@p5.org",
        hashed_password=pw_hash,
        full_name="Lab Tech",
        role="LAB_TECH",
        is_active=True,
    )
    doc_b = User(
        id="usr-p5-doc-b",
        organization_id=org_b.id,
        email="docb@p5b.org",
        hashed_password=pw_hash,
        full_name="Other Tenant Doctor",
        role="DOCTOR",
        is_active=True,
    )
    phase5_db.add_all([creator, admin, doctor, quality, lab, doc_b])

    patient = Patient(
        id="pat-p5-1",
        organization_id=org_a.id,
        mrn="MRN-P5-001",
        first_name="Asha",
        last_name="Verma",
        date_of_birth="1952-03-14",
        gender="FEMALE",
    )
    phase5_db.add(patient)

    now = datetime.now(timezone.utc)
    idx_ts = now - timedelta(days=35)
    enc = Encounter(
        id="enc-p5-1",
        organization_id=org_a.id,
        patient_id=patient.id,
        doctor_id=doctor.id,
        encounter_type="INPATIENT",
        status="COMPLETED",
        chief_complaint="Acute decompensated heart failure",
        started_at=idx_ts - timedelta(days=4),
        ended_at=idx_ts,
    )
    # Past encounters to increase predicted readmission probability + completeness >= 0.70
    prior_1 = Encounter(
        id="enc-p5-prior1",
        organization_id=org_a.id,
        patient_id=patient.id,
        doctor_id=doctor.id,
        encounter_type="INPATIENT",
        status="COMPLETED",
        started_at=idx_ts - timedelta(days=60),
        ended_at=idx_ts - timedelta(days=56),
    )
    prior_2 = Encounter(
        id="enc-p5-prior2",
        organization_id=org_a.id,
        patient_id=patient.id,
        doctor_id=doctor.id,
        encounter_type="EMERGENCY",
        status="COMPLETED",
        started_at=idx_ts - timedelta(days=30),
        ended_at=idx_ts - timedelta(days=29),
    )
    phase5_db.add_all([enc, prior_1, prior_2])

    # Pre-index vital sign (<= idx_ts)
    vital_ok = VitalSign(
        id="vit-p5-ok",
        patient_id=patient.id,
        encounter_id=enc.id,
        systolic_bp=158,
        diastolic_bp=94,
        heart_rate=108,
        respiratory_rate=24,
        bmi=31.2,
        recorded_at=idx_ts - timedelta(hours=3),
    )
    # Future vital sign (> idx_ts) — must NEVER leak into index_ts extraction!
    vital_future = VitalSign(
        id="vit-p5-future",
        patient_id=patient.id,
        encounter_id=enc.id,
        systolic_bp=99,
        diastolic_bp=60,
        heart_rate=55,
        respiratory_rate=12,
        bmi=22.0,
        recorded_at=idx_ts + timedelta(hours=12),
    )
    phase5_db.add_all([vital_ok, vital_future])
    phase5_db.add(
        Condition(
            id="cond-p5-1",
            patient_id=patient.id,
            encounter_id=enc.id,
            description="Chronic heart failure",
            clinical_status="ACTIVE",
            recorded_at=idx_ts - timedelta(days=10),
        )
    )
    phase5_db.add(
        Prescription(
            id="rx-p5-1",
            encounter_id=enc.id,
            patient_id=patient.id,
            doctor_id=doctor.id,
            status="ACTIVE",
            signed_at=idx_ts - timedelta(hours=2),
        )
    )
    await phase5_db.commit()

    # Register & approve Model A using trained Task 1B artifact
    report = json.loads(EVAL_REPORT.read_text(encoding="utf-8"))
    manifest = report["models"]["30D_UNPLANNED_READMISSION"]
    model = await GovernanceWorkflowService.create_model(
        phase5_db,
        org_a.id,
        MLModelCreateRequest(
            model_name="medivora_readmission_30d",
            task_type="BINARY_CLASSIFICATION",
            clinical_domain="READMISSION",
            description="Test Model A",
        ),
    )
    ver = await GovernanceWorkflowService.create_model_version(
        phase5_db,
        org_a.id,
        creator.id,
        MLModelVersionCreateRequest(
            model_id=model.id,
            version="v1.0.0",
            model_purpose="30-day readmission risk stratification",
            target_endpoint="30D_UNPLANNED_READMISSION",
            target_definition="Synthea 30d readmission proxy",
            intended_use_specification="Decision support only",
            prohibited_use_limitations="No autonomous decisions",
            artifact_uri=manifest["artifact_uri"],
            artifact_sha256=manifest["artifact_sha256"],
            feature_set_version=manifest["feature_set_version"],
            hyperparameters={"base": manifest["base_algorithm"]},
            training_dataset_summary=report["cohort_summary"],
            evaluation_metrics=manifest["calibrated_champion_holdout"],
            training_code_repository="https://github.com/medivora-ai/phase5",
            training_code_commit_hash=manifest["training_code_commit_hash"],
            training_environment_spec={"python": "3.13"},
            training_dataset_uri=manifest["training_dataset_uri"],
            training_dataset_sha256=manifest["training_dataset_sha256"],
        ),
    )
    await GovernanceWorkflowService.transition_model_version(phase5_db, org_a.id, ver.id, "EVALUATED")
    await GovernanceWorkflowService.transition_model_version(phase5_db, org_a.id, ver.id, "CANDIDATE")
    await GovernanceWorkflowService.record_approval_event(
        phase5_db, org_a.id, ver.id, admin.id,
        ModelApprovalEventRequest(event_type="SUBMITTED_FOR_REVIEW", review_decision="SUBMITTED", review_notes="Test submit"),
    )
    await GovernanceWorkflowService.record_approval_event(
        phase5_db, org_a.id, ver.id, admin.id,
        ModelApprovalEventRequest(event_type="TECHNICAL_APPROVAL", review_decision="APPROVED", review_notes="Tech ok"),
    )
    await GovernanceWorkflowService.record_approval_event(
        phase5_db, org_a.id, ver.id, doctor.id,
        ModelApprovalEventRequest(event_type="CLINICAL_APPROVAL", review_decision="APPROVED", review_notes="Clin ok", ethical_bias_attestation="Checked"),
    )

    return {
        "db": phase5_db,
        "org_a": org_a,
        "org_b": org_b,
        "creator": creator,
        "admin": admin,
        "doctor": doctor,
        "quality": quality,
        "lab": lab,
        "doc_b": doc_b,
        "patient": patient,
        "encounter": enc,
        "index_ts": idx_ts,
        "model": model,
        "model_version": ver,
        "manifest": manifest,
    }


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
