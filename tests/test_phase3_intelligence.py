import os
import sys
import uuid
import pytest
import pytest_asyncio
from datetime import datetime, timezone, timedelta
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

sys.path.append(os.path.abspath('medivora-ai/backend'))

from app.main import app
from app.core.security import hash_password, create_access_token
from app.models.all_models import (
    Organization, User, Patient, Encounter, VitalSign, LabOrder, LabResult, AlertNotification, AuditLog
)
from conftest import TestSessionLocal


@pytest_asyncio.fixture(loop_scope="function")
async def intelligence_fixtures():
    """Seed test fixtures for clinical intelligence testing."""
    async with TestSessionLocal() as session:
        # Organization 1 (Primary)
        org1 = Organization(id="org-alpha-1", name="Alpha Medical Center", license_number="LIC-ALPHA-01")
        # Organization 2 (External)
        org2 = Organization(id="org-beta-2", name="Beta Hospital System", license_number="LIC-BETA-02")
        session.add_all([org1, org2])
        await session.flush()

        # Doctor 1 in Org 1
        doctor1 = User(
            id="user-doc-alpha",
            organization_id=org1.id,
            email="dr.alpha@hospital.com",
            hashed_password=hash_password("Doctor@123"),
            full_name="Dr. Alpha Sharma, MD",
            role="DOCTOR",
            is_active=True
        )
        # Doctor 2 in Org 2 (External)
        doctor2 = User(
            id="user-doc-beta",
            organization_id=org2.id,
            email="dr.beta@hospital.com",
            hashed_password=hash_password("Doctor@123"),
            full_name="Dr. Beta Gupta, MD",
            role="DOCTOR",
            is_active=True
        )
        # Patient 1 User in Org 1
        patient1_user = User(
            id="user-patient-1",
            organization_id=org1.id,
            email="pat1@hospital.com",
            hashed_password=hash_password("Patient@123"),
            full_name="Patient One",
            role="PATIENT",
            is_active=True
        )
        session.add_all([doctor1, doctor2, patient1_user])
        await session.flush()

        # Patient 1 in Org 1
        pat1 = Patient(
            id="pat-alpha-1",
            organization_id=org1.id,
            user_id=patient1_user.id,
            mrn="MRN-ALPHA-001",
            first_name="Ramesh",
            last_name="Kumar",
            date_of_birth="1975-04-12",
            gender="MALE",
            blood_group="O+",
            allergy_status="KNOWN_ALLERGY"
        )
        # Patient 2 in Org 2
        pat2 = Patient(
            id="pat-beta-2",
            organization_id=org2.id,
            mrn="MRN-BETA-002",
            first_name="Sunita",
            last_name="Verma",
            date_of_birth="1982-08-25",
            gender="FEMALE",
            blood_group="B+",
            allergy_status="NO_KNOWN_ALLERGIES"
        )
        session.add_all([pat1, pat2])
        await session.flush()

        # Longitudinal Vitals for Patient 1 (Out of order timestamps to test chronological sorting)
        now = datetime.now(timezone.utc)
        v1 = VitalSign(
            id="vit-1",
            patient_id=pat1.id,
            systolic_bp=122,
            diastolic_bp=80,
            heart_rate=72,
            respiratory_rate=14,
            temperature_c=36.8,
            oxygen_saturation=98.0,
            bmi=24.5,
            blood_glucose=95.0,
            recorded_at=now - timedelta(days=60)
        )
        v2 = VitalSign(
            id="vit-2",
            patient_id=pat1.id,
            systolic_bp=135,
            diastolic_bp=86,
            heart_rate=78,
            respiratory_rate=15,
            temperature_c=37.1,
            oxygen_saturation=97.0,
            bmi=25.2,
            blood_glucose=105.0,
            recorded_at=now - timedelta(days=30)
        )
        v3 = VitalSign(
            id="vit-3",
            patient_id=pat1.id,
            systolic_bp=185,  # Hypertensive crisis!
            diastolic_bp=122,
            heart_rate=135,  # Severe tachycardia!
            respiratory_rate=26,
            temperature_c=42.2,  # Extreme hyperpyrexia!
            oxygen_saturation=78.0,  # Critical hypoxemia!
            bmi=28.5,  # Rapid shift!
            blood_glucose=265.0,  # Severe hyperglycemia!
            quality_flags="OUT_OF_BOUNDS: Temperature 42.2°C; SpO2 78%",
            recorded_at=now - timedelta(days=1)
        )
        session.add_all([v1, v2, v3])

        # Clinical Encounter for Patient 1
        enc1 = Encounter(
            id="enc-alpha-1",
            organization_id=org1.id,
            patient_id=pat1.id,
            doctor_id=doctor1.id,
            encounter_type="OUTPATIENT",
            status="COMPLETED",
            chief_complaint="Severe headache and acute malaise",
            started_at=now - timedelta(days=1)
        )
        session.add(enc1)
        await session.flush()

        # Lab Order & Results for Patient 1
        order1 = LabOrder(
            id="order-alpha-1",
            organization_id=org1.id,
            encounter_id=enc1.id,
            patient_id=pat1.id,
            ordered_by=doctor1.id,
            status="COMPLETED",
            order_date=now - timedelta(days=1)
        )
        session.add(order1)
        await session.flush()

        # Lab results: 1 normal, 1 abnormal, 1 critical
        res_k = LabResult(
            id="res-k-1",
            order_id=order1.id,
            test_name="Potassium [Moles/volume] in Blood",
            category="Biochemistry",
            result_value="6.5",  # Critical High (> 6.2)
            unit="mmol/L",
            ref_low=3.5,
            ref_high=5.1,
            is_abnormal=True,
            is_critical=True,
            verified_by=doctor1.id,
            verified_at=now - timedelta(days=1)
        )
        res_glu = LabResult(
            id="res-glu-1",
            order_id=order1.id,
            test_name="Glucose [Mass/volume] in Blood",
            category="Biochemistry",
            result_value="145",  # Abnormal High (> 99, but < 250)
            unit="mg/dL",
            ref_low=70.0,
            ref_high=99.0,
            is_abnormal=True,
            is_critical=False,
            verified_by=doctor1.id,
            verified_at=now - timedelta(days=1)
        )
        res_na = LabResult(
            id="res-na-1",
            order_id=order1.id,
            test_name="Sodium [Moles/volume] in Blood",
            category="Biochemistry",
            result_value="140",  # Normal
            unit="mmol/L",
            ref_low=136.0,
            ref_high=145.0,
            is_abnormal=False,
            is_critical=False,
            verified_by=doctor1.id,
            verified_at=now - timedelta(days=1)
        )
        session.add_all([res_k, res_glu, res_na])

        # Alert Notification for Patient 1
        alert1 = AlertNotification(
            id="alert-alpha-1",
            organization_id=org1.id,
            patient_id=pat1.id,
            alert_type="CRITICAL_LAB",
            severity="CRITICAL",
            message="CRITICAL PANIC: Serum Potassium 6.5 mmol/L exceeds panic threshold (>6.2 mmol/L)",
            is_read=False,
            created_at=now - timedelta(hours=2)
        )
        session.add(alert1)
        await session.commit()

        # Tokens
        doc1_token, _ = create_access_token(subject=doctor1.id)
        doc2_token, _ = create_access_token(subject=doctor2.id)
        pat1_token, _ = create_access_token(subject=patient1_user.id)

        return {
            "org1": org1, "org2": org2,
            "doctor1": doctor1, "doctor2": doctor2,
            "patient1": pat1, "patient2": pat2,
            "doc1_token": doc1_token, "doc2_token": doc2_token, "pat1_token": pat1_token,
            "alert1": alert1, "order1": order1, "now": now
        }


