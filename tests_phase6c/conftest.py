"""
Isolated multi-hospital pytest fixtures for Phase 6C Enterprise Security Verification.
Seeds two completely independent synthetic hospitals (Hospital A & Hospital B) in per-test
SQLite databases so live PostgreSQL/dev DB state is untouched unless an explicit PG RLS test runs.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import uuid
from typing import AsyncGenerator, Dict

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.database import Base, get_db
from app.core.rate_limiter import auth_rate_limiter
from app.core.security import hash_password
from app.main import app
from app.models.all_models import (
    Encounter,
    LabOrder,
    LabResult,
    Organization,
    Patient,
    PatientDischargeInstruction,
    TreatmentCostEstimate,
    User,
    VitalSign,
)
from app.models.governance_models import WorkforceCapacityScenario

_PW_HASH_CACHE: Dict[str, str] = {}


def _cached_hash_password(raw: str) -> str:
    if raw not in _PW_HASH_CACHE:
        _PW_HASH_CACHE[raw] = hash_password(raw)
    return _PW_HASH_CACHE[raw]


@pytest.fixture(scope="session")
def _phase6c_sqlite_template(tmp_path_factory) -> Path:
    tpl_dir = tmp_path_factory.mktemp("phase6c_tpl")
    tpl_db = tpl_dir / "template.db"

    async def _build() -> None:
        engine = create_async_engine(f"sqlite+aiosqlite:///{tpl_db.as_posix()}", echo=False, future=True)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        finally:
            await engine.dispose()

    asyncio.run(_build())
    return tpl_db


@pytest_asyncio.fixture
async def phase6c_env(tmp_path, _phase6c_sqlite_template: Path) -> AsyncGenerator[Dict[str, object], None]:
    auth_rate_limiter.reset()
    db_file = tmp_path / f"phase6c_{uuid.uuid4().hex[:8]}.db"
    shutil.copyfile(_phase6c_sqlite_template, db_file)
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    engine = create_async_engine(db_url, echo=False, future=True)

    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )

    now = datetime.now(timezone.utc)
    org_a_id = str(uuid.uuid4())
    org_b_id = str(uuid.uuid4())
    dr_a_id = str(uuid.uuid4())
    admin_a_id = str(uuid.uuid4())
    pat_a_id = str(uuid.uuid4())
    pat_a_user_id = str(uuid.uuid4())
    enc_a_id = str(uuid.uuid4())
    lab_a_id = str(uuid.uuid4())
    inst_a_id = str(uuid.uuid4())
    est_a_id = str(uuid.uuid4())

    dr_b_id = str(uuid.uuid4())
    admin_b_id = str(uuid.uuid4())
    pat_b_id = str(uuid.uuid4())
    enc_b_id = str(uuid.uuid4())

    async with session_factory() as db:
        db.add_all([
            Organization(id=org_a_id, name="Hospital Alpha General", license_number="LIC-ALPHA-01"),
            Organization(id=org_b_id, name="Hospital Beta Memorial", license_number="LIC-BETA-02"),
        ])
        pw = _cached_hash_password("SecurePass@2026!")
        db.add_all([
            User(
                id=dr_a_id,
                organization_id=org_a_id,
                email="dr.alpha@hospital-a.example.com",
                hashed_password=pw,
                full_name="Dr. Alpha One",
                role="DOCTOR",
                is_active=True,
                oidc_subject="oidc-sub-dr-alpha",
            ),
            User(
                id=admin_a_id,
                organization_id=org_a_id,
                email="admin.alpha@hospital-a.example.com",
                hashed_password=pw,
                full_name="Admin Alpha",
                role="ADMIN",
                is_active=True,
            ),
            User(
                id=pat_a_user_id,
                organization_id=org_a_id,
                email="pat.alpha@hospital-a.example.com",
                hashed_password=pw,
                full_name="Patient Alpha",
                role="PATIENT",
                is_active=True,
            ),
            User(
                id=dr_b_id,
                organization_id=org_b_id,
                email="dr.beta@hospital-b.example.com",
                hashed_password=pw,
                full_name="Dr. Beta Two",
                role="DOCTOR",
                is_active=True,
                oidc_subject="oidc-sub-dr-beta",
            ),
            User(
                id=admin_b_id,
                organization_id=org_b_id,
                email="admin.beta@hospital-b.example.com",
                hashed_password=pw,
                full_name="Admin Beta",
                role="ADMIN",
                is_active=True,
            ),
        ])
        db.add_all([
            Patient(
                id=pat_a_id,
                organization_id=org_a_id,
                user_id=pat_a_user_id,
                mrn="MRN-ALPHA-1001",
                first_name="Aarav",
                last_name="AlphaSecret",
                date_of_birth="1980-03-14",
                gender="MALE",
                blood_group="O+",
                phone="+91-9876501122",
                email="aarav.secret@example.com",
            ),
            Patient(
                id=pat_b_id,
                organization_id=org_b_id,
                mrn="MRN-BETA-2001",
                first_name="Meera",
                last_name="BetaPatient",
                date_of_birth="1985-08-22",
                gender="FEMALE",
                blood_group="A+",
                phone="+91-9988776655",
                email="meera.beta@example.com",
            ),
        ])
        db.add_all([
            Encounter(
                id=enc_a_id,
                organization_id=org_a_id,
                patient_id=pat_a_id,
                doctor_id=dr_a_id,
                encounter_type="INPATIENT",
                status="COMPLETED",
                chief_complaint="Acute exacerbation of CHF",
                started_at=now - timedelta(days=3),
                ended_at=now - timedelta(hours=6),
            ),
            Encounter(
                id=enc_b_id,
                organization_id=org_b_id,
                patient_id=pat_b_id,
                doctor_id=dr_b_id,
                encounter_type="OUTPATIENT",
                status="COMPLETED",
                chief_complaint="Routine cardiology follow-up",
                started_at=now - timedelta(days=1),
                ended_at=now - timedelta(hours=2),
            ),
        ])
        db.add(
            VitalSign(
                id=str(uuid.uuid4()),
                patient_id=pat_a_id,
                encounter_id=enc_a_id,
                heart_rate=96,
                systolic_bp=138,
                diastolic_bp=88,
                temperature_c=37.1,
                oxygen_saturation=95.0,
                respiratory_rate=20,
                recorded_at=now - timedelta(hours=8),
            )
        )
        db.add(
            LabOrder(
                id=lab_a_id,
                organization_id=org_a_id,
                encounter_id=enc_a_id,
                patient_id=pat_a_id,
                ordered_by=dr_a_id,
                status="ORDERED",
                priority="STAT",
                specimen_type="Blood",
                order_date=now - timedelta(hours=10),
            )
        )
        db.add(
            LabResult(
                id=str(uuid.uuid4()),
                order_id=lab_a_id,
                test_name="Serum Potassium",
                category="Chemistry",
                result_value="PENDING",
                unit="mmol/L",
                ref_low=3.5,
                ref_high=5.1,
            )
        )
        db.add(
            PatientDischargeInstruction(
                id=inst_a_id,
                organization_id=org_a_id,
                patient_id=pat_a_id,
                encounter_id=enc_a_id,
                condition_summary_plain="CHF follow-up care plan",
                medication_schedule_json={"items": ["Furosemide 20mg"]},
                warning_signs_json=["Sudden dyspnea"],
                follow_up_instructions="Low sodium diet and cardiology follow-up in 7 days",
                emergency_contact_info="108",
                patient_understood=False,
            )
        )
        db.add(
            TreatmentCostEstimate(
                id=est_a_id,
                organization_id=org_a_id,
                patient_id=pat_a_id,
                encounter_id=enc_a_id,
                service_category="CARDIOLOGY_ADMISSION",
                estimated_total=120000.0,
                insurance_covered_estimate=95000.0,
                patient_estimated_share=25000.0,
                actual_billed_amount=125000.0,
                insurance_preauth_status="APPROVED",
            )
        )
        db.add(
            WorkforceCapacityScenario(
                id=str(uuid.uuid4()),
                organization_id=org_a_id,
                created_by_user_id=dr_a_id,
                scenario_name="Alpha Private Staffing Scenario",
                practice_area="ALL",
                demand_growth_pct=5.0,
                best_case_upside_pct=15.0,
                forecast_snapshot={"horizon": "3Q", "confidential": True},
            )
        )
        await db.commit()

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield {
            "client": client,
            "session_factory": session_factory,
            "org_a_id": org_a_id,
            "org_b_id": org_b_id,
            "dr_a_id": dr_a_id,
            "admin_a_id": admin_a_id,
            "pat_a_id": pat_a_id,
            "enc_a_id": enc_a_id,
            "lab_a_id": lab_a_id,
            "inst_a_id": inst_a_id,
            "est_a_id": est_a_id,
            "dr_b_id": dr_b_id,
            "admin_b_id": admin_b_id,
            "pat_b_id": pat_b_id,
            "enc_b_id": enc_b_id,
        }

    app.dependency_overrides.clear()
    await engine.dispose()
