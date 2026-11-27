import os
import sys
import uuid
import pytest
import pytest_asyncio
import asyncio
from datetime import datetime, timezone, timedelta
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.future import select

# Add backend to sys.path
sys.path.append(os.path.abspath('medivora-ai/backend'))

from app.main import app
from app.core.database import Base, get_db
from app.core.security import hash_password, create_access_token
from app.models.all_models import (
    Organization, User, Patient, Allergy, VitalSign, Appointment,
    Encounter, ClinicalNote, Condition, LabOrder, LabResult, LabTestCatalog,
    AlertNotification
)
from conftest import TestSessionLocal


@pytest_asyncio.fixture(loop_scope="function")
async def seed_data():
    """Seed test fixtures: 2 organizations, users across 4 roles, and patients."""
    async with TestSessionLocal() as session:
        # Organization 1 (Apollo Hospital)
        org1 = Organization(id="org-1", name="Apollo Hospital Alpha", license_number="LIC-ALPHA-01")
        # Organization 2 (Fortis Hospital)
        org2 = Organization(id="org-2", name="Fortis Hospital Beta", license_number="LIC-BETA-02")
        session.add_all([org1, org2])
        await session.flush()

        # Users in Org 1
        admin1 = User(
            id="user-admin-1",
            organization_id=org1.id,
            email="admin@apollo.com",
            hashed_password=hash_password("Admin@123"),
            full_name="Admin Apollo",
            role="ADMIN"
        )
        doctor1 = User(
            id="user-doc-1",
            organization_id=org1.id,
            email="doctor@apollo.com",
            hashed_password=hash_password("Doctor@123"),
            full_name="Dr. Sharma",
            role="DOCTOR"
        )
        labtech1 = User(
            id="user-lab-1",
            organization_id=org1.id,
            email="lab@apollo.com",
            hashed_password=hash_password("LabTech@123"),
            full_name="Rajesh Lab Tech",
            role="LAB_TECH"
        )
        patient_user1 = User(
            id="user-pat-1",
            organization_id=org1.id,
            email="patient1@apollo.com",
            hashed_password=hash_password("Patient@123"),
            full_name="Rajesh Verma",
            role="PATIENT"
        )
        # Doctor in Org 2 (External)
        doctor2 = User(
            id="user-doc-2",
            organization_id=org2.id,
            email="doctor@fortis.com",
            hashed_password=hash_password("Doctor@123"),
            full_name="Dr. External",
            role="DOCTOR"
        )
        session.add_all([admin1, doctor1, labtech1, patient_user1, doctor2])
        await session.flush()

        # Patient 1 in Org 1 (Linked to patient_user1)
        pat1 = Patient(
            id="pat-1",
            organization_id=org1.id,
            user_id=patient_user1.id,
            mrn="MRN-APOLLO-001",
            first_name="Rajesh",
            last_name="Verma",
            date_of_birth="1985-06-15",
            gender="MALE",
            blood_group="B_POSITIVE",
            phone="+919876543210",
            email="patient1@apollo.com"
        )
        # Patient 2 in Org 2 (External)
        pat2 = Patient(
            id="pat-2",
            organization_id=org2.id,
            mrn="MRN-FORTIS-002",
            first_name="Anita",
            last_name="Deshmukh",
            date_of_birth="1992-11-20",
            gender="FEMALE",
            blood_group="O_POSITIVE",
            phone="+919876543211",
            email="anita@fortis.com"
        )
        session.add_all([pat1, pat2])

        # Allergy for pat1
        allergy = Allergy(
            id="allergy-1",
            patient_id=pat1.id,
            allergen="Penicillin G",
            allergy_type="DRUG",
            severity="SEVERE",
            reaction="Anaphylaxis"
        )
        # Vitals for pat1
        vital = VitalSign(
            id="vital-1",
            patient_id=pat1.id,
            heart_rate=78,
            systolic_bp=124,
            diastolic_bp=82,
            respiratory_rate=16,
            temperature_c=36.8,
            oxygen_saturation=98.5
        )
        session.add_all([allergy, vital])
        await session.commit()

        # Helper to generate JWT
        def token_for(user):
            token, _ = create_access_token(user.id)
            return token

        return {
            "org1": org1,
            "org2": org2,
            "admin1_token": token_for(admin1),
            "doctor1_token": token_for(doctor1),
            "labtech1_token": token_for(labtech1),
            "patient1_token": token_for(patient_user1),
            "doctor2_token": token_for(doctor2),
            "doc1": doctor1,
            "pat1": pat1,
            "pat2": pat2,
        }


