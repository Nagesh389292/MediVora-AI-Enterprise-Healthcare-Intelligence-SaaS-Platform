"""
MediVora Sentinel — 300-Bed Multi-Specialty Hospital Seed Engine (SYNTHETIC_DEMO)
Generates deterministic departments, 300 beds, workflow bottlenecks, surgical schedule,
safety surveillance alerts, discharge pipelines, and patient journey demonstration records.
"""

import asyncio
import uuid
from datetime import datetime, timezone, timedelta
from typing import Dict, Set
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import asc

from app.core.utils import record_audit_log
from app.models.all_models import (
    Department, HospitalBed, Patient, User,
    WorkflowTask, WorkflowDependency, SafetySurveillanceAlert,
    SurgicalCase, PatientDischargeInstruction, TreatmentCostEstimate,
    PatientServiceTicket, PendingResultFollowUp, LabOrder, Encounter,
    RevenueIntegrityCase
)

_SEED_LOCKS: Dict[str, asyncio.Lock] = {}


def _get_org_lock(organization_id: str) -> asyncio.Lock:
    lock = _SEED_LOCKS.get(organization_id)
    if lock is None:
        lock = asyncio.Lock()
        _SEED_LOCKS[organization_id] = lock
    return lock


async def seed_300bed_hospital_data(
    session: AsyncSession,
    organization_id: str,
    actor_user_id: str | None = None,
) -> Dict[str, int]:
    """
    Populates 300-bed operational demo data for the organization safely and idempotently.
    Protected by an in-process per-organization async lock and keyed existence checks.
    All generated records carry explicit SYNTHETIC_DEMO origin labeling.
    """
    async with _get_org_lock(organization_id):
        now = datetime.now(timezone.utc)

        # 1. Seed Departments (Sum = 300 beds: 30+15+15+10+50+40+50+82+8 = 300)
        dept_configs = [
            {"name": "Emergency Department", "code": "ED", "type": "EMERGENCY", "floor": "Ground", "cap": 30},
            {"name": "Medical Intensive Care Unit", "code": "MICU", "type": "ICU", "floor": "2nd Floor", "cap": 15},
            {"name": "Surgical Intensive Care Unit", "code": "SICU", "type": "ICU", "floor": "2nd Floor", "cap": 15},
            {"name": "Coronary Care Unit", "code": "CICU", "type": "ICU", "floor": "3rd Floor", "cap": 10},
            {"name": "Cardiology Inpatient Ward", "code": "CARD", "type": "INPATIENT", "floor": "3rd Floor", "cap": 50},
            {"name": "Neurology & Stroke Unit", "code": "NEUR", "type": "INPATIENT", "floor": "4th Floor", "cap": 40},
            {"name": "Orthopedics & Trauma Ward", "code": "ORTH", "type": "INPATIENT", "floor": "5th Floor", "cap": 50},
            {"name": "General Surgery & Medicine", "code": "GEN", "type": "INPATIENT", "floor": "6th Floor", "cap": 82},
            {"name": "Operating Theatres (8 Suites)", "code": "OR", "type": "SURGICAL", "floor": "2nd Floor", "cap": 8},
            {"name": "Central Pathology Laboratory", "code": "LAB", "type": "ANCILLARY", "floor": "1st Floor", "cap": 0},
            {"name": "Inpatient Pharmacy", "code": "PHARM", "type": "ANCILLARY", "floor": "Ground", "cap": 0},
        ]

        existing_dept_res = await session.execute(
            select(Department).where(Department.organization_id == organization_id)
        )
        dept_objs: Dict[str, Department] = {}
        for existing_d in existing_dept_res.scalars().all():
            if existing_d.code not in dept_objs:
                dept_objs[existing_d.code] = existing_d

        for cfg in dept_configs:
            if cfg["code"] not in dept_objs:
                obj = Department(
                    id=str(uuid.uuid4()),
                    organization_id=organization_id,
                    name=cfg["name"],
                    code=cfg["code"],
                    department_type=cfg["type"],
                    floor=cfg["floor"],
                    total_capacity=cfg["cap"],
                    created_at=now,
                )
                session.add(obj)
                dept_objs[cfg["code"]] = obj

        await session.flush()

        # Deterministically prioritize linked portal demo patient (e.g. Rajesh Mehta / MRN-MEHTA-001)
        pat_res = await session.execute(
            select(Patient)
            .where(Patient.organization_id == organization_id)
            .order_by(Patient.user_id.isnot(None).desc(), asc(Patient.mrn))
            .limit(300)
        )
        patients = list(pat_res.scalars().all())
        preferred = next((p for p in patients if p.mrn == "MRN-MEHTA-001"), None)
        if preferred:
            patients.remove(preferred)
            patients.insert(0, preferred)

        demo_pat1 = patients[0] if len(patients) > 0 else None
        demo_pat2 = patients[1] if len(patients) > 1 else demo_pat1

        # 2. Idempotent Bed Top-Up per Department (never duplicates bed_number, keeps capacity exact)
        all_beds_res = await session.execute(
            select(HospitalBed).where(HospitalBed.organization_id == organization_id)
        )
        all_existing_beds = list(all_beds_res.scalars().all())
        beds_by_dept: Dict[str, list[HospitalBed]] = {}
        assigned_patients: Set[str] = set()
        for eb in all_existing_beds:
            beds_by_dept.setdefault(eb.department_id, []).append(eb)
            if eb.current_patient_id:
                assigned_patients.add(eb.current_patient_id)

        available_for_occupancy = [p for p in patients if p.id not in assigned_patients]
        pat_idx = 0
        beds_added = 0

        for cfg in dept_configs:
            d_obj = dept_objs[cfg["code"]]
            cap = cfg["cap"]
            existing_for_dept = beds_by_dept.get(d_obj.id, [])
            existing_nums = {b.bed_number for b in existing_for_dept}

            if cap == 0:
                d_obj.total_capacity = len(existing_for_dept)
                continue

            needed = max(0, cap - len(existing_for_dept))
            seq = 1
            created_here = 0
            while created_here < needed:
                bed_num = f"{cfg['code']}-{seq:02d}"
                seq += 1
                if bed_num in existing_nums:
                    continue
                existing_nums.add(bed_num)

                ordinal = len(existing_for_dept) + created_here + 1
                if ordinal <= int(cap * 0.70) and pat_idx < len(available_for_occupancy):
                    status = "OCCUPIED"
                    cur_pat_id = available_for_occupancy[pat_idx].id
                    assigned_patients.add(cur_pat_id)
                    pat_idx += 1
                elif ordinal <= int(cap * 0.85):
                    status = "AVAILABLE"
                    cur_pat_id = None
                elif ordinal <= int(cap * 0.95):
                    status = "DISCHARGED_CLEANING"
                    cur_pat_id = None
                else:
                    status = "RESERVED"
                    cur_pat_id = None

                bed_type = (
                    "ICU"
                    if "ICU" in cfg["code"] or cfg["code"] == "CICU"
                    else ("ED_BAY" if cfg["code"] == "ED" else "GENERAL")
                )
                session.add(
                    HospitalBed(
                        id=str(uuid.uuid4()),
                        organization_id=organization_id,
                        department_id=d_obj.id,
                        bed_number=bed_num,
                        bed_type=bed_type,
                        current_status=status,
                        current_patient_id=cur_pat_id,
                        notes="SYNTHETIC_DEMO: 300-bed baseline ward fixture",
                        updated_at=now - timedelta(minutes=ordinal * 5),
                    )
                )
                created_here += 1
                beds_added += 1

            d_obj.total_capacity = len(existing_for_dept) + created_here

        await session.flush()

        # Retrieve valid clinician in org
        doc_res = await session.execute(
            select(User).where(User.organization_id == organization_id, User.role == "DOCTOR").limit(2)
        )
        lead_doc = doc_res.scalars().first()
        if not lead_doc:
            u_res = await session.execute(select(User).where(User.organization_id == organization_id).limit(1))
            lead_doc = u_res.scalars().first()
        lead_doc_id = lead_doc.id if lead_doc else None

        # Ensure demo_pat1 has an encounter if clinician exists
        enc = None
        if demo_pat1 and lead_doc_id:
            enc_res = await session.execute(
                select(Encounter).where(
                    Encounter.patient_id == demo_pat1.id,
                    Encounter.organization_id == organization_id,
                ).limit(1)
            )
            enc = enc_res.scalars().first()
            if not enc:
                enc = Encounter(
                    id=str(uuid.uuid4()),
                    organization_id=organization_id,
                    patient_id=demo_pat1.id,
                    doctor_id=lead_doc_id,
                    encounter_type="INPATIENT",
                    status="COMPLETED",
                    chief_complaint="[SYNTHETIC_DEMO] Acute Cardiology Inpatient Admission",
                    started_at=now - timedelta(hours=6),
                )
                session.add(enc)
                await session.flush()

        # 3. Seed Root Bottleneck Dependency Scenario if missing
        existing_tasks = await session.execute(
            select(WorkflowTask).where(WorkflowTask.organization_id == organization_id).limit(1)
        )
        if not existing_tasks.scalars().first() and demo_pat1:
            task_a = WorkflowTask(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                patient_id=demo_pat1.id,
                workflow_type="DISCHARGE_PIPELINE",
                stage="MED_RECONCILIATION",
                title=f"Discharge Medication Reconciliation for {demo_pat1.first_name} {demo_pat1.last_name}",
                status="BLOCKED",
                blocking_reason="[SYNTHETIC_DEMO] Awaiting clarification from physician regarding discharge anticoagulant dosage",
                assigned_department_id=dept_objs["PHARM"].id,
                assigned_role="PHARMACIST",
                sla_minutes=45,
                created_at=now - timedelta(minutes=95),
            )
            task_b = WorkflowTask(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                patient_id=demo_pat1.id,
                workflow_type="DISCHARGE_PIPELINE",
                stage="BED_CLEANING",
                title="Housekeeping Turnover for Bed CARD-05",
                status="BLOCKED",
                blocking_reason="[SYNTHETIC_DEMO] Bed occupied by patient awaiting pharmacy clearance",
                assigned_department_id=dept_objs["CARD"].id,
                assigned_role="NURSE",
                sla_minutes=30,
                created_at=now - timedelta(minutes=60),
            )
            task_c = WorkflowTask(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                patient_id=demo_pat2.id if demo_pat2 else demo_pat1.id,
                workflow_type="ED_ADMISSION_FLOW",
                stage="BED_ALLOCATION",
                title="Emergency Bed Placement: Acute Coronary Syndrome",
                status="BLOCKED",
                blocking_reason="[SYNTHETIC_DEMO] No available cleaned bed in Cardiology Inpatient Ward",
                assigned_department_id=dept_objs["ED"].id,
                assigned_role="ADMIN",
                sla_minutes=60,
                created_at=now - timedelta(minutes=110),
            )
            session.add_all([task_a, task_b, task_c])
            await session.flush()

            session.add_all([
                WorkflowDependency(id=str(uuid.uuid4()), task_id=task_b.id, depends_on_task_id=task_a.id),
                WorkflowDependency(id=str(uuid.uuid4()), task_id=task_c.id, depends_on_task_id=task_b.id),
            ])

        # 4. Seed Safety Surveillance Alerts if missing
        existing_alerts = await session.execute(
            select(SafetySurveillanceAlert).where(SafetySurveillanceAlert.organization_id == organization_id).limit(1)
        )
        if not existing_alerts.scalars().first() and demo_pat1:
            alert1 = SafetySurveillanceAlert(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                patient_id=demo_pat1.id,
                alert_category="EARLY_DETERIORATION_NEWS2",
                risk_score=7.0,
                severity="CRITICAL",
                trigger_features={
                    "data_origin": "SYNTHETIC_DEMO",
                    "heart_rate": 118,
                    "systolic_bp": 88,
                    "respiratory_rate": 26,
                    "oxygen_saturation": 91,
                    "temperature_c": 38.9,
                    "clinical_rationale": "High NEWS2 score (7) indicating rapid decompensation and systemic inflammatory response",
                },
                status="ACTIVE",
                created_at=now - timedelta(minutes=22),
            )
            alert2 = SafetySurveillanceAlert(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                patient_id=demo_pat2.id if demo_pat2 else demo_pat1.id,
                alert_category="CRITICAL_LAB_UNREVIEWED",
                risk_score=9.5,
                severity="CRITICAL",
                trigger_features={
                    "data_origin": "SYNTHETIC_DEMO",
                    "test_name": "High-Sensitivity Cardiac Troponin I",
                    "value": "245.0 ng/L",
                    "reference_high": 14.0,
                    "elapsed_minutes": 38,
                    "sla_window": 15,
                    "clinical_rationale": "Markedly elevated Troponin I > 15x upper reference limit; unacknowledged for 38 minutes",
                },
                status="ESCALATED",
                created_at=now - timedelta(minutes=38),
            )
            session.add_all([alert1, alert2])

        # 5. Seed Surgical Cases if missing
        existing_surg = await session.execute(
            select(SurgicalCase).where(SurgicalCase.organization_id == organization_id).limit(1)
        )
        if not existing_surg.scalars().first() and demo_pat1 and lead_doc_id:
            surg1 = SurgicalCase(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                patient_id=demo_pat1.id,
                procedure_name="Emergency Percutaneous Coronary Intervention (PCI)",
                theatre_number="OT-1 (Cath Lab)",
                scheduled_start=now + timedelta(hours=1),
                scheduled_end=now + timedelta(hours=3),
                lead_surgeon_id=lead_doc_id,
                status="READY_FOR_THEATRE",
                consent_verified=True,
                preop_labs_verified=True,
                anesthesia_cleared=True,
                equipment_sterilized=True,
                postop_pacu_bed_reserved=True,
                created_at=now - timedelta(hours=2),
            )
            surg2 = SurgicalCase(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                patient_id=demo_pat2.id if demo_pat2 else demo_pat1.id,
                procedure_name="Elective Total Knee Arthroplasty",
                theatre_number="OT-3 (Orthopedic)",
                scheduled_start=now + timedelta(hours=2),
                scheduled_end=now + timedelta(hours=5),
                lead_surgeon_id=lead_doc_id,
                status="DELAYED",
                delay_reason="[SYNTHETIC_DEMO] Sterile orthopedic prosthetic implant trays undergoing emergency autoclave re-sterilization",
                consent_verified=True,
                preop_labs_verified=True,
                anesthesia_cleared=True,
                equipment_sterilized=False,
                postop_pacu_bed_reserved=True,
                created_at=now - timedelta(hours=3),
            )
            session.add_all([surg1, surg2])

        # 6. Seed Discharge Instructions, Pending Follow-Up, Costs, Revenue Integrity, & Ticket if missing
        if demo_pat1 and enc:
            existing_inst = await session.execute(
                select(PatientDischargeInstruction).where(
                    PatientDischargeInstruction.organization_id == organization_id,
                    PatientDischargeInstruction.patient_id == demo_pat1.id,
                ).limit(1)
            )
            if not existing_inst.scalars().first():
                session.add(
                    PatientDischargeInstruction(
                        id=str(uuid.uuid4()),
                        organization_id=organization_id,
                        patient_id=demo_pat1.id,
                        encounter_id=enc.id,
                        condition_summary_plain=(
                            "[SYNTHETIC_DEMO] You were treated for Acute Hypertensive Urgency. "
                            "Your blood pressure has stabilized and you are safe to return home with oral medication."
                        ),
                        warning_signs_json=[
                            "Severe headache that does not improve with rest",
                            "Blurred vision or dizziness upon standing",
                            "Chest tightness or pain radiating to left arm",
                            "Shortness of breath while lying flat",
                        ],
                        medication_schedule_json=[
                            {
                                "medication_name": "Amlodipine 5mg",
                                "dosage": "1 tablet once daily",
                                "timing": "Morning after breakfast",
                                "purpose": "Controls blood pressure and relaxes blood vessels",
                                "duration_days": 30,
                                "precautions": "Avoid grapefruit juice. Do not stop abruptly.",
                            },
                            {
                                "medication_name": "Aspirin 75mg Gastro-Resistant",
                                "dosage": "1 tablet once daily",
                                "timing": "After lunch with a full glass of water",
                                "purpose": "Prevents blood clots",
                                "duration_days": 30,
                                "precautions": "Take with food to prevent stomach irritation.",
                            },
                        ],
                        follow_up_instructions="Visit Cardiology Outpatient Clinic in 14 days for BP review and repeat lipid panel.",
                        emergency_contact_info="+91-80-4567-8911 (MediVora 24/7 Cardiology Hotline)",
                        patient_understood=False,
                        created_at=now - timedelta(hours=4),
                    )
                )

            existing_cost = await session.execute(
                select(TreatmentCostEstimate).where(
                    TreatmentCostEstimate.organization_id == organization_id,
                    TreatmentCostEstimate.patient_id == demo_pat1.id,
                ).limit(1)
            )
            if not existing_cost.scalars().first():
                session.add(
                    TreatmentCostEstimate(
                        id=str(uuid.uuid4()),
                        organization_id=organization_id,
                        patient_id=demo_pat1.id,
                        encounter_id=enc.id,
                        service_category="CARDIOLOGY_INPATIENT_PACKAGE",
                        estimated_total=42500.0,
                        insurance_covered_estimate=34000.0,
                        patient_estimated_share=8500.0,
                        actual_billed_amount=44200.0,
                        insurance_preauth_status="APPROVED",
                        cost_variance_notified=True,
                        dispute_status="NONE",
                        itemized_charges=[
                            {"item": "Cardiology Specialist Rounds (3 days)", "category": "CONSULTATION", "amount": 6000.0},
                            {"item": "Cardiac Care Monitoring Bed (3 days)", "category": "BED_CHARGE", "amount": 18000.0},
                            {"item": "Comprehensive Metabolic & Lipid Panel", "category": "LAB_INVESTIGATION", "amount": 4200.0},
                            {"item": "Echocardiography & ECG", "category": "DIAGNOSTICS", "amount": 7500.0},
                            {"item": "Inpatient Pharmacy Dispensed Medicines", "category": "PHARMACY", "amount": 8500.0},
                        ],
                        created_at=now - timedelta(days=1),
                    )
                )

            existing_rev = await session.execute(
                select(RevenueIntegrityCase).where(RevenueIntegrityCase.organization_id == organization_id).limit(1)
            )
            if not existing_rev.scalars().first():
                session.add(
                    RevenueIntegrityCase(
                        id=str(uuid.uuid4()),
                        organization_id=organization_id,
                        patient_id=demo_pat1.id,
                        encounter_id=enc.id,
                        insurance_provider="Apollo Munich / Star Health",
                        preauth_status="APPROVED",
                        documentation_status="COMPLETE",
                        estimated_amount=42500.0,
                        flagged_issues=[],
                        created_at=now - timedelta(days=1),
                    )
                )

            existing_ticket = await session.execute(
                select(PatientServiceTicket).where(
                    PatientServiceTicket.organization_id == organization_id,
                    PatientServiceTicket.patient_id == demo_pat1.id,
                ).limit(1)
            )
            if not existing_ticket.scalars().first():
                session.add(
                    PatientServiceTicket(
                        id=str(uuid.uuid4()),
                        organization_id=organization_id,
                        patient_id=demo_pat1.id,
                        category="COMMUNICATION",
                        priority="MEDIUM",
                        description="[SYNTHETIC_DEMO] Family requested doctor update on discharge timing. Nurse coordinated update within 30 minutes.",
                        status="RESOLVED",
                        sla_hours=12,
                        resolution_summary="Attending resident met with patient's spouse at bedside and explained discharge timeline.",
                        patient_satisfied=True,
                        created_at=now - timedelta(hours=6),
                        resolved_at=now - timedelta(hours=5),
                    )
                )

            existing_fup = await session.execute(
                select(PendingResultFollowUp).where(
                    PendingResultFollowUp.organization_id == organization_id,
                    PendingResultFollowUp.patient_id == demo_pat1.id,
                ).limit(1)
            )
            if not existing_fup.scalars().first() and lead_doc_id:
                lo_res = await session.execute(
                    select(LabOrder).where(
                        LabOrder.organization_id == organization_id,
                        LabOrder.patient_id == demo_pat1.id,
                    ).limit(1)
                )
                lo = lo_res.scalars().first()
                if not lo:
                    lo = LabOrder(
                        id=str(uuid.uuid4()),
                        organization_id=organization_id,
                        encounter_id=enc.id,
                        patient_id=demo_pat1.id,
                        ordered_by=lead_doc_id,
                        specimen_type="Venous Blood",
                        priority="URGENT",
                        status="COMPLETED",
                        order_date=now - timedelta(hours=8),
                    )
                    session.add(lo)
                    await session.flush()
                session.add(
                    PendingResultFollowUp(
                        id=str(uuid.uuid4()),
                        organization_id=organization_id,
                        patient_id=demo_pat1.id,
                        encounter_id=enc.id,
                        lab_order_id=lo.id,
                        test_name="Lipid Panel & HbA1c Follow-Up",
                        ordering_doctor_id=lead_doc_id,
                        status="RESULT_RECEIVED_UNREVIEWED",
                        urgency="URGENT",
                        patient_notified=False,
                        created_at=now - timedelta(hours=5),
                    )
                )

        if beds_added > 0:
            record_audit_log(
                session,
                organization_id=organization_id,
                user_id=actor_user_id,
                action="SYNTHETIC_DEMO_SEED",
                resource_type="departments_and_beds",
                resource_id=organization_id,
                details={"synthetic_label": "SYNTHETIC_DEMO", "beds_added": beds_added},
            )

        await session.commit()
        return {
            "departments": len(dept_objs),
            "beds_added": beds_added,
            "total_capacity": sum(d.total_capacity or 0 for d in dept_objs.values()),
        }
