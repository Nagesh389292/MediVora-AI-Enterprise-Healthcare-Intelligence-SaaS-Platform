"""
Isolated pytest fixtures for Phase 6F Coverage & Regression Hardening (`tests_phase6f/`).
Uses session-cached empty SQLite schema templates (`shutil.copyfile`) and session-cached
Argon2id fixture hashes so tests remain isolated and fast without touching `medivora_e2e_db`.
"""
from __future__ import annotations

import asyncio
import shutil
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import AsyncGenerator, Dict

import jwt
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

from app.core.config import settings  # noqa: E402
from app.core.database import Base, get_db  # noqa: E402
from app.core.rate_limiter import auth_rate_limiter  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models.all_models import (  # noqa: E402
    Allergy,
    Appointment,
    AuditLog,
    CaregiverAuthorization,
    Condition,
    Encounter,
    LabOrder,
    LabResult,
    Organization,
    Patient,
    PatientConsentRecord,
    Prescription,
    PrescriptionItem,
    SurgicalCase,
    User,
    VitalSign,
)
from app.models.care_companion_models import PatientInstruction, PatientInstructionItem  # noqa: E402
from app.models.governance_models import ClinicalFollowupEvidenceRecord  # noqa: E402

_PW_HASH_CACHE: Dict[str, str] = {}


def cached_hash_password(raw: str) -> str:
    if raw not in _PW_HASH_CACHE:
        _PW_HASH_CACHE[raw] = hash_password(raw)
    return _PW_HASH_CACHE[raw]


def make_auth_headers(user_id: str, extra_claims: Dict[str, object] | None = None) -> Dict[str, str]:
    if not extra_claims:
        token, _ = create_access_token(subject=user_id)
        return {"Authorization": f"Bearer {token}"}
    now = datetime.now(timezone.utc)
    payload: Dict[str, object] = {
        "exp": int((now + timedelta(minutes=30)).timestamp()),
        "iat": int(now.timestamp()),
        "issued_at_ts": now.timestamp(),
        "sub": str(user_id),
        "type": "access",
        "jti": str(uuid.uuid4()),
    }
    payload.update(extra_claims)
    token = jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="session")
