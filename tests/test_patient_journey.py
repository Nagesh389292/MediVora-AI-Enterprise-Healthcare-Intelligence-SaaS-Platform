"""
MediVora Patient — Automated Verification Suite
Validates Live Event-Driven Timeline, Care Companion Safe Q&A, Pending Result Guardian,
Financial Transparency & Disputes, Service Recovery Tickets, and Portable Medical Passport.
"""

import pytest
import pytest_asyncio
from datetime import datetime, timezone, timedelta
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import app
from app.core.security import hash_password, create_access_token
from app.models.all_models import (
    Organization, User, Patient, Appointment, Encounter, ClinicalNote, LabOrder, LabResult,
    VitalSign, Prescription, PrescriptionItem, AuditLog, HospitalEvent, WorkflowTask,
    PatientDischargeInstruction, TreatmentCostEstimate, PatientServiceTicket,
    PendingResultFollowUp, CaregiverAuthorization, PatientConsentRecord
)


@pytest_asyncio.fixture(loop_scope="function")
async def patient_fixtures(init_test_db):
    """Provisions hospital, patients, caregivers, doctors, prescriptions, and longitudinal care events."""
    from conftest import TestSessionLocal

    async with TestSessionLocal() as session:
        org = Organization(id="org-pat-journey-1", name="MediVora LifeCare Hospital", license_number="HOSP-LIFE-001")
        org2 = Organization(id="org-pat-journey-2", name="External Control Clinic", license_number="HOSP-EXT-002")
        session.add_all([org, org2])
        await session.flush()

        doc = User(
            id="doc-pat-1", organization_id=org.id, email="dr.mehta@lifecare.medivora.com",
            hashed_password=hash_password("Doctor@123"), full_name="Dr. Sunita Mehta", role="DOCTOR", is_active=True
        )
        other_doc = User(
            id="doc-pat-other", organization_id=org2.id, email="dr.external@other.medivora.com",
            hashed_password=hash_password("Doctor@123"), full_name="Dr. External Clinic", role="DOCTOR", is_active=True
        )
        pat_user = User(
            id="user-pat-1", organization_id=org.id, email="kavita.patel@patient.medivora.com",
            hashed_password=hash_password("Patient@123"), full_name="Kavita Patel", role="PATIENT", is_active=True
        )
        pat2_user = User(
            id="user-pat-2", organization_id=org.id, email="rohit.verma@patient.medivora.com",
            hashed_password=hash_password("Patient@123"), full_name="Rohit Verma", role="PATIENT", is_active=True
        )
        caregiver_user = User(
            id="user-cg-1", organization_id=org.id, email="suresh.patel@family.medivora.com",
            hashed_password=hash_password("Caregiver@123"), full_name="Suresh Patel", role="CAREGIVER", is_active=True
        )
        session.add_all([doc, other_doc, pat_user, pat2_user, caregiver_user])
        await session.flush()

        patient = Patient(
            id="pat-journey-alpha-1", organization_id=org.id, user_id=pat_user.id, mrn="MRN-LIFE-1001",
            first_name="Kavita", last_name="Patel", date_of_birth="1979-08-22", gender="FEMALE", blood_group="O+"
        )
        patient2 = Patient(
            id="pat-journey-beta-2", organization_id=org.id, user_id=pat2_user.id, mrn="MRN-LIFE-1002",
            first_name="Rohit", last_name="Verma", date_of_birth="1985-03-11", gender="MALE", blood_group="A+"
        )
        session.add_all([patient, patient2])
        await session.flush()

        now = datetime.now(timezone.utc)

        # Appointments (Completed, Cancelled, and Delayed/Overdue Scheduled)
        app1 = Appointment(
            id="app-demo-1", organization_id=org.id, patient_id=patient.id, doctor_id=doc.id,
            scheduled_start=now - timedelta(days=2), scheduled_end=now - timedelta(days=2, hours=-1),
            status="COMPLETED", reason_for_visit="Hypertension & Chronic Fatigue"
        )
        app_cancelled = Appointment(
            id="app-demo-cancel", organization_id=org.id, patient_id=patient.id, doctor_id=doc.id,
            scheduled_start=now - timedelta(days=1, hours=4), scheduled_end=now - timedelta(days=1, hours=3),
            status="CANCELLED", reason_for_visit="Rescheduled Lipid Follow-Up"
        )
        app_overdue = Appointment(
            id="app-demo-delay", organization_id=org.id, patient_id=patient.id, doctor_id=doc.id,
            scheduled_start=now - timedelta(hours=3), scheduled_end=now - timedelta(hours=2),
            status="SCHEDULED", reason_for_visit="Ophthalmology Retinal Screening"
        )
        # Encounter
        enc1 = Encounter(
            id="enc-demo-1", organization_id=org.id, patient_id=patient.id, doctor_id=doc.id,
            encounter_type="OUTPATIENT", status="FINISHED", chief_complaint="Elevated blood pressure and dizziness",
            started_at=now - timedelta(days=2, hours=-1)
        )
        # Prescription + Items (validates PostgreSQL async eager loading in Care Companion & Passport)
        rx1 = Prescription(
            id="rx-demo-1", encounter_id=enc1.id, patient_id=patient.id, doctor_id=doc.id,
            status="ACTIVE", signed_at=now - timedelta(days=1, hours=22)
        )
        rx_item1 = PrescriptionItem(
            id="rxi-demo-1", prescription_id=rx1.id, medication_name="Atorvastatin",
            dosage="20mg", frequency="Once nightly after dinner", duration_days=30,
            special_instructions="Avoid grapefruit juice"
        )
        # VitalSign
        vit1 = VitalSign(
            id="vit-demo-1", patient_id=patient.id, systolic_bp=148, diastolic_bp=92,
            heart_rate=78, respiratory_rate=16, temperature_c=36.8, oxygen_saturation=98.0,
            recorded_at=now - timedelta(days=2)
        )
        # Lab Order & Result
        lo1 = LabOrder(
            id="lo-demo-1", organization_id=org.id, encounter_id=enc1.id, patient_id=patient.id,
            ordered_by=doc.id, status="COMPLETED", specimen_type="Venous Blood", priority="ROUTINE",
            order_date=now - timedelta(days=2)
        )
        lr1 = LabResult(
            id="lr-demo-1", order_id=lo1.id, test_name="Serum Creatinine", category="Biochemistry",
            result_value="1.4", unit="mg/dL", ref_low=0.5, ref_high=1.1, is_abnormal=True
        )
        # Pending Result Follow-Up
        prf1 = PendingResultFollowUp(
            id="prf-demo-1", organization_id=org.id, patient_id=patient.id, encounter_id=enc1.id,
            lab_order_id=lo1.id, test_name="24-Hour Urine Protein", ordering_doctor_id=doc.id,
            status="RESULT_RECEIVED_UNREVIEWED", urgency="URGENT", patient_notified=False,
            created_at=now - timedelta(days=1)
        )
        # Discharge Instructions
        disc1 = PatientDischargeInstruction(
            id="disc-demo-1", organization_id=org.id, patient_id=patient.id, encounter_id=enc1.id,
            condition_summary_plain="Your blood pressure is being managed with Telmisartan. Keep a daily BP log.",
            warning_signs_json=["Severe throbbing headache", "Chest pressure", "Shortness of breath"],
            medication_schedule_json=[{
                "medication_name": "Telmisartan 40mg", "dosage": "1 tab daily",
                "timing": "Morning after breakfast", "purpose": "Blood pressure control", "duration_days": 30
            }],
            follow_up_instructions="Return to clinic in 3 weeks with 7-day BP diary.",
            patient_understood=False, created_at=now - timedelta(days=1)
        )
        # Cost Estimate
        cost1 = TreatmentCostEstimate(
            id="cost-demo-1", organization_id=org.id, patient_id=patient.id, encounter_id=enc1.id,
            service_category="OPD_CONSULT_AND_DIAGNOSTICS", estimated_total=3500.0,
            patient_estimated_share=1200.0, actual_billed_amount=3650.0, dispute_status="NONE",
            itemized_charges=[
                {"item": "Specialist Consultation", "category": "CONSULTATION", "amount": 800.0},
                {"item": "Renal Function Panel", "category": "LAB_INVESTIGATION", "amount": 2700.0}
            ],
            created_at=now - timedelta(days=2)
        )
        session.add_all([
            app1, app_cancelled, app_overdue, enc1, rx1, rx_item1, vit1, lo1, lr1, prf1, disc1, cost1
        ])
        await session.commit()

        doc_token, _ = create_access_token(subject=doc.id)
        other_doc_token, _ = create_access_token(subject=other_doc.id)
        pat_token, _ = create_access_token(subject=pat_user.id)
        pat2_token, _ = create_access_token(subject=pat2_user.id)
        caregiver_token, _ = create_access_token(subject=caregiver_user.id)

        return {
            "org": org, "org2": org2, "doc": doc, "other_doc": other_doc,
            "patient": patient, "patient2": patient2,
            "pat_user": pat_user, "pat2_user": pat2_user, "caregiver_user": caregiver_user,
            "prf1": prf1, "disc1": disc1, "cost1": cost1,
            "doc_token": doc_token, "other_doc_token": other_doc_token,
            "pat_token": pat_token, "pat2_token": pat2_token, "caregiver_token": caregiver_token,
        }


