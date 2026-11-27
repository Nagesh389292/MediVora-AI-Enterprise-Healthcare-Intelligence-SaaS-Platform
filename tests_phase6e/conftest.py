"""
Isolated pytest fixtures for Phase 6E verification (`tests_phase6e/`).
Uses per-test temp SQLite databases (`tmp_path`) so neither `medivora.db` nor
PostgreSQL `medivora_e2e_db` / `medivora_test_db` is ever touched.
"""
from __future__ import annotations

import asyncio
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

from app.core.database import Base, get_db  # noqa: E402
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


def _cached_hash_password(raw: str) -> str:
    if raw not in _PW_HASH_CACHE:
        _PW_HASH_CACHE[raw] = hash_password(raw)
    return _PW_HASH_CACHE[raw]


def make_auth_headers(user_id: str) -> Dict[str, str]:
    token, _ = create_access_token(subject=user_id)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="session")
def _phase6e_sqlite_template(tmp_path_factory) -> Path:
    tpl_dir = tmp_path_factory.mktemp("phase6e_tpl")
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
async def phase6e_db(tmp_path, _phase6e_sqlite_template: Path) -> AsyncGenerator[AsyncSession, None]:
    db_file = tmp_path / f"phase6e_test_{uuid.uuid4().hex[:8]}.db"
    shutil.copyfile(_phase6e_sqlite_template, db_file)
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
async def seeded_interop_context(phase6e_db: AsyncSession):
    """Seeds Tenant A (complete 15-resource clinical graph) + Tenant B isolation actor."""
    db = phase6e_db
    now = datetime.now(timezone.utc)

    org_a = Organization(id="org-p6e-a", name="MediVora Metro Hospital", license_number="LIC-P6E-001")
    org_b = Organization(id="org-p6e-b", name="External Beta Clinic", license_number="LIC-P6E-002")
    db.add_all([org_a, org_b])

    pw_hash = _cached_hash_password("TestPass123!")
    admin_a = User(
        id="usr-p6e-admin-a",
        organization_id=org_a.id,
        email="admin@p6ea.org",
        hashed_password=pw_hash,
        full_name="Admin Alpha",
        role="ADMIN",
        is_active=True,
    )
    doc_a = User(
        id="usr-p6e-doc-a",
        organization_id=org_a.id,
        email="doc@p6ea.org",
        hashed_password=pw_hash,
        full_name="Dr Priya Nair",
        role="DOCTOR",
        is_active=True,
        oidc_subject="smart-sub-doc-a",
    )
    lab_a = User(
        id="usr-p6e-lab-a",
        organization_id=org_a.id,
        email="lab@p6ea.org",
        hashed_password=pw_hash,
        full_name="Lab Tech Alpha",
        role="LAB_TECH",
        is_active=True,
    )
    pat_user_a = User(
        id="usr-p6e-pat-a",
        organization_id=org_a.id,
        email="patient@p6ea.org",
        hashed_password=pw_hash,
        full_name="Rohan Sharma",
        role="PATIENT",
        is_active=True,
    )
    cg_user_a = User(
        id="usr-p6e-cg-a",
        organization_id=org_a.id,
        email="caregiver@p6ea.org",
        hashed_password=pw_hash,
        full_name="Meera Sharma",
        role="CAREGIVER",
        is_active=True,
    )
    doc_b = User(
        id="usr-p6e-doc-b",
        organization_id=org_b.id,
        email="doc@p6eb.org",
        hashed_password=pw_hash,
        full_name="Dr Beta",
        role="DOCTOR",
        is_active=True,
        oidc_subject="smart-sub-doc-b",
    )
    db.add_all([admin_a, doc_a, lab_a, pat_user_a, cg_user_a, doc_b])

    pat_a = Patient(
        id="pat-p6e-a1",
        organization_id=org_a.id,
        user_id=pat_user_a.id,
        mrn="MRN-P6E-101",
        first_name="Rohan",
        last_name="Sharma",
        date_of_birth="1974-08-19",
        gender="MALE",
        blood_group="O+",
        phone="+91-9876543210",
        email="rohan.sharma@example.org",
    )
    pat_b = Patient(
        id="pat-p6e-b1",
        organization_id=org_b.id,
        mrn="MRN-P6E-201",
        first_name="Beta",
        last_name="Patient",
        date_of_birth="1985-01-12",
        gender="FEMALE",
    )
    db.add_all([pat_a, pat_b])

    cg_auth = CaregiverAuthorization(
        id="cga-p6e-1",
        organization_id=org_a.id,
        patient_id=pat_a.id,
        caregiver_user_id=cg_user_a.id,
        relationship_type="SPOUSE",
        permissions="VIEW_TIMELINE",
        is_active=True,
        granted_by_user_id=pat_user_a.id,
    )
    db.add(cg_auth)

    enc_a = Encounter(
        id="enc-p6e-a1",
        organization_id=org_a.id,
        patient_id=pat_a.id,
        doctor_id=doc_a.id,
        encounter_type="INPATIENT",
        status="COMPLETED",
        chief_complaint="Hypertensive urgency",
        started_at=now - timedelta(days=3),
        ended_at=now - timedelta(days=1),
    )
    db.add(enc_a)

    vital_a = VitalSign(
        id="vit-p6e-a1",
        patient_id=pat_a.id,
        encounter_id=enc_a.id,
        systolic_bp=142,
        diastolic_bp=88,
        heart_rate=78,
        respiratory_rate=16,
        temperature_c=36.8,
        oxygen_saturation=98.0,
        bmi=25.4,
        recorded_at=now - timedelta(days=2),
    )
    cond_a = Condition(
        id="cond-p6e-a1",
        patient_id=pat_a.id,
        encounter_id=enc_a.id,
        code="I10",
        description="Essential hypertension",
        clinical_status="ACTIVE",
        onset_date=now - timedelta(days=30),
        recorded_at=now - timedelta(days=2),
    )
    lo_a = LabOrder(
        id="lo-p6e-a1",
        organization_id=org_a.id,
        encounter_id=enc_a.id,
        patient_id=pat_a.id,
        ordered_by=doc_a.id,
        status="COMPLETED",
        order_date=now - timedelta(days=2),
        collected_at=now - timedelta(days=2),
    )
    lr_a = LabResult(
        id="lr-p6e-a1",
        order_id=lo_a.id,
        test_name="Glucose",
        category="Biochemistry",
        result_value="118.0",
        unit="mg/dL",
        ref_low=70.0,
        ref_high=110.0,
        is_abnormal=True,
        is_critical=False,
        verified_by=lab_a.id,
        verified_at=now - timedelta(days=2),
    )
    rx_a = Prescription(
        id="rx-p6e-a1",
        encounter_id=enc_a.id,
        patient_id=pat_a.id,
        doctor_id=doc_a.id,
        status="ACTIVE",
        signed_at=now - timedelta(days=1),
    )
    rx_item_a = PrescriptionItem(
        id="rxi-p6e-a1",
        prescription_id=rx_a.id,
        medication_name="Lisinopril",
        dosage="10mg",
        frequency="Once daily",
        duration_days=30,
    )
    alg_a = Allergy(
        id="alg-p6e-a1",
        patient_id=pat_a.id,
        allergen="Penicillin",
        allergy_type="DRUG",
        severity="SEVERE",
        reaction="Urticaria",
    )
    appt_a = Appointment(
        id="appt-p6e-a1",
        organization_id=org_a.id,
        patient_id=pat_a.id,
        doctor_id=doc_a.id,
        scheduled_start=now + timedelta(days=7),
        scheduled_end=now + timedelta(days=7, minutes=30),
        status="SCHEDULED",
        reason_for_visit="Post-discharge BP follow-up",
    )
    surg_a = SurgicalCase(
        id="surg-p6e-a1",
        organization_id=org_a.id,
        patient_id=pat_a.id,
        procedure_name="Appendectomy",
        theatre_number="OT-2",
        scheduled_start=now - timedelta(days=2, hours=4),
        scheduled_end=now - timedelta(days=2, hours=2),
        lead_surgeon_id=doc_a.id,
        status="COMPLETED",
        consent_verified=True,
    )
    instr_a = PatientInstruction(
        id="instr-p6e-a1",
        organization_id=org_a.id,
        patient_id=pat_a.id,
        encounter_id=enc_a.id,
        instruction_series_id="series-p6e-1",
        version_number=1,
        instruction_scope="DISCHARGE",
        template_category="HYPERTENSION_DISCHARGE",
        clinical_content_classification="CLINICAL_INSTRUCTION",
        status="ACTIVE",
        applicable_domains_json=["cardiology"],
        author_user_id=doc_a.id,
        condition_summary_plain="Monitor blood pressure daily at home.",
        follow_up_summary="Follow up in 7 days.",
        warning_signs_json=["Severe headache", "Chest pain"],
        source_content_hash="a" * 64,
        created_at=now - timedelta(days=1),
    )
    instr_item_a = PatientInstructionItem(
        id="instri-p6e-a1",
        organization_id=org_a.id,
        patient_instruction_id=instr_a.id,
        item_type="MONITORING",
        display_order=1,
        title="Home BP Log",
        plain_language_text="Check blood pressure each morning.",
        timing_instruction="Daily 8am",
    )
    consent_a = PatientConsentRecord(
        id="cons-p6e-a1",
        organization_id=org_a.id,
        patient_id=pat_a.id,
        consent_type="DATA_SHARING_PASSPORT",
        granted=True,
        granted_at=now - timedelta(days=5),
        effective_seq=1,
        event_action="GRANT",
        created_by_user_id=pat_user_a.id,
    )
    ev_a = ClinicalFollowupEvidenceRecord(
        id="ev-p6e-a1",
        organization_id=org_a.id,
        patient_id=pat_a.id,
        index_encounter_id=enc_a.id,
        target_endpoint="30D_UNPLANNED_READMISSION",
        evidence_source_type="REGIONAL_HIE_ADT_FEED",
        source_feed_identifier="hie-p6e-feed",
        raw_payload_sha256="b" * 64,
        surveillance_start_timestamp=now - timedelta(days=1),
        surveillance_end_timestamp=now,
        coverage_days=1,
        verification_status="VERIFIED",
    )
    audit_a = AuditLog(
        organization_id=org_a.id,
        user_id=doc_a.id,
        action="CLINICAL_RECORD_CREATED",
        resource_type="Patient",
        resource_id=pat_a.id,
        details={"source": "seed"},
        timestamp=now - timedelta(hours=1),
    )

    db.add_all(
        [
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
            consent_a,
            ev_a,
            audit_a,
        ]
    )
    await db.commit()

    return {
        "db": db,
        "org_a": org_a,
        "org_b": org_b,
        "admin_a": admin_a,
        "doc_a": doc_a,
        "lab_a": lab_a,
        "pat_user_a": pat_user_a,
        "cg_user_a": cg_user_a,
        "doc_b": doc_b,
        "pat_a": pat_a,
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
        "consent_a": consent_a,
        "ev_a": ev_a,
        "audit_a": audit_a,
    }


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