@pytest.mark.asyncio
async def test_doctor_creates_encounter_with_soap_and_diagnoses(seed_data):
    """Test 1: Doctor creates encounter with SOAP notes and initial diagnoses."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        headers = {"Authorization": f"Bearer {seed_data['doctor1_token']}"}
        payload = {
            "patient_id": seed_data["pat1"].id,
            "encounter_type": "OUTPATIENT",
            "chief_complaint": "Persistent fatigue and elevated fasting blood glucose",
            "initial_notes": {
                "subjective": "Patient reports 3 weeks of lethargy and polyuria.",
                "objective": "BP 138/88, BMI 28.4, Vitals stable.",
                "assessment": "Suspected Type 2 Diabetes Mellitus with mild hypertension.",
                "plan": "Order HbA1c, fasting lipid panel, lifestyle modifications."
            },
            "diagnoses": [
                {
                    "code": "E11.9",
                    "description": "Type 2 diabetes mellitus without complications",
                    "clinical_status": "ACTIVE"
                }
            ]
        }
        resp = await client.post("/api/v1/encounters", json=payload, headers=headers)
        assert resp.status_code == 201
        data = resp.json()
        assert data["patient_id"] == seed_data["pat1"].id
        assert data["status"] == "IN_PROGRESS"
        assert data["chief_complaint"] == "Persistent fatigue and elevated fasting blood glucose"
        assert data["notes"]["subjective"] == "Patient reports 3 weeks of lethargy and polyuria."
        assert len(data["conditions"]) == 1
        assert data["conditions"][0]["code"] == "E11.9"


@pytest.mark.asyncio
async def test_non_doctor_cannot_create_encounter(seed_data):
    """Test 2: Non-doctors (Lab Tech, Patient) are forbidden from creating clinical encounters."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Patient attempt
        resp_pat = await client.post(
            "/api/v1/encounters",
            json={"patient_id": seed_data["pat1"].id, "chief_complaint": "Self diagnosis"},
            headers={"Authorization": f"Bearer {seed_data['patient1_token']}"}
        )
        assert resp_pat.status_code == 403

        # Lab Tech attempt
        resp_lab = await client.post(
            "/api/v1/encounters",
            json={"patient_id": seed_data["pat1"].id, "chief_complaint": "Lab diagnosis"},
            headers={"Authorization": f"Bearer {seed_data['labtech1_token']}"}
        )
        assert resp_lab.status_code == 403


