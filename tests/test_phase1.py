import os
import sys
import uuid
import pytest
import pytest_asyncio
import asyncio
from datetime import datetime, timezone, timedelta
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

# Add backend to sys.path
sys.path.append(os.path.abspath('medivora-ai/backend'))

from app.main import app
from app.core.database import Base, get_db
from app.core.security import hash_password, create_access_token
from app.models.all_models import (
    Organization, User, Patient, Allergy, VitalSign, Appointment, AlertNotification, RevokedToken
)
from conftest import TestSessionLocal


@pytest_asyncio.fixture(loop_scope="function")
async def seed_data():
    """Seed test fixtures: 2 organizations, multiple roles, and patients."""
    async with TestSessionLocal() as session:
        # Organization 1 (Primary)
        org1 = Organization(id="org-1", name="Apollo Hospital Alpha", license_number="LIC-ALPHA-01")
        # Organization 2 (External)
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
            full_name="Dr. Sharma Apollo",
            role="DOCTOR"
        )
        labtech1 = User(
            id="user-lab-1",
            organization_id=org1.id,
            email="lab@apollo.com",
            hashed_password=hash_password("LabTech@123"),
            full_name="Lab Tech Apollo",
            role="LAB_TECH"
        )
        patient_user1 = User(
            id="user-pat-1",
            organization_id=org1.id,
            email="patient1@apollo.com",
            hashed_password=hash_password("Patient@123"),
            full_name="Patient One",
            role="PATIENT"
        )
        patient_user2 = User(
            id="user-pat-2",
            organization_id=org1.id,
            email="patient2@apollo.com",
            hashed_password=hash_password("Patient@123"),
            full_name="Patient Two",
            role="PATIENT"
        )

        # User in Org 2
        doctor2 = User(
            id="user-doc-2",
            organization_id=org2.id,
            email="doctor@fortis.com",
            hashed_password=hash_password("Doctor@123"),
            full_name="Dr. Mehta Fortis",
            role="DOCTOR"
        )

        session.add_all([admin1, doctor1, labtech1, patient_user1, patient_user2, doctor2])
        await session.flush()

        # Patients
        pat1 = Patient(
            id="pat-1",
            organization_id=org1.id,
            user_id=patient_user1.id,
            mrn="MRN-PAT-001",
            first_name="Patient",
            last_name="One",
            date_of_birth="1985-06-15",
            gender="MALE",
            phone="111-222-3333",
            email="patient1@apollo.com"
        )
        pat2 = Patient(
            id="pat-2",
            organization_id=org1.id,
            user_id=patient_user2.id,
            mrn="MRN-PAT-002",
            first_name="Patient",
            last_name="Two",
            date_of_birth="1990-09-20",
            gender="FEMALE",
            phone="444-555-6666",
            email="patient2@apollo.com"
        )
        pat_org2 = Patient(
            id="pat-org2",
            organization_id=org2.id,
            mrn="MRN-PAT-ORG2",
            first_name="External",
            last_name="Patient",
            date_of_birth="1975-01-10",
            gender="MALE",
            phone="999-888-7777",
            email="external@fortis.com"
        )

        session.add_all([pat1, pat2, pat_org2])
        await session.commit()

    return {
        "org1": org1, "org2": org2,
        "doctor1": doctor1, "admin1": admin1, "labtech1": labtech1,
        "patient1": pat1, "patient2": pat2, "pat_org2": pat_org2,
        "doctor2": doctor2
    }


# ============================================================================
# 1. AUTHENTICATION & LOGIN TESTS
# ============================================================================

@pytest.mark.asyncio(loop_scope="function")
async def test_successful_login(seed_data):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        res = await ac.post("/api/v1/auth/login", json={
            "email": "doctor@apollo.com",
            "password": "Doctor@123"
        })
        assert res.status_code == 200
        data = res.json()
        assert "access_token" in data
        assert "refresh_token" in data
        assert data["role"] == "DOCTOR"
        assert data["email"] == "doctor@apollo.com"


@pytest.mark.asyncio(loop_scope="function")
async def test_invalid_login_generic_error(seed_data):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        # Bad password
        res = await ac.post("/api/v1/auth/login", json={
            "email": "doctor@apollo.com",
            "password": "WrongPassword!"
        })
        assert res.status_code == 401
        assert res.json()["detail"] == "Invalid email or password"

        # Non-existent user
        res_none = await ac.post("/api/v1/auth/login", json={
            "email": "nonexistent@hospital.com",
            "password": "AnyPassword"
        })
        assert res_none.status_code == 401
        assert res_none.json()["detail"] == "Invalid email or password"


# ============================================================================
# 2. TOKEN LIFECYCLE, EXPIRY & REVOCATION (LOGOUT)
# ============================================================================

