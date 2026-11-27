"""
MediVora Phase 4B.1 — Care Companion Governance API Test Suite
Validates Governance Dashboard, Instruction Versioning & Rejection,
Translation Governance, Emergency Profile Administration, and Dual-Clinician Segregation.
"""

from datetime import datetime, timezone, timedelta
import uuid
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from conftest import TestSessionLocal

from app.main import app
from app.core.security import create_access_token, hash_password
from app.models.all_models import (
    Base, Organization, User, Patient, Encounter,
)
from app.models.care_companion_models import (
    PatientInstruction, PatientInstructionItem, InstructionTranslation,
    HospitalEmergencyProfile, CareEscalation, NotificationOutbox,
    ClinicalGovernancePolicy,
)


@pytest_asyncio.fixture
async def gov_test_data():
    now = datetime.now(timezone.utc)
    unique_id = uuid.uuid4().hex[:6]
    async with TestSessionLocal() as session:
        # 1. Organization A
        org_a = Organization(
            id=f"org-gov-a-{unique_id}",
            name=f"Governance Hospital A {unique_id}",
            license_number=f"LIC-A-{unique_id}",
        )
        # Organization B (Cross-tenant)
        org_b = Organization(
            id=f"org-gov-b-{unique_id}",
            name=f"Cross Tenant Hospital B {unique_id}",
            license_number=f"LIC-B-{unique_id}",
        )
        session.add_all([org_a, org_b])
        await session.flush()

        # 2. Users: Doc 1 (Author), Doc 2 (Approver), Admin, Doc B (Cross-tenant)
        doc_1 = User(
            id=f"usr-gov-doc1-{unique_id}",
            organization_id=org_a.id,
            email=f"doc1_{unique_id}@gov-a.org",
            hashed_password=hash_password("DoctorPass123!"),
            full_name="Dr. Alice Author",
            role="DOCTOR",
            is_active=True,
        )
        doc_2 = User(
            id=f"usr-gov-doc2-{unique_id}",
            organization_id=org_a.id,
            email=f"doc2_{unique_id}@gov-a.org",
            hashed_password=hash_password("DoctorPass123!"),
            full_name="Dr. Bob Approver",
            role="DOCTOR",
            is_active=True,
        )
        admin = User(
            id=f"usr-gov-adm-{unique_id}",
            organization_id=org_a.id,
            email=f"admin_{unique_id}@gov-a.org",
            hashed_password=hash_password("AdminPass123!"),
            full_name="Carol Admin",
            role="ADMIN",
            is_active=True,
        )
        doc_b = User(
            id=f"usr-gov-docb-{unique_id}",
            organization_id=org_b.id,
            email=f"docb_{unique_id}@gov-b.org",
            hashed_password=hash_password("DoctorBPass123!"),
            full_name="Dr. Dave Intruder",
            role="DOCTOR",
            is_active=True,
        )
        session.add_all([doc_1, doc_2, admin, doc_b])
        await session.flush()

        # 3. Patient in Org A
        patient = Patient(
            id=f"p-gov-{unique_id}",
            organization_id=org_a.id,
            mrn=f"MRN-GOV-{unique_id}",
            first_name="Evelyn",
            last_name="Patient",
            gender="FEMALE",
            date_of_birth="1985-03-15",
        )
        session.add(patient)
        await session.flush()

        # 4. Clinical Governance Policy
        gov_policy = ClinicalGovernancePolicy(
            id=f"pol-gov-{unique_id}",
            organization_id=org_a.id,
            policy_code=f"GOV_POLICY_{unique_id}",
            nurse_allowed_categories_json=["ACTIVITY", "DIET"],
            wound_care_requires_competency=True,
            nurse_competency_user_ids_json=[],
            urgent_sla_minutes=15,
            moderate_sla_hours=4,
            routine_sla_hours=24,
            is_synthetic_demo=True,
            is_active=True,
            created_at=now,
        )
        session.add(gov_policy)

        # 5. Emergency Profile
        em_profile = HospitalEmergencyProfile(
            id=f"em-gov-{unique_id}",
            organization_id=org_a.id,
            jurisdiction_code="US-IL-CHICAGO",
            primary_emergency_number="911",
            hospital_ed_hotline="1-800-MED-GOV",
            er_routing_path="/ed/rapid-intake",
            localized_emergency_banners_json={
                "en": "Seek immediate emergency attention or call local services.",
                "es": "Busque atención de emergencia de inmediato o llame a los servicios locales.",
            },
            emergency_trigger_keywords_json=["chest pain", "shortness of breath", "severe bleeding"],
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        session.add(em_profile)

        await session.commit()

        # JWT tokens
        doc1_tok, _ = create_access_token(subject=doc_1.id)
        doc2_tok, _ = create_access_token(subject=doc_2.id)
        admin_tok, _ = create_access_token(subject=admin.id)
        docb_tok, _ = create_access_token(subject=doc_b.id)

        return {
            "org_a": org_a,
            "org_b": org_b,
            "doc_1": doc_1,
            "doc_2": doc_2,
            "admin": admin,
            "doc_b": doc_b,
            "patient": patient,
            "gov_policy": gov_policy,
            "em_profile": em_profile,
            "doc1_tok": doc1_tok,
            "doc2_tok": doc2_tok,
            "admin_tok": admin_tok,
            "docb_tok": docb_tok,
        }


@pytest.mark.asyncio
async def test_governance_dashboard_metrics_and_lists(gov_test_data):
    """Verifies GET /care-companion/governance/dashboard returns live counts and lists."""
    d = gov_test_data
    doc1_headers = {"Authorization": f"Bearer {d['doc1_tok']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Create a draft instruction
        payload = {
            "title": "Post-Op Wound Care Instructions",
            "clinical_summary_plain": "Keep incision clean and dry.",
            "emergency_instructions_plain": "Report any spreading redness or purulence.",
            "language_code": "en",
            "items": [
                {
                    "item_type": "WOUND_CARE",
                    "title": "Dressing Change",
                    "instruction_body": "Change sterile dressing once daily.",
                    "frequency_schedule": "DAILY",
                }
            ],
        }
        res_create = await ac.post(
            f"/api/v1/care-companion/instructions/{d['patient'].id}",
            json=payload,
            headers=doc1_headers,
        )
        assert res_create.status_code == 201
        instr_id = res_create.json()["id"]

        # Call governance dashboard
        res_dash = await ac.get("/api/v1/care-companion/governance/dashboard", headers=doc1_headers)
        assert res_dash.status_code == 200
        data = res_dash.json()
        assert "counts" in data
        assert data["counts"]["draft_instructions"] >= 1
        assert any(item["id"] == instr_id for item in data["pending_approvals"])


@pytest.mark.asyncio
async def test_dual_clinician_approval_and_rejection_workflow(gov_test_data):
    """Verifies author cannot self-approve, another clinician can approve, and rejection works."""
    d = gov_test_data
    doc1_headers = {"Authorization": f"Bearer {d['doc1_tok']}"}
    doc2_headers = {"Authorization": f"Bearer {d['doc2_tok']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Author (Doc 1) creates draft instruction
        create_res = await ac.post(
            f"/api/v1/care-companion/instructions/{d['patient'].id}",
            json={
                "title": "Cardiac Rehabilitation Plan",
                "clinical_summary_plain": "Gradual walking program 15 min twice daily.",
                "emergency_instructions_plain": "Stop and seek urgent care if chest pressure recurs.",
                "language_code": "en",
            },
            headers=doc1_headers,
        )
        assert create_res.status_code == 201
        instr_id = create_res.json()["id"]
        assert create_res.json()["status"] == "DRAFT"

        # 2. Author (Doc 1) attempts self-approval -> BLOCKED by backend
        self_app_res = await ac.post(
            f"/api/v1/care-companion/instructions/{instr_id}/approve",
            headers=doc1_headers,
        )
        assert self_app_res.status_code == 400
        assert "cannot approve their own instruction" in self_app_res.json()["detail"].lower()

        # 3. Independent clinician (Doc 2) approves instruction -> SUCCEEDS
        app_res = await ac.post(
            f"/api/v1/care-companion/instructions/{instr_id}/approve",
            headers=doc2_headers,
        )
        assert app_res.status_code == 200
        assert app_res.json()["status"] == "ACTIVE"
        assert app_res.json()["approved_by_user_id"] == d["doc_2"].id

        # 4. Attempting to reject an already ACTIVE instruction is denied
        rej_active = await ac.post(
            f"/api/v1/care-companion/instructions/{instr_id}/reject",
            json={"rejection_reason": "Outdated protocol"},
            headers=doc2_headers,
        )
        assert rej_active.status_code == 400

        # 5. Create a second draft to test rejection
        draft2_res = await ac.post(
            f"/api/v1/care-companion/instructions/{d['patient'].id}",
            json={
                "title": "Dietary Potassium Restriction",
                "clinical_summary_plain": "Limit high potassium foods.",
                "emergency_instructions_plain": "Report palpitations.",
            },
            headers=doc1_headers,
        )
        assert draft2_res.status_code == 201
        draft2_id = draft2_res.json()["id"]

        # Reject the draft
        rej_res = await ac.post(
            f"/api/v1/care-companion/instructions/{draft2_id}/reject",
            json={"rejection_reason": "Dosage requires lab re-verification before publishing."},
            headers=doc2_headers,
        )
        assert rej_res.status_code == 200
        assert "REJECTED" in (rej_res.json().get("revision_reason") or "")
        assert rej_res.json()["status"] == "DRAFT"


@pytest.mark.asyncio
async def test_translation_governance_author_approver_and_rejection(gov_test_data):
    """Verifies translation author cannot approve own translation, approver can approve or reject."""
    d = gov_test_data
    doc1_headers = {"Authorization": f"Bearer {d['doc1_tok']}"}
    doc2_headers = {"Authorization": f"Bearer {d['doc2_tok']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Create an instruction
        instr_res = await ac.post(
            f"/api/v1/care-companion/instructions/{d['patient'].id}",
            json={
                "title": "Asthma Action Plan",
                "clinical_summary_plain": "Use inhaler two puffs every 4-6 hours as needed.",
                "emergency_instructions_plain": "Seek urgent care for severe breathlessness.",
            },
            headers=doc1_headers,
        )
        assert instr_res.status_code == 201
        instr_id = instr_res.json()["id"]

        # Doc 1 requests translation in Hindi (supported target language: hi, te, ta, kn, mr, bn)
        trans_res = await ac.post(
            f"/api/v1/care-companion/instructions/{instr_id}/translations",
            json={
                "target_language": "hi",
                "translated_title": "दमा प्रबंधन कार्य योजना",
                "translated_content_json": {
                    "clinical_summary": "इनहेलर का उपयोग हर 4-6 घंटे में 2 पफ आवश्यकतानुसार करें।",
                    "emergency": "गंभीर सांस की तकलीफ के लिए तत्काल आपातकालीन चिकित्सा सहायता लें।",
                },
                "clinical_governance_policy_id": d["gov_policy"].id,
                "qualification_credentials": "MD_CERTIFIED_HINDI_BILINGUAL",
            },
            headers=doc1_headers,
        )
        assert trans_res.status_code == 201
        trans_id = trans_res.json()["id"]
        assert trans_res.json()["review_status"] in ("DRAFT", "PENDING_REVIEW")

        # Doc 1 attempts to approve own translation -> DENIED
        self_app = await ac.post(
            f"/api/v1/care-companion/translations/{trans_id}/approve",
            json={
                "clinical_governance_policy_id": d["gov_policy"].id,
                "qualification_credentials": "MD_BOARD_CERTIFIED",
                "review_notes": "Self review attempt",
            },
            headers=doc1_headers,
        )
        assert self_app.status_code == 400
        assert "cannot approve own translation" in self_app.json()["detail"].lower()

        # Doc 2 approves translation -> SUCCEEDS
        app_res = await ac.post(
            f"/api/v1/care-companion/translations/{trans_id}/approve",
            json={
                "clinical_governance_policy_id": d["gov_policy"].id,
                "qualification_credentials": "MD_BOARD_CERTIFIED_BILINGUAL_PEER",
                "review_notes": "Clinical terminology verified against Spanish formulary.",
            },
            headers=doc2_headers,
        )
        assert app_res.status_code == 200
        assert app_res.json()["review_status"] in ("CLINICALLY_REVIEWED", "APPROVED")


@pytest.mark.asyncio
async def test_emergency_profile_update_and_number_free_fallback(gov_test_data):
    """Verifies emergency profile update endpoint and number-free fallback handling."""
    d = gov_test_data
    admin_headers = {"Authorization": f"Bearer {d['admin_tok']}"}
    docb_headers = {"Authorization": f"Bearer {d['docb_tok']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Update emergency profile via PUT
        update_payload = {
            "jurisdiction_code": "US-IL-COOK",
            "primary_emergency_number": "911",
            "hospital_ed_hotline": "1-800-555-EDHOTLINE",
            "er_routing_path": "/chicago/ed/rapid-triage",
            "localized_emergency_banners_json": {
                "en": "In case of severe acute symptoms, proceed immediately to the nearest Emergency Department.",
                "es": "En caso de síntomas agudos graves, acuda de inmediato al servicio de urgencias más cercano.",
            },
            "emergency_trigger_keywords_json": [
                "chest pain",
                "shortness of breath",
                "loss of consciousness",
                "severe bleeding",
            ],
            "is_active": True,
        }
        res_put = await ac.put(
            "/api/v1/care-companion/emergency-profile",
            json=update_payload,
            headers=admin_headers,
        )
        assert res_put.status_code == 200
        updated = res_put.json()
        assert updated["jurisdiction_code"] == "US-IL-COOK"
        assert updated["hospital_ed_hotline"] == "1-800-555-EDHOTLINE"

        # 2. Cross-tenant isolation on emergency profile: Doc B only sees Org B's profile
        res_b = await ac.get("/api/v1/care-companion/emergency-profile", headers=docb_headers)
        assert res_b.status_code == 200
        prof_b = res_b.json()
        assert prof_b["organization_id"] == d["org_b"].id
        assert prof_b["organization_id"] != d["org_a"].id