@pytest.mark.asyncio
async def test_update_soap_notes_and_rbac(seed_data):
    """Test 3: Doctor updates SOAP notes; Lab Tech and Patients are denied."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Create encounter first
        doc_headers = {"Authorization": f"Bearer {seed_data['doctor1_token']}"}
        enc_resp = await client.post(
            "/api/v1/encounters",
            json={"patient_id": seed_data["pat1"].id, "chief_complaint": "Headache"},
            headers=doc_headers
        )
        encounter_id = enc_resp.json()["id"]

        # Doctor updates SOAP notes
        update_resp = await client.put(
            f"/api/v1/encounters/{encounter_id}/notes",
            json={
                "subjective": "Headache improved after analgesia.",
                "plan": "Discharge with follow up in 2 weeks."
            },
            headers=doc_headers
        )
        assert update_resp.status_code == 200
        assert update_resp.json()["subjective"] == "Headache improved after analgesia."

        # Lab tech attempt to update notes -> 403 Forbidden
        lab_headers = {"Authorization": f"Bearer {seed_data['labtech1_token']}"}
        denied_resp = await client.put(
            f"/api/v1/encounters/{encounter_id}/notes",
            json={"subjective": "Attempted tamper"},
            headers=lab_headers
        )
        assert denied_resp.status_code == 403


@pytest.mark.asyncio
async def test_add_diagnosis_and_list_conditions(seed_data):
    """Test 4: Doctor records diagnosis condition, verified via list conditions endpoint."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        doc_headers = {"Authorization": f"Bearer {seed_data['doctor1_token']}"}
        enc_resp = await client.post(
            "/api/v1/encounters",
            json={"patient_id": seed_data["pat1"].id, "chief_complaint": "Hypertension check"},
            headers=doc_headers
        )
        encounter_id = enc_resp.json()["id"]

        # Add condition
        cond_resp = await client.post(
            f"/api/v1/encounters/{encounter_id}/diagnoses",
            json={
                "code": "I10",
                "description": "Essential (primary) hypertension",
                "clinical_status": "ACTIVE"
            },
            headers=doc_headers
        )
        assert cond_resp.status_code == 201
        assert cond_resp.json()["code"] == "I10"

        # List patient conditions
        list_resp = await client.get(
            f"/api/v1/encounters/patient/{seed_data['pat1'].id}/conditions",
            headers=doc_headers
        )
        assert list_resp.status_code == 200
        conds = list_resp.json()
        assert len(conds) >= 1
        assert any(c["code"] == "I10" for c in conds)