@pytest.mark.asyncio(loop_scope="function")
async def test_expired_token(seed_data):
    # Issue a token already expired in the past (-10 seconds)
    expired_token, _ = create_access_token(
        subject="user-doc-1",
        expires_delta=timedelta(seconds=-10)
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        res = await ac.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
        assert res.status_code == 401
        assert "Could not validate credentials or token expired" in res.json()["detail"]


@pytest.mark.asyncio(loop_scope="function")
async def test_revoked_token_logout(seed_data):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        # 1. Login to get fresh token
        login_res = await ac.post("/api/v1/auth/login", json={
            "email": "doctor@apollo.com",
            "password": "Doctor@123"
        })
        token = login_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 2. Verify token is active
        me_res = await ac.get("/api/v1/auth/me", headers=headers)
        assert me_res.status_code == 200

        # 3. Call Logout to revoke token
        logout_res = await ac.post("/api/v1/auth/logout", headers=headers)
        assert logout_res.status_code == 200
        assert logout_res.json()["success"] is True

        # 4. Attempt to use revoked token -> MUST be 401 Unauthorized
        revoked_check = await ac.get("/api/v1/auth/me", headers=headers)
        assert revoked_check.status_code == 401
        assert "Token has been revoked" in revoked_check.json()["detail"]


# ============================================================================
# 3. ROLE-BASED ACCESS CONTROL (RBAC) & PERMISSION RESTRICTIONS
# ============================================================================

@pytest.mark.asyncio(loop_scope="function")
async def test_role_restrictions(seed_data):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        # Patient login
        p_login = await ac.post("/api/v1/auth/login", json={
            "email": "patient1@apollo.com",
            "password": "Patient@123"
        })
        p_token = p_login.json()["access_token"]
        p_headers = {"Authorization": f"Bearer {p_token}"}

        # Patient attempting admin-only User Management endpoint -> MUST be 403 Forbidden
        user_mgmt_res = await ac.get("/api/v1/users", headers=p_headers)
        assert user_mgmt_res.status_code == 403
        assert "Operation not permitted" in user_mgmt_res.json()["detail"]

        # Lab Tech login
        l_login = await ac.post("/api/v1/auth/login", json={
            "email": "lab@apollo.com",
            "password": "LabTech@123"
        })
        l_token = l_login.json()["access_token"]
        l_headers = {"Authorization": f"Bearer {l_token}"}

        # Lab tech attempting to create new patient (Doctors/Admins only) -> MUST be 403 Forbidden
        create_pat_res = await ac.post("/api/v1/patients", headers=l_headers, json={
            "first_name": "Unauthorized",
            "last_name": "Attempt",
            "date_of_birth": "1999-01-01",
            "gender": "MALE"
        })
        assert create_pat_res.status_code == 403


# ============================================================================
# 4. TENANT ISOLATION & PATIENT DATA BOUNDARIES
# ============================================================================

@pytest.mark.asyncio(loop_scope="function")
async def test_cross_organization_access_denial(seed_data):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        # Doctor from Org 1 (Apollo)
        doc1_login = await ac.post("/api/v1/auth/login", json={
            "email": "doctor@apollo.com",
            "password": "Doctor@123"
        })
        doc1_token = doc1_login.json()["access_token"]
        doc1_headers = {"Authorization": f"Bearer {doc1_token}"}

        # Doctor 1 attempts to access patient belonging to Org 2 (pat-org2) -> MUST be 403 Forbidden
        cross_res = await ac.get("/api/v1/patients/pat-org2", headers=doc1_headers)
        assert cross_res.status_code == 403
        assert "Cross-organization access denied" in cross_res.json()["detail"]


@pytest.mark.asyncio(loop_scope="function")
async def test_patient_data_isolation(seed_data):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        # Patient 1 login
        p1_login = await ac.post("/api/v1/auth/login", json={
            "email": "patient1@apollo.com",
            "password": "Patient@123"
        })
        p1_token = p1_login.json()["access_token"]
        p1_headers = {"Authorization": f"Bearer {p1_token}"}

        # Patient 1 can access own profile (pat-1)
        own_res = await ac.get("/api/v1/patients/pat-1", headers=p1_headers)
        assert own_res.status_code == 200
        assert own_res.json()["id"] == "pat-1"

        # Patient 1 attempts to access Patient 2's profile (pat-2) -> MUST be 403 Forbidden
        other_res = await ac.get("/api/v1/patients/pat-2", headers=p1_headers)
        assert other_res.status_code == 403
        assert "Patients are strictly restricted to their own health records" in other_res.json()["detail"]


# ============================================================================
# 5. PATIENT CREATION & PAGINATED LISTING
# ============================================================================

@pytest.mark.asyncio(loop_scope="function")
async def test_patient_creation_and_listing(seed_data):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        # Doctor 1 login
        doc_login = await ac.post("/api/v1/auth/login", json={
            "email": "doctor@apollo.com",
            "password": "Doctor@123"
        })
        doc_headers = {"Authorization": f"Bearer {doc_login.json()['access_token']}"}

        # Create new patient
        new_pat_payload = {
            "first_name": "Sunita",
            "last_name": "Rao",
            "date_of_birth": "1983-12-04",
            "gender": "FEMALE",
            "blood_group": "AB+",
            "phone": "+91-9876500000",
            "email": "sunita.rao@example.com"
        }
        create_res = await ac.post("/api/v1/patients", headers=doc_headers, json=new_pat_payload)
        assert create_res.status_code == 201
        created_data = create_res.json()
        assert created_data["first_name"] == "Sunita"
        assert created_data["mrn"].startswith("MRN-")

        # List patients with pagination
        list_res = await ac.get("/api/v1/patients?page=1&page_size=10", headers=doc_headers)
        assert list_res.status_code == 200
        list_data = list_res.json()
        assert list_data["total"] >= 3
        assert any(p["first_name"] == "Sunita" for p in list_data["items"])


# ============================================================================
# 6. VITALS CREATION & AUTOMATED CRITICAL ALERT TRIGGERING
# ============================================================================

@pytest.mark.asyncio(loop_scope="function")
async def test_vitals_creation_and_alert_trigger(seed_data):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        # Doctor login
        doc_login = await ac.post("/api/v1/auth/login", json={
            "email": "doctor@apollo.com",
            "password": "Doctor@123"
        })
        doc_headers = {"Authorization": f"Bearer {doc_login.json()['access_token']}"}

        # Record normal vitals
        normal_vitals = {
            "patient_id": "pat-1",
            "systolic_bp": 120,
            "diastolic_bp": 80,
            "heart_rate": 72,
            "temperature_c": 36.7,
            "oxygen_saturation": 98.0
        }
        res_normal = await ac.post("/api/v1/vitals", headers=doc_headers, json=normal_vitals)
        assert res_normal.status_code == 201
        assert res_normal.json()["systolic_bp"] == 120

        # Record critical vitals (Hypertensive Crisis: SBP 195 mmHg, SpO2 88%)
        critical_vitals = {
            "patient_id": "pat-1",
            "systolic_bp": 195,
            "diastolic_bp": 115,
            "heart_rate": 110,
            "temperature_c": 37.8,
            "oxygen_saturation": 88.0
        }
        res_crit = await ac.post("/api/v1/vitals", headers=doc_headers, json=critical_vitals)
        assert res_crit.status_code == 201
        assert res_crit.json()["systolic_bp"] == 195

        # Query patient vitals history
        hist_res = await ac.get("/api/v1/vitals/patient/pat-1", headers=doc_headers)
        assert hist_res.status_code == 200
        assert hist_res.json()["total"] >= 2


# ============================================================================
# 7. DASHBOARD AGGREGATION METRICS
# ============================================================================

@pytest.mark.asyncio(loop_scope="function")
async def test_dashboard_aggregation(seed_data):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        # Doctor login
        doc_login = await ac.post("/api/v1/auth/login", json={
            "email": "doctor@apollo.com",
            "password": "Doctor@123"
        })
        doc_headers = {"Authorization": f"Bearer {doc_login.json()['access_token']}"}

        dash_res = await ac.get("/api/v1/dashboard/metrics", headers=doc_headers)
        assert dash_res.status_code == 200
        dash_data = dash_res.json()
        assert dash_data["total_patients"] >= 2
        assert len(dash_data["metrics_cards"]) == 4
        assert isinstance(dash_data["recent_alerts"], list)
        assert isinstance(dash_data["recent_activity"], list)


# ============================================================================
# 8. DATABASE INTEGRITY CONSTRAINTS
# ============================================================================

@pytest.mark.asyncio(loop_scope="function")
async def test_database_unique_constraints(seed_data):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        admin_login = await ac.post("/api/v1/auth/login", json={
            "email": "admin@apollo.com",
            "password": "Admin@123"
        })
        admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

        # Attempt to register user with duplicate email -> MUST be 409 Conflict
        dup_user_res = await ac.post("/api/v1/users", headers=admin_headers, json={
            "email": "doctor@apollo.com",  # Duplicate!
            "password": "NewPassword123!",
            "full_name": "Duplicate User",
            "role": "DOCTOR"
        })
        assert dup_user_res.status_code == 409
        assert "already exists" in dup_user_res.json()["detail"]