def _phase6f_sqlite_template(tmp_path_factory) -> Path:
    tpl_dir = tmp_path_factory.mktemp("phase6f_tpl")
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
async def phase6f_db(tmp_path, _phase6f_sqlite_template: Path) -> AsyncGenerator[Dict[str, object], None]:
    auth_rate_limiter.reset()
    db_file = tmp_path / f"phase6f_test_{uuid.uuid4().hex[:8]}.db"
    shutil.copyfile(_phase6f_sqlite_template, db_file)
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
            yield {"db": session, "session_factory": session_factory, "engine": engine}
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest_asyncio.fixture
async def seeded_phase6f_context(phase6f_db: Dict[str, object]):
    db: AsyncSession = phase6f_db["db"]  # type: ignore[assignment]
    session_factory = phase6f_db["session_factory"]
    now = datetime.now(timezone.utc)

    org_a = Organization(id="org-p6f-a", name="Phase6F Metro Hospital", license_number="LIC-P6F-001")
    org_b = Organization(id="org-p6f-b", name="Phase6F External Clinic", license_number="LIC-P6F-002")
    db.add_all([org_a, org_b])

    pw = cached_hash_password("TestPass123!")
    admin_a = User(
        id="usr-p6f-admin-a",
        organization_id=org_a.id,
        email="admin@p6fa.org",
        hashed_password=pw,
        full_name="Admin Alpha",
        role="ADMIN",
        is_active=True,
    )
    doc_a = User(
        id="usr-p6f-doc-a",
        organization_id=org_a.id,
        email="doc@p6fa.org",
        hashed_password=pw,
        full_name="Dr Alpha",
        role="DOCTOR",
        is_active=True,
        oidc_subject="smart-sub-p6f-doc-a",
    )
    inactive_doc = User(
        id="usr-p6f-inactive-doc",
        organization_id=org_a.id,
        email="inactive@p6fa.org",
        hashed_password=pw,
        full_name="Dr Inactive",
        role="DOCTOR",
        is_active=False,
        oidc_subject="smart-sub-p6f-inactive",
    )
    pat_user_a = User(
        id="usr-p6f-pat-a",
        organization_id=org_a.id,
        email="patient@p6fa.org",
        hashed_password=pw,
        full_name="Asha Patient",
        role="PATIENT",
        is_active=True,
    )
    cg_user_a = User(
        id="usr-p6f-cg-a",
        organization_id=org_a.id,
        email="caregiver@p6fa.org",
        hashed_password=pw,
        full_name="Kiran Caregiver",
        role="CAREGIVER",
        is_active=True,
    )
    registrar_a = User(
        id="usr-p6f-reg-a",
        organization_id=org_a.id,
        email="registrar@p6fa.org",
        hashed_password=pw,
        full_name="Reg Staff",
        role="REGISTRAR",
        is_active=True,
    )
    doc_b = User(
        id="usr-p6f-doc-b",
        organization_id=org_b.id,
        email="doc@p6fb.org",
        hashed_password=pw,
        full_name="Dr Beta",
        role="DOCTOR",
        is_active=True,
        oidc_subject="smart-sub-p6f-doc-b",
    )
    db.add_all([admin_a, doc_a, inactive_doc, pat_user_a, cg_user_a, registrar_a, doc_b])

    pat_a = Patient(
        id="pat-p6f-a1",
        organization_id=org_a.id,
        user_id=pat_user_a.id,
        mrn="MRN-P6F-101",
        first_name="Asha",
        last_name="Verma",
        date_of_birth="1975-05-10",
        gender="FEMALE",
    )
    pat_a2 = Patient(
        id="pat-p6f-a2",
        organization_id=org_a.id,
        mrn="MRN-P6F-102",
        first_name="Vikram",
        last_name="Rao",
        date_of_birth="1980-02-20",
        gender="MALE",
    )
    pat_b = Patient(
        id="pat-p6f-b1",
        organization_id=org_b.id,
        mrn="MRN-P6F-201",
        first_name="Beta",
        last_name="Patient",
        date_of_birth="1990-01-01",
        gender="OTHER",
    )
    db.add_all([pat_a, pat_a2, pat_b])

    cg_auth = CaregiverAuthorization(
        id="cga-p6f-1",
        organization_id=org_a.id,
        patient_id=pat_a.id,
        caregiver_user_id=cg_user_a.id,
        relationship_type="SPOUSE",
        permissions="VIEW_TIMELINE",
        is_active=True,
        granted_by_user_id=pat_user_a.id,
    )
    enc_a = Encounter(
        id="enc-p6f-a1",
        organization_id=org_a.id,
        patient_id=pat_a.id,
        doctor_id=doc_a.id,
        encounter_type="INPATIENT",
        status="IN_PROGRESS",
        chief_complaint="Chest discomfort",
        started_at=now - timedelta(hours=12),
    )
    vital_a = VitalSign(
        id="vit-p6f-a1",
        patient_id=pat_a.id,
        encounter_id=enc_a.id,
        systolic_bp=132,
        diastolic_bp=84,
        heart_rate=76,
        recorded_at=now - timedelta(hours=2),
    )
    cond_a = Condition(
        id="cond-p6f-a1",
        patient_id=pat_a.id,
        encounter_id=enc_a.id,
        code="I10",
        description="Hypertension",
        clinical_status="ACTIVE",
        recorded_at=now - timedelta(hours=4),
    )
    lo_a = LabOrder(
        id="lo-p6f-a1",
        organization_id=org_a.id,
        encounter_id=enc_a.id,
        patient_id=pat_a.id,
        ordered_by=doc_a.id,
        status="COMPLETED",
        order_date=now - timedelta(hours=5),
    )
    lr_a = LabResult(
        id="lr-p6f-a1",
        order_id=lo_a.id,
        test_name="Glucose",
        category="Biochemistry",
        result_value="102.0",
        unit="mg/dL",
        verified_at=now - timedelta(hours=3),
    )
    rx_a = Prescription(
        id="rx-p6f-a1",
        encounter_id=enc_a.id,
        patient_id=pat_a.id,
        doctor_id=doc_a.id,
        status="ACTIVE",
        signed_at=now - timedelta(hours=3),
    )
    rx_item_a = PrescriptionItem(
        id="rxi-p6f-a1",
        prescription_id=rx_a.id,
        medication_name="Atorvastatin",
        dosage="20mg",
        frequency="Once nightly",
        duration_days=30,
    )
    alg_a = Allergy(
        id="alg-p6f-a1",
        patient_id=pat_a.id,
        allergen="Latex",
        allergy_type="ENVIRONMENTAL",
        severity="MODERATE",
    )
    appt_a = Appointment(
        id="appt-p6f-a1",
        organization_id=org_a.id,
        patient_id=pat_a.id,
        doctor_id=doc_a.id,
        scheduled_start=now + timedelta(days=2),
        scheduled_end=now + timedelta(days=2, minutes=30),
        status="SCHEDULED",
    )
    surg_a = SurgicalCase(
        id="surg-p6f-a1",
        organization_id=org_a.id,
        patient_id=pat_a.id,
        procedure_name="Cholecystectomy",
        theatre_number="OT-1",
        scheduled_start=now - timedelta(days=1, hours=4),
        scheduled_end=now - timedelta(days=1, hours=2),
        lead_surgeon_id=doc_a.id,
        status="COMPLETED",
        consent_verified=True,
    )
    instr_a = PatientInstruction(
        id="instr-p6f-a1",
        organization_id=org_a.id,
        patient_id=pat_a.id,
        encounter_id=enc_a.id,
        instruction_series_id="series-p6f-1",
        version_number=1,
        instruction_scope="DISCHARGE",
        template_category="GENERAL",
        clinical_content_classification="CLINICAL_INSTRUCTION",
        status="ACTIVE",
        applicable_domains_json=["cardiology"],
        author_user_id=doc_a.id,
        condition_summary_plain="Monitor BP daily.",
        follow_up_summary="Follow up in 1 week.",
        warning_signs_json=["Chest pain"],
        source_content_hash="c" * 64,
        created_at=now - timedelta(hours=6),
    )
    instr_item_a = PatientInstructionItem(
        id="instri-p6f-a1",
        organization_id=org_a.id,
        patient_instruction_id=instr_a.id,
        item_type="MONITORING",
        display_order=1,
        title="BP Log",
        plain_language_text="Check BP daily",
        timing_instruction="Morning",
    )
    ev_a = ClinicalFollowupEvidenceRecord(
        id="ev-p6f-a1",
        organization_id=org_a.id,
        patient_id=pat_a.id,
        index_encounter_id=enc_a.id,
        target_endpoint="30D_UNPLANNED_READMISSION",
        evidence_source_type="REGIONAL_HIE_ADT_FEED",
        source_feed_identifier="hie-p6f-feed",
        raw_payload_sha256="d" * 64,
        surveillance_start_timestamp=now - timedelta(days=1),
        surveillance_end_timestamp=now,
        coverage_days=1,
        verification_status="VERIFIED",
    )
    audit_a = AuditLog(
        organization_id=org_a.id,
        user_id=doc_a.id,
        action="FHIR_SEED_AUDIT",
        resource_type="Patient",
        resource_id=pat_a.id,
        details={"ok": True},
        timestamp=now - timedelta(minutes=30),
    )
    consent_a = PatientConsentRecord(
        id="cons-p6f-a1",
        organization_id=org_a.id,
        patient_id=pat_a.id,
        consent_type="DATA_SHARING_PASSPORT",
        granted=True,
        granted_at=now - timedelta(days=2),
        effective_seq=1,
        event_action="GRANT",
        created_by_user_id=pat_user_a.id,
    )
    consent_cg = PatientConsentRecord(
        id="cons-p6f-cg1",
        organization_id=org_a.id,
        patient_id=pat_a.id,
        consent_type="CAREGIVER_ACCESS",
        granted=True,
        granted_at=now - timedelta(days=2),
        effective_seq=1,
        event_action="GRANT",
        created_by_user_id=pat_user_a.id,
    )
    db.add_all(
        [
            cg_auth,
            enc_a,
            vital_a,
            cond_a,
            lo_a,
            lr_a,
            rx_a,
            rx_item_a,
            alg_a,
            appt_a,
            surg_a,
            instr_a,
            instr_item_a,
            ev_a,
            audit_a,
            consent_a,
            consent_cg,
        ]
    )
    await db.commit()
    await db.refresh(audit_a)

    return {
        "db": db,
        "session_factory": session_factory,
        "org_a": org_a,
        "org_b": org_b,
        "admin_a": admin_a,
        "doc_a": doc_a,
        "inactive_doc": inactive_doc,
        "pat_user_a": pat_user_a,
        "cg_user_a": cg_user_a,
        "registrar_a": registrar_a,
        "doc_b": doc_b,
        "pat_a": pat_a,
        "pat_a2": pat_a2,
        "pat_b": pat_b,
        "enc_a": enc_a,
        "vital_a": vital_a,
        "cond_a": cond_a,
        "lo_a": lo_a,
        "lr_a": lr_a,
        "rx_a": rx_a,
        "alg_a": alg_a,
        "appt_a": appt_a,
        "surg_a": surg_a,
        "instr_a": instr_a,
        "ev_a": ev_a,
        "audit_a": audit_a,
        "consent_a": consent_a,
    }


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