@pytest.mark.asyncio
async def test_lab_catalog_and_physician_ordering(seed_data):
    """Test 5: Doctor accesses catalog and orders diagnostic tests."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        doc_headers = {"Authorization": f"Bearer {seed_data['doctor1_token']}"}

        # 1. Fetch catalog
        cat_resp = await client.get("/api/v1/labs/catalog", headers=doc_headers)
        assert cat_resp.status_code == 200
        catalog = cat_resp.json()
        assert len(catalog) >= 7
        assert any(c["test_code"] == "CBC-001" for c in catalog)

        # 2. Create encounter
        enc_resp = await client.post(
            "/api/v1/encounters",
            json={"patient_id": seed_data["pat1"].id, "chief_complaint": "Pre-op testing"},
            headers=doc_headers
        )
        encounter_id = enc_resp.json()["id"]

        # 3. Doctor orders lab tests
        order_payload = {
            "patient_id": seed_data["pat1"].id,
            "encounter_id": encounter_id,
            "specimen_type": "Whole Blood",
            "priority": "ROUTINE",
            "tests": [
                {
                    "test_name": "Complete Blood Count (CBC) with Differential",
                    "category": "Hematology",
                    "unit": "cells/mcL",
                    "ref_low": 4500.0,
                    "ref_high": 11000.0
                },
                {
                    "test_name": "Fasting Plasma Glucose",
                    "category": "Biochemistry",
                    "unit": "mg/dL",
                    "ref_low": 70.0,
                    "ref_high": 99.0
                }
            ]
        }
        order_resp = await client.post("/api/v1/labs/orders", json=order_payload, headers=doc_headers)
        assert order_resp.status_code == 201
        order_data = order_resp.json()
        assert order_data["status"] == "ORDERED"
        assert len(order_data["results"]) == 2
        assert all(r["result_value"] == "PENDING" for r in order_data["results"])


@pytest.mark.asyncio
async def test_lab_results_entry_and_critical_alert_generation(seed_data):
    """Test 6: Lab Tech submits results with abnormal and critical values; triggers alert."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        doc_headers = {"Authorization": f"Bearer {seed_data['doctor1_token']}"}
        lab_headers = {"Authorization": f"Bearer {seed_data['labtech1_token']}"}

        # Create encounter and lab order
        enc = (await client.post(
            "/api/v1/encounters",
            json={"patient_id": seed_data["pat1"].id, "chief_complaint": "Acute lethargy"},
            headers=doc_headers
        )).json()

        order = (await client.post(
            "/api/v1/labs/orders",
            json={
                "patient_id": seed_data["pat1"].id,
                "encounter_id": enc["id"],
                "specimen_type": "Serum",
                "priority": "STAT",
                "tests": [
                    {
                        "test_name": "Serum Potassium (K+)",
                        "category": "Biochemistry",
                        "unit": "mEq/L",
                        "ref_low": 3.5,
                        "ref_high": 5.1
                    }
                ]
            },
            headers=doc_headers
        )).json()

        # Lab tech lists orders
        list_resp = await client.get("/api/v1/labs/orders?status=ORDERED", headers=lab_headers)
        assert list_resp.status_code == 200
        assert any(o["id"] == order["id"] for o in list_resp.json())

        # Lab tech submits CRITICAL result: Potassium 2.1 mEq/L (severely below 3.5 * 0.7 = 2.45)
        submit_payload = {
            "order_status": "COMPLETED",
            "results": [
                {
                    "test_name": "Serum Potassium (K+)",
                    "category": "Biochemistry",
                    "result_value": "2.1",
                    "unit": "mEq/L",
                    "ref_low": 3.5,
                    "ref_high": 5.1
                }
            ]
        }
        res_resp = await client.put(f"/api/v1/labs/orders/{order['id']}/results", json=submit_payload, headers=lab_headers)
        assert res_resp.status_code == 200
        order_updated = res_resp.json()
        assert order_updated["status"] == "COMPLETED"
        assert order_updated["results"][0]["is_abnormal"] is True
        assert order_updated["results"][0]["is_critical"] is True

        # Verify critical alert was created in database
        async with TestSessionLocal() as session:
            alerts = (await session.execute(
                select(AlertNotification)
                .where(AlertNotification.patient_id == seed_data["pat1"].id)
                .where(AlertNotification.alert_type == "CRITICAL_LAB")
            )).scalars().all()
            assert len(alerts) >= 1
            assert "Critical Diagnostic Alert" in alerts[0].message
            assert "Serum Potassium (K+)" in alerts[0].message


@pytest.mark.asyncio
async def test_longitudinal_patient_chart_aggregation(seed_data):
    """Test 7: Longitudinal Patient Chart aggregates demographics, encounters, SOAP, vitals, allergies, conditions."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        doc_headers = {"Authorization": f"Bearer {seed_data['doctor1_token']}"}

        # Setup encounter + SOAP note + diagnosis
        enc_payload = {
            "patient_id": seed_data["pat1"].id,
            "encounter_type": "OUTPATIENT",
            "chief_complaint": "Annual Comprehensive Checkup",
            "initial_notes": {
                "subjective": "Patient feeling well overall, slight fatigue.",
                "objective": "Clear lungs, normal heart sounds.",
                "assessment": "Routine health checkup, well maintained.",
                "plan": "Continue current diet and routine."
            },
            "diagnoses": [
                {"code": "Z00.00", "description": "General adult medical examination", "clinical_status": "ACTIVE"}
            ]
        }
        await client.post("/api/v1/encounters", json=enc_payload, headers=doc_headers)

        # Retrieve Longitudinal Chart as Doctor
        chart_resp = await client.get(f"/api/v1/patients/{seed_data['pat1'].id}/chart", headers=doc_headers)
        assert chart_resp.status_code == 200
        chart = chart_resp.json()

        # Assert all longitudinal dimensions are populated
        assert chart["patient"]["mrn"] == "MRN-APOLLO-001"
        assert chart["total_encounters"] >= 1
        assert len(chart["encounters"]) >= 1
        assert chart["encounters"][0]["notes"]["subjective"] == "Patient feeling well overall, slight fatigue."
        assert len(chart["active_allergies"]) >= 1
        assert chart["active_allergies"][0]["allergen"] == "Penicillin G"
        assert len(chart["vitals_history"]) >= 1
        assert chart["vitals_history"][0]["heart_rate"] == 78
        assert len(chart["conditions"]) >= 1


@pytest.mark.asyncio
async def test_patient_can_view_own_chart_but_denied_others(seed_data):
    """Test 8: Patient can view their own longitudinal chart, but 403 on another patient."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        pat_headers = {"Authorization": f"Bearer {seed_data['patient1_token']}"}

        # Own chart -> 200 OK
        resp_own = await client.get(f"/api/v1/patients/{seed_data['pat1'].id}/chart", headers=pat_headers)
        assert resp_own.status_code == 200

        # Another patient chart in different org -> 403 Forbidden
        resp_other = await client.get(f"/api/v1/patients/{seed_data['pat2'].id}/chart", headers=pat_headers)
        assert resp_other.status_code == 403