# ============================================================================
# 1. VITAL INTELLIGENCE TESTS
# ============================================================================

@pytest.mark.asyncio
async def test_vital_trends_and_alert_generation(intelligence_fixtures):
    """Verifies longitudinal feature extraction, trajectory calculation, and rule alerts."""
    data = intelligence_fixtures
    headers = {"Authorization": f"Bearer {data['doc1_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get(f"/api/v1/intelligence/vitals/{data['patient1'].id}/trends", headers=headers)
        assert res.status_code == 200
        summary = res.json()

        assert summary["patient_id"] == data["patient1"].id
        assert summary["service_version"] == "vital-intel-v1.0.0"

        # Check SBP Metric Features
        sbp = summary["metrics"]["systolic_bp"]
        assert sbp["latest_value"] == 185
        assert sbp["previous_value"] == 135
        assert sbp["delta_previous"] == 50.0  # +50 mmHg surge
        assert sbp["measurement_count"] == 3
        assert sbp["trend_direction"] == "VOLATILE"  # High variance across 122 -> 135 -> 185

        # Check Rule Alerts
        alerts = summary["active_alerts"]
        alert_severities = [a["severity"] for a in alerts]
        alert_params = [a["parameter"] for a in alerts]

        assert "CRITICAL" in alert_severities
        assert "blood_pressure" in alert_params
        assert "heart_rate" in alert_params
        assert "temperature_c" in alert_params
        assert "oxygen_saturation" in alert_params

        # Trajectory Points Check
        trajectory = summary["historical_trajectory"]
        assert len(trajectory) == 3
        # Ensure chronological order (oldest to newest)
        assert trajectory[0]["systolic_bp"] == 122
        assert trajectory[1]["systolic_bp"] == 135
        assert trajectory[2]["systolic_bp"] == 185
        assert "HYPERTENSIVE_CRISIS" in trajectory[2]["abnormal_markers"]
        assert "CRITICAL_HYPOXEMIA" in trajectory[2]["abnormal_markers"]
        assert "HYPERPYREXIA" in trajectory[2]["abnormal_markers"]


@pytest.mark.asyncio
async def test_vital_intelligence_zero_lookahead_leakage(intelligence_fixtures):
    """
    CRITICAL ML READINESS TEST:
    Verifies that setting `as_of` strictly hides future records, eliminating lookahead bias.
    """
    data = intelligence_fixtures
    headers = {"Authorization": f"Bearer {data['doc1_token']}"}

    # Cutoff at 15 days ago: should see vit-1 (60 days ago) and vit-2 (30 days ago), but NOT vit-3 (1 day ago)
    as_of_ts = (data["now"] - timedelta(days=15)).strftime("%Y-%m-%dT%H:%M:%SZ")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get(
            f"/api/v1/intelligence/vitals/{data['patient1'].id}/trends?as_of={as_of_ts}",
            headers=headers
        )
        assert res.status_code == 200
        summary = res.json()

        sbp = summary["metrics"]["systolic_bp"]
        assert sbp["latest_value"] == 135  # vit-2, NOT vit-3!
        assert sbp["previous_value"] == 122  # vit-1
        assert sbp["measurement_count"] == 2
        assert len(summary["historical_trajectory"]) == 2

        # In this historical window, no crisis occurred
        severities = [a["severity"] for a in summary["active_alerts"]]
        assert "CRITICAL" not in severities


# ============================================================================
# 2. LABORATORY INTELLIGENCE TESTS
# ============================================================================

@pytest.mark.asyncio
async def test_lab_intelligence_classifications_and_alerts(intelligence_fixtures):
    """Verifies reference-range classification, panic boundaries, and alert generation."""
    data = intelligence_fixtures
    headers = {"Authorization": f"Bearer {data['doc1_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get(f"/api/v1/intelligence/labs/{data['patient1'].id}/evaluation", headers=headers)
        assert res.status_code == 200
        summary = res.json()

        assert summary["patient_id"] == data["patient1"].id
        assert summary["evaluated_results_count"] == 3
        assert summary["critical_count"] == 1
        assert summary["abnormal_count"] == 2  # K (critical) and Glucose (abnormal)

        results = {r["test_name"]: r for r in summary["results"]}
        
        # Potassium check
        k_res = [v for k, v in results.items() if "Potassium" in k][0]
        assert k_res["classification"] == "CRITICAL_HIGH"
        assert k_res["is_critical"] is True
        assert k_res["canonical_unit"] == "mmol/L"
        assert "CRITICAL PANIC" in k_res["clinical_explanation"]

        # Glucose check
        glu_res = [v for k, v in results.items() if "Glucose" in k][0]
        assert glu_res["classification"] == "ABNORMAL_HIGH"
        assert glu_res["is_critical"] is False
        assert glu_res["is_abnormal"] is True

        # Sodium check
        na_res = [v for k, v in results.items() if "Sodium" in k][0]
        assert na_res["classification"] == "NORMAL"
        assert na_res["is_abnormal"] is False

        # Alerts verification
        alerts = summary["active_alerts"]
        assert len(alerts) >= 2
        severities = [a["severity"] for a in alerts]
        assert "CRITICAL" in severities
        assert "WARNING" in severities


# ============================================================================
# 3. DIRECTORY COMPACT INDICATOR & BATCH ALERT TESTS
# ============================================================================

@pytest.mark.asyncio
async def test_compact_patient_alert_indicator(intelligence_fixtures):
    """Verifies single-patient and batch alert indicators for the Patient Directory table."""
    data = intelligence_fixtures
    headers = {"Authorization": f"Bearer {data['doc1_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Single patient indicator
        res = await ac.get(f"/api/v1/intelligence/patients/{data['patient1'].id}/alert-indicator", headers=headers)
        assert res.status_code == 200
        ind = res.json()
        assert ind["has_active_alerts"] is True
        assert ind["highest_severity"] == "CRITICAL"
        assert ind["active_alert_count"] >= 1
        assert "CRITICAL_LAB" in ind["alert_types"]

        # Batch directory indicators for all patients in organization
        res_batch = await ac.get("/api/v1/intelligence/patients/alert-indicators", headers=headers)
        assert res_batch.status_code == 200
        batch = res_batch.json()
        assert data["patient1"].id in batch
        assert batch[data["patient1"].id]["highest_severity"] == "CRITICAL"


# ============================================================================
# 4. ALERT ACKNOWLEDGEMENT & HIPAA AUDIT TRAIL TESTS
# ============================================================================

@pytest.mark.asyncio
async def test_alert_acknowledgement_and_audit(intelligence_fixtures):
    """Verifies clinician alert acknowledgement, read state modification, and audit log persistence."""
    data = intelligence_fixtures
    headers = {"Authorization": f"Bearer {data['doc1_token']}"}

    payload = {"acknowledgement_note": "Immediate IV calcium gluconate and insulin-glucose ordered. Re-check in 2h."}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.post(
            f"/api/v1/intelligence/alerts/{data['alert1'].id}/acknowledge",
            json=payload,
            headers=headers
        )
        assert res.status_code == 200
        ack_res = res.json()
        assert ack_res["success"] is True
        assert ack_res["acknowledged_by"] == data["doctor1"].id

        # Verify alert is_read = True in DB
        async with TestSessionLocal() as session:
            al = (await session.execute(select(AlertNotification).where(AlertNotification.id == data["alert1"].id))).scalars().first()
            assert al.is_read is True

            # Verify audit trail record
            audit = (await session.execute(
                select(AuditLog).where(
                    AuditLog.resource_id == data["alert1"].id,
                    AuditLog.action == "ACKNOWLEDGE_ALERT"
                )
            )).scalars().first()
            assert audit is not None
            assert audit.user_id == data["doctor1"].id
            assert audit.details["acknowledgement_note"] == payload["acknowledgement_note"]


# ============================================================================
# 5. SECURITY, ROLE & MULTI-TENANT ISOLATION TESTS
# ============================================================================

@pytest.mark.asyncio
async def test_cross_organization_intelligence_access_denied(intelligence_fixtures):
    """Verifies Doctor in Org 2 CANNOT access patient intelligence in Org 1 (Cross-tenant boundary)."""
    data = intelligence_fixtures
    headers_doc2 = {"Authorization": f"Bearer {data['doc2_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Doctor 2 (Org 2) attempts to access Patient 1 (Org 1)
        res_vitals = await ac.get(f"/api/v1/intelligence/vitals/{data['patient1'].id}/trends", headers=headers_doc2)
        assert res_vitals.status_code == 403
        assert "Cross-organization access denied" in res_vitals.json()["detail"]

        res_labs = await ac.get(f"/api/v1/intelligence/labs/{data['patient1'].id}/evaluation", headers=headers_doc2)
        assert res_labs.status_code == 403


@pytest.mark.asyncio
async def test_patient_self_access_permitted_others_denied(intelligence_fixtures):
    """Verifies Patient can view their own intelligence, but is strictly blocked from other patients."""
    data = intelligence_fixtures
    headers_pat1 = {"Authorization": f"Bearer {data['pat1_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Patient 1 views own vitals trends -> Permitted
        res_own = await ac.get(f"/api/v1/intelligence/vitals/{data['patient1'].id}/trends", headers=headers_pat1)
        assert res_own.status_code == 200

        # Patient 1 attempts to view Patient 2 -> Denied (403)
        res_other = await ac.get(f"/api/v1/intelligence/vitals/{data['patient2'].id}/trends", headers=headers_pat1)
        assert res_other.status_code == 403