@pytest.mark.asyncio
async def test_live_patient_journey_timeline(patient_fixtures):
    """Verifies that actual hospital workflow events synthesize into a reassuring timeline with 'What happens next?'."""
    data = patient_fixtures
    headers = {"Authorization": f"Bearer {data['pat_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get(f"/api/v1/patient-journey/timeline/{data['patient'].id}", headers=headers)
        assert res.status_code == 200
        tl = res.json()
        assert tl["patient_id"] == data["patient"].id
        assert len(tl["steps"]) >= 4
        assert len(tl["what_happens_next_summary"]) > 0


@pytest.mark.asyncio
async def test_care_companion_qa_and_emergency_interception(patient_fixtures):
    """Verifies conversational Q&A and safety interception for acute emergency symptoms."""
    data = patient_fixtures
    headers = {"Authorization": f"Bearer {data['pat_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Normal medication query
        res1 = await ac.post(
            f"/api/v1/patient-journey/companion/{data['patient'].id}/query",
            json={"query": "Which medicine should I take after breakfast?"},
            headers=headers
        )
        assert res1.status_code == 200
        assert res1.json()["source_category"] == "MEDICATIONS"
        assert not res1.json()["is_emergency_routed"]

        # Acute Emergency Intercept
        res2 = await ac.post(
            f"/api/v1/patient-journey/companion/{data['patient'].id}/query",
            json={"query": "I have sudden severe chest pain and dizziness"},
            headers=headers
        )
        assert res2.status_code == 200
        assert res2.json()["is_emergency_routed"] is True
        assert "EMERGENCY" in res2.json()["answer"]


@pytest.mark.asyncio
async def test_pending_result_guardian_closed_loop_followup(patient_fixtures):
    """Verifies closed-loop accountability for pending lab results and physician action recording."""
    data = patient_fixtures
    doc_headers = {"Authorization": f"Bearer {data['doc_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get("/api/v1/patient-journey/guardian", headers=doc_headers)
        assert res.status_code == 200
        pending = res.json()
        assert len(pending) >= 1

        target = pending[0]
        act_res = await ac.post(
            f"/api/v1/patient-journey/guardian/{target['id']}/action",
            json={"action_note": "Reviewed 24h urine protein: mild proteinuria noted. Advised low-salt diet and nephrology consult.", "notify_patient": True},
            headers=doc_headers
        )
        assert act_res.status_code == 200
        assert act_res.json()["status"] == "SUCCESS"


@pytest.mark.asyncio
async def test_discharge_plan_and_patient_acknowledgement(patient_fixtures):
    """Verifies patient-friendly discharge instructions and comprehension sign-off."""
    data = patient_fixtures
    pat_headers = {"Authorization": f"Bearer {data['pat_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get(f"/api/v1/patient-journey/discharge-plan/{data['patient'].id}", headers=pat_headers)
        assert res.status_code == 200
        plan = res.json()
        assert len(plan["warning_signs"]) >= 1
        assert len(plan["medications"]) >= 1

        ack_res = await ac.post(
            f"/api/v1/patient-journey/discharge-plan/{plan['id']}/acknowledge",
            json={"patient_understood": True, "confirm_text": "I have read and understood my medications and warning signs."},
            headers=pat_headers
        )
        assert ack_res.status_code == 200
        assert ack_res.json()["patient_understood"] is True


@pytest.mark.asyncio
async def test_financial_transparency_and_dispute(patient_fixtures):
    """Verifies itemized cost estimates vs actual bills and dispute submission."""
    data = patient_fixtures
    pat_headers = {"Authorization": f"Bearer {data['pat_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get(f"/api/v1/patient-journey/financials/{data['patient'].id}", headers=pat_headers)
        assert res.status_code == 200
        estimates = res.json()
        assert len(estimates) >= 1

        est_id = estimates[0]["id"]
        disp_res = await ac.post(
            f"/api/v1/patient-journey/financials/{est_id}/dispute",
            json={"dispute_reason": "I was billed for an additional renal lab panel not ordered by Dr. Mehta."},
            headers=pat_headers
        )
        assert disp_res.status_code == 200
        assert disp_res.json()["status"] == "DISPUTED"


@pytest.mark.asyncio
async def test_patient_service_ticket_and_medical_passport(patient_fixtures):
    """Verifies service recovery ticket creation and portable medical passport generation."""
    data = patient_fixtures
    pat_headers = {"Authorization": f"Bearer {data['pat_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Create ticket
        t_res = await ac.post(
            f"/api/v1/patient-journey/tickets/{data['patient'].id}",
            json={"category": "WAIT_TIME", "description": "Waited over 45 minutes for morning blood draw without explanation."},
            headers=pat_headers
        )
        assert t_res.status_code == 200
        assert t_res.json()["status"] == "CREATED"

        # Medical Passport
        p_res = await ac.get(f"/api/v1/patient-journey/passport/{data['patient'].id}", headers=pat_headers)
        assert p_res.status_code == 200
        pass_data = p_res.json()
        assert "passport_id" in pass_data
        assert "digital_signature" in pass_data
        assert pass_data["patient_name"] == "Kavita Patel"


@pytest.mark.asyncio
async def test_timeline_honesty_chronological_order_and_no_fabrication(patient_fixtures):
    """Verifies timeline reflects real persisted events in chronological order with honest CANCELLED/DELAYED states and no fabricated steps."""
    data = patient_fixtures
    headers = {"Authorization": f"Bearer {data['pat_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get(f"/api/v1/patient-journey/timeline/{data['patient'].id}", headers=headers)
        assert res.status_code == 200
        tl = res.json()

        steps = tl["steps"]
        step_ids = [s["step_id"] for s in steps]
        statuses = [s["status"] for s in steps]
        serialized = str(tl)

        assert "step-init" not in step_ids
        assert "Pre-visit preparation documents verified" not in serialized
        assert "Attending Consultant" not in (tl.get("attending_doctor_name") or "")
        assert tl["attending_doctor_name"] == "Dr. Sunita Mehta"

        assert "COMPLETED" in statuses
        assert "CANCELLED" in statuses
        assert "DELAYED" in statuses
        assert "AWAITING_ACTION" in statuses

        timestamps = [
            datetime.fromisoformat(s["timestamp"].replace("Z", "+00:00"))
            for s in steps
            if s.get("timestamp")
        ]
        assert len(timestamps) >= 5
        assert timestamps == sorted(timestamps)


@pytest.mark.asyncio
async def test_companion_with_persisted_prescriptions_and_passport_verification(patient_fixtures):
    """Verifies async PostgreSQL eager-loading of Prescription.items in Care Companion and verifiable Medical Passport."""
    data = patient_fixtures
    pat_headers = {"Authorization": f"Bearer {data['pat_token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        comp_res = await ac.post(
            f"/api/v1/patient-journey/companion/{data['patient'].id}/query",
            json={"query": "Please summarize my active prescription medicines"},
            headers=pat_headers,
        )
        assert comp_res.status_code == 200
        comp_body = comp_res.json()
        assert comp_body["source_category"] == "MEDICATIONS"
        assert "Atorvastatin" in comp_body["answer"]
        assert not comp_body["is_emergency_routed"]

        pass_res = await ac.get(f"/api/v1/patient-journey/passport/{data['patient'].id}", headers=pat_headers)
        assert pass_res.status_code == 200
        passport = pass_res.json()
        assert len(passport["digital_signature"]) == 32
        int(passport["digital_signature"], 16)
        assert any(rx["medication"] == "Atorvastatin" for rx in passport["current_prescriptions"])


@pytest.mark.asyncio
async def test_bola_idor_and_cross_org_denial(patient_fixtures):
    """Verifies same-org patient IDOR and cross-org clinician access attempts fail closed with 403/404."""
    data = patient_fixtures
    pat2_headers = {"Authorization": f"Bearer {data['pat2_token']}"}
    other_doc_headers = {"Authorization": f"Bearer {data['other_doc_token']}"}
    pat1_id = data["patient"].id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Patient 2 cannot read or act on Patient 1's records (BOLA/IDOR)
        for path in [
            f"/api/v1/patient-journey/timeline/{pat1_id}",
            f"/api/v1/patient-journey/financials/{pat1_id}",
            f"/api/v1/patient-journey/passport/{pat1_id}",
            f"/api/v1/patient-journey/caregivers/{pat1_id}",
        ]:
            assert (await ac.get(path, headers=pat2_headers)).status_code == 403

        assert (
            await ac.post(
                f"/api/v1/patient-journey/discharge-plan/{data['disc1'].id}/acknowledge",
                json={"patient_understood": True, "confirm_text": "IDOR attempt"},
                headers=pat2_headers,
            )
        ).status_code == 403

        assert (
            await ac.post(
                f"/api/v1/patient-journey/financials/{data['cost1'].id}/dispute",
                json={"dispute_reason": "IDOR billing dispute attempt"},
                headers=pat2_headers,
            )
        ).status_code == 403

        # 2. Cross-organization clinician cannot read or mutate Org 1's patient records
        assert (
            await ac.get(f"/api/v1/patient-journey/timeline/{pat1_id}", headers=other_doc_headers)
        ).status_code == 403
        assert (
            await ac.post(
                f"/api/v1/patient-journey/discharge-plan/{data['disc1'].id}/acknowledge",
                json={"patient_understood": True, "confirm_text": "Cross-org ack attempt"},
                headers=other_doc_headers,
            )
        ).status_code == 403
        assert (
            await ac.post(
                f"/api/v1/patient-journey/guardian/{data['prf1'].id}/action",
                json={"action_note": "Cross-org clinician note", "notify_patient": False},
                headers=other_doc_headers,
            )
        ).status_code == 404


@pytest.mark.asyncio
async def test_caregiver_delegation_hierarchy_and_consent_revocation(patient_fixtures):
    """Verifies caregiver permission tiers, direct revocation, and cascading consent revocation."""
    data = patient_fixtures
    pat_headers = {"Authorization": f"Bearer {data['pat_token']}"}
    cg_headers = {"Authorization": f"Bearer {data['caregiver_token']}"}
    doc_headers = {"Authorization": f"Bearer {data['doc_token']}"}
    pat_id = data["patient"].id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Unauthorized caregiver is denied before delegation
        assert (await ac.get(f"/api/v1/patient-journey/timeline/{pat_id}", headers=cg_headers)).status_code == 403

        # 2. Grant APPOINTMENTS_ONLY -> still denied VIEW_TIMELINE endpoints
        g1 = await ac.post(
            f"/api/v1/patient-journey/caregivers/{pat_id}",
            json={
                "caregiver_email": data["caregiver_user"].email,
                "relationship_type": "SPOUSE",
                "permissions": "APPOINTMENTS_ONLY",
            },
            headers=pat_headers,
        )
        assert g1.status_code == 201
        assert (await ac.get(f"/api/v1/patient-journey/timeline/{pat_id}", headers=cg_headers)).status_code == 403

        # 3. Upgrade to VIEW_TIMELINE -> read timeline & financials allowed; FULL_CARE_DELEGATE & consent actions denied
        g2 = await ac.post(
            f"/api/v1/patient-journey/caregivers/{pat_id}",
            json={
                "caregiver_email": data["caregiver_user"].email,
                "relationship_type": "SPOUSE",
                "permissions": "VIEW_TIMELINE",
            },
            headers=pat_headers,
        )
        assert g2.status_code == 201
        assert (await ac.get(f"/api/v1/patient-journey/timeline/{pat_id}", headers=cg_headers)).status_code == 200
        assert (await ac.get(f"/api/v1/patient-journey/financials/{pat_id}", headers=cg_headers)).status_code == 200
        assert (await ac.get(f"/api/v1/patient-journey/passport/{pat_id}", headers=cg_headers)).status_code == 403
        assert (
            await ac.post(
                f"/api/v1/patient-journey/discharge-plan/{data['disc1'].id}/acknowledge",
                json={"patient_understood": True, "confirm_text": "Caregiver tier check"},
                headers=cg_headers,
            )
        ).status_code == 403

        # Caregiver can never modify caregiver delegations or consent records (allow_caregiver=False)
        assert (
            await ac.post(
                f"/api/v1/patient-journey/caregivers/{pat_id}",
                json={
                    "caregiver_email": data["caregiver_user"].email,
                    "relationship_type": "SPOUSE",
                    "permissions": "FULL_CARE_DELEGATE",
                },
                headers=cg_headers,
            )
        ).status_code == 403

        # 4. Upgrade to FULL_CARE_DELEGATE -> passport and discharge acknowledgement succeed
        g3 = await ac.post(
            f"/api/v1/patient-journey/caregivers/{pat_id}",
            json={
                "caregiver_email": data["caregiver_user"].email,
                "relationship_type": "SPOUSE",
                "permissions": "FULL_CARE_DELEGATE",
            },
            headers=pat_headers,
        )
        assert g3.status_code == 201
        auth_id = g3.json()["id"]
        assert (await ac.get(f"/api/v1/patient-journey/passport/{pat_id}", headers=cg_headers)).status_code == 200
        assert (
            await ac.post(
                f"/api/v1/patient-journey/discharge-plan/{data['disc1'].id}/acknowledge",
                json={"patient_understood": True, "confirm_text": "Authorized spouse confirmed discharge plan."},
                headers=cg_headers,
            )
        ).status_code == 200

        # 5. Revoking DATA_SHARING_PASSPORT consent blocks passport export with 403
        c_rev_pass = await ac.post(
            f"/api/v1/patient-journey/consent/{pat_id}",
            json={"consent_type": "DATA_SHARING_PASSPORT", "granted": False, "notes": "Temporarily pause external export"},
            headers=pat_headers,
        )
        assert c_rev_pass.status_code == 201
        assert (await ac.get(f"/api/v1/patient-journey/passport/{pat_id}", headers=pat_headers)).status_code == 403
        assert (await ac.get(f"/api/v1/patient-journey/passport/{pat_id}", headers=cg_headers)).status_code == 403

        # 6. Revoking CAREGIVER_ACCESS consent immediately invalidates caregiver access
        c_rev_cg = await ac.post(
            f"/api/v1/patient-journey/consent/{pat_id}",
            json={"consent_type": "CAREGIVER_ACCESS", "granted": False, "notes": "Revoke family access"},
            headers=pat_headers,
        )
        assert c_rev_cg.status_code == 201
        assert (await ac.get(f"/api/v1/patient-journey/timeline/{pat_id}", headers=cg_headers)).status_code == 403

        # 7. Staff service ticket resolution works cleanly
        t_create = await ac.post(
            f"/api/v1/patient-journey/tickets/{pat_id}",
            json={"category": "COMMUNICATION", "description": "Need clearer lab prep timing"},
            headers=pat_headers,
        )
        ticket_id = t_create.json()["ticket_id"]
        t_res = await ac.post(
            f"/api/v1/patient-journey/tickets/{ticket_id}/resolve",
            json={"resolution_summary": "Nursing coordinator called patient with written prep schedule.", "patient_satisfied": True},
            headers=doc_headers,
        )
        assert t_res.status_code == 200
        assert t_res.json()["status"] == "RESOLVED"


@pytest.mark.asyncio
async def test_patient_api_never_exposes_internal_clinical_notes_or_staff_operations(patient_fixtures):
    """Negative security test: Patient-facing endpoints must never leak internal SOAP notes, SLA alerts, or staff-only endpoints."""
    from conftest import TestSessionLocal

    data = patient_fixtures
    pat_headers = {"Authorization": f"Bearer {data['pat_token']}"}
    cg_headers = {"Authorization": f"Bearer {data['caregiver_token']}"}
    pat_id = data["patient"].id

    async with TestSessionLocal() as session:
        now = datetime.now(timezone.utc)
        session.add(
            ClinicalNote(
                id="cn-secret-1",
                encounter_id="enc-demo-1",
                subjective="INTERNAL_SOAP_SUBJECTIVE_DO_NOT_LEAK",
                objective="INTERNAL_SOAP_OBJECTIVE_DO_NOT_LEAK",
                assessment="INTERNAL_SOAP_ASSESSMENT_DO_NOT_LEAK",
                plan="INTERNAL_SOAP_PLAN_DO_NOT_LEAK",
            )
        )
        session.add(
            HospitalEvent(
                id="ev-secret-sla-1",
                organization_id=data["org"].id,
                patient_id=pat_id,
                event_type="SLA_BREACH_ESCALATION",
                severity="URGENT",
                payload={"internal_note": "INTERNAL_SLA_ESCALATION_DO_NOT_LEAK"},
                occurred_at=now - timedelta(hours=2),
            )
        )
        session.add(
            HospitalEvent(
                id="ev-secret-safety-1",
                organization_id=data["org"].id,
                patient_id=pat_id,
                event_type="SAFETY_SURVEILLANCE_TRIGGERED",
                severity="CRITICAL",
                payload={"score": 8},
                occurred_at=now - timedelta(hours=1),
            )
        )
        session.add(
            WorkflowTask(
                id="wt-disc-secret-1",
                organization_id=data["org"].id,
                patient_id=pat_id,
                workflow_type="DISCHARGE_PIPELINE",
                stage="DOCUMENTATION_BILLING",
                title="Internal Billing Preauth Audit",
                status="BLOCKED",
                blocking_reason="INTERNAL_STAFF_BLOCKER_NOTE_DO_NOT_LEAK",
                assigned_role="ADMIN",
                sla_minutes=60,
                created_at=now - timedelta(minutes=30),
            )
        )
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        tl_res = await ac.get(f"/api/v1/patient-journey/timeline/{pat_id}", headers=pat_headers)
        assert tl_res.status_code == 200
        tl_text = str(tl_res.json())

        pass_res = await ac.get(f"/api/v1/patient-journey/passport/{pat_id}", headers=pat_headers)
        assert pass_res.status_code == 200
        pass_text = str(pass_res.json())

        for forbidden_token in [
            "INTERNAL_SOAP_SUBJECTIVE_DO_NOT_LEAK",
            "INTERNAL_SOAP_OBJECTIVE_DO_NOT_LEAK",
            "INTERNAL_SOAP_ASSESSMENT_DO_NOT_LEAK",
            "INTERNAL_SOAP_PLAN_DO_NOT_LEAK",
            "INTERNAL_STAFF_BLOCKER_NOTE_DO_NOT_LEAK",
            "Sla Breach Escalation",
            "Safety Surveillance Triggered",
            "SOAP",
        ]:
            assert forbidden_token not in tl_text
            assert forbidden_token not in pass_text

        # Staff-only queue endpoints & Sentinel operations must deny PATIENT and CAREGIVER roles with 403
        for headers in (pat_headers, cg_headers):
            assert (await ac.get("/api/v1/patient-journey/tickets", headers=headers)).status_code == 403
            assert (await ac.get("/api/v1/patient-journey/guardian", headers=headers)).status_code == 403
            assert (await ac.get("/api/v1/sentinel/operations/summary", headers=headers)).status_code == 403
            assert (await ac.get("/api/v1/sentinel/tasks", headers=headers)).status_code == 403