@pytest.mark.asyncio
async def test_lab_tech_cannot_view_clinical_soap_chart(seed_data):
    """Test 9: Lab technicians cannot access clinical consultation SOAP records."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        lab_headers = {"Authorization": f"Bearer {seed_data['labtech1_token']}"}

        # Lab tech requests patient longitudinal chart with consultation notes -> 403 Forbidden
        resp = await client.get(f"/api/v1/patients/{seed_data['pat1'].id}/chart", headers=lab_headers)
        assert resp.status_code == 403
        assert "Lab personnel cannot access clinical consultation SOAP records" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_cross_organization_data_isolation(seed_data):
    """Test 10: Doctor from Org 2 cannot access or order labs for Org 1 patient."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        doc2_headers = {"Authorization": f"Bearer {seed_data['doctor2_token']}"}

        # Doctor 2 (Fortis) attempts to view chart of Patient 1 (Apollo) -> 403 Forbidden
        chart_resp = await client.get(f"/api/v1/patients/{seed_data['pat1'].id}/chart", headers=doc2_headers)
        assert chart_resp.status_code == 403

        # Doctor 2 attempts to create encounter for Patient 1 -> 403 Forbidden
        enc_resp = await client.post(
            "/api/v1/encounters",
            json={"patient_id": seed_data["pat1"].id, "chief_complaint": "Cross-org attempt"},
            headers=doc2_headers
        )
        assert enc_resp.status_code == 403


@pytest.mark.asyncio
async def test_appointment_scheduling_and_patient_scoping(seed_data):
    """Test 11: Appointments listing and patient self-scoping."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        doc1_headers = {"Authorization": f"Bearer {seed_data['doctor1_token']}"}
        pat1_headers = {"Authorization": f"Bearer {seed_data['patient1_token']}"}

        # Doctor schedules appointment
        start_time = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        end_time = (datetime.now(timezone.utc) + timedelta(days=1, minutes=30)).isoformat()
        create_resp = await client.post(
            "/api/v1/appointments",
            json={
                "patient_id": seed_data["pat1"].id,
                "doctor_id": seed_data["doc1"].id,
                "scheduled_start": start_time,
                "scheduled_end": end_time,
                "reason_for_visit": "Cardiology Consultation"
            },
            headers=doc1_headers
        )
        assert create_resp.status_code == 201
        appt_id = create_resp.json()["id"]

        # Doctor lists appointments -> sees appointment
        list_doc = await client.get("/api/v1/appointments", headers=doc1_headers)
        assert list_doc.status_code == 200
        assert any(a["id"] == appt_id for a in list_doc.json())

        # Patient 1 lists appointments -> sees own appointment
        list_pat1 = await client.get("/api/v1/appointments", headers=pat1_headers)
        assert list_pat1.status_code == 200
        assert any(a["id"] == appt_id for a in list_pat1.json())


@pytest.mark.asyncio
async def test_full_clinical_e2e_api_workflow_with_critical_alert(seed_data):
    """Test 12: End-to-end clinical loop: Doctor encounter -> Lab Order -> Lab Tech Critical Result -> Doctor Alert."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        doc_headers = {"Authorization": f"Bearer {seed_data['doctor1_token']}"}
        lab_headers = {"Authorization": f"Bearer {seed_data['labtech1_token']}"}

        # 1. Doctor creates encounter with SOAP notes and diagnosis
        enc_resp = await client.post(
            "/api/v1/encounters",
            json={
                "patient_id": seed_data["pat1"].id,
                "encounter_type": "INPATIENT",
                "chief_complaint": "Acute severe lethargy, muscle weakness",
                "initial_notes": {
                    "subjective": "Patient reports weakness and palpitations.",
                    "objective": "HR 108 bpm irregular, BP 150/95 mmHg.",
                    "assessment": "Severe electrolyte imbalance / arrhythmia risk.",
                    "plan": "STAT serum electrolytes and ECG."
                },
                "diagnoses": [{"code": "E87.5", "description": "Hyperkalemia", "clinical_status": "ACTIVE"}]
            },
            headers=doc_headers
        )
        assert enc_resp.status_code == 201
        encounter_id = enc_resp.json()["id"]

        # 2. Doctor orders STAT Serum Potassium
        order_resp = await client.post(
            "/api/v1/labs/orders",
            json={
                "patient_id": seed_data["pat1"].id,
                "encounter_id": encounter_id,
                "specimen_type": "Venous Blood",
                "priority": "STAT",
                "tests": [{
                    "test_name": "Serum Potassium",
                    "category": "Biochemistry",
                    "unit": "mmol/L",
                    "ref_low": 3.5,
                    "ref_high": 5.1
                }]
            },
            headers=doc_headers
        )
        assert order_resp.status_code == 201
        order_id = order_resp.json()["id"]

        # 3. Lab technician verifies order in lab queue
        orders_list = await client.get("/api/v1/labs/orders", headers=lab_headers)
        assert orders_list.status_code == 200
        assert any(o["id"] == order_id for o in orders_list.json())

        # 4. Lab technician submits critical result (Potassium 6.8 mmol/L -> severe hyperkalemia)
        result_resp = await client.put(
            f"/api/v1/labs/orders/{order_id}/results",
            json={
                "order_status": "COMPLETED",
                "results": [{
                    "test_name": "Serum Potassium",
                    "category": "Biochemistry",
                    "result_value": "6.8",
                    "unit": "mmol/L",
                    "ref_low": 3.5,
                    "ref_high": 5.1
                }]
            },
            headers=lab_headers
        )
        assert result_resp.status_code == 200
        assert result_resp.json()["results"][0]["is_critical"] is True

        # 5. Doctor views dashboard metrics and alert feed -> critical alert is present!
        dash_resp = await client.get("/api/v1/dashboard/metrics", headers=doc_headers)
        assert dash_resp.status_code == 200
        metrics = dash_resp.json()
        assert metrics["critical_alerts"] >= 1
        assert any(("Critical Lab Alert" in a["message"] or "Critical Diagnostic Alert" in a["message"]) and "Serum Potassium" in a["message"] for a in metrics["recent_alerts"])

        # 6. Doctor inspects updated longitudinal chart -> critical lab result and encounter notes are visible
        chart_resp = await client.get(f"/api/v1/patients/{seed_data['pat1'].id}/chart", headers=doc_headers)
        assert chart_resp.status_code == 200
        chart = chart_resp.json()
        assert any(e["id"] == encounter_id for e in chart["encounters"])
        assert any(c["code"] == "E87.5" for c in chart["conditions"])
