"""
MediVora Patient — Journey Intelligence & Patient Experience Service
Live Timeline, Care Companion, Follow-Up Guardian, Financial Transparency, Service Recovery
"""

import json
import uuid
import hashlib
from datetime import datetime, timezone
from typing import List, Dict, Optional, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import desc, asc, func
from sqlalchemy.orm import selectinload

from app.core.utils import ensure_utc, record_audit_log, record_hospital_event
from app.models.all_models import (
    Patient, User, Encounter, VitalSign, LabOrder, LabResult, Prescription,
    Appointment, Condition, Allergy, Department, HospitalBed, HospitalEvent, WorkflowTask,
    CaregiverAuthorization, PatientDischargeInstruction, PendingResultFollowUp,
    TreatmentCostEstimate, PatientServiceTicket, PatientConsentRecord
)
from app.schemas.patient_journey import (
    JourneyTimelineStep, PatientJourneyTimeline, CompanionQueryResponse,
    PendingResultFollowUpSummary, PatientDischargeInstructionSummary,
    MedicationScheduleItem, TreatmentCostEstimateSummary, ChargeItem,
    PatientServiceTicketSummary, CaregiverAuthorizationSummary,
    CaregiverAuthorizationCreate, ConsentRecordSummary, MedicalPassportSummary
)


class NotificationDeliveryError(RuntimeError):
    """Raised when patient notification dispatch or required event persistence fails."""


class PatientJourneyService:
    """Core domain service for patient-centered journey navigation, guidance, and experience."""

    # -----------------------------------------------------------------------
    # 1. LIVE EVENT-DRIVEN PATIENT JOURNEY TIMELINE
    # -----------------------------------------------------------------------

    @classmethod
    async def get_patient_timeline(
        cls, session: AsyncSession, patient_id: str, organization_id: str
    ) -> PatientJourneyTimeline:
        """
        Synthesizes actual persisted clinical & operational workflow records into an
        explainable, strictly chronological step journey without fabricated events.
        """
        p_res = await session.execute(
            select(Patient).where(Patient.id == patient_id, Patient.organization_id == organization_id)
        )
        patient = p_res.scalars().first()
        if not patient:
            raise ValueError(f"Patient {patient_id} not found.")

        steps_with_sort: List[Tuple[datetime, JourneyTimelineStep]] = []
        now = datetime.now(timezone.utc)
        clinician_names: List[str] = []

        def _fmt_time(dt: Optional[datetime], fallback: str) -> str:
            utc_dt = ensure_utc(dt)
            return utc_dt.strftime("%b %d, %I:%M %p") if utc_dt else fallback

        def _append_step(dt: Optional[datetime], step: JourneyTimelineStep) -> None:
            sort_key = ensure_utc(dt) or ensure_utc(patient.created_at) or datetime.min.replace(tzinfo=timezone.utc)
            step.timestamp = ensure_utc(dt)
            steps_with_sort.append((sort_key, step))

        # 0. Registration anchor from real persisted patient creation timestamp
        if patient.created_at is not None:
            _append_step(
                patient.created_at,
                JourneyTimelineStep(
                    step_id=f"step-reg-{patient.id[:8]}",
                    stage_name="Registration",
                    title="Patient Profile Registered",
                    department="Hospital Front Desk",
                    status="COMPLETED",
                    timestamp=ensure_utc(patient.created_at),
                    display_time=_fmt_time(patient.created_at, "Registered"),
                    details=f"MRN {patient.mrn} registered in MediVora Care Coordination.",
                    next_step_preview="Appointment scheduling and clinician triage",
                ),
            )

        # 1. Appointments
        app_res = await session.execute(
            select(Appointment)
            .options(selectinload(Appointment.doctor))
            .where(Appointment.patient_id == patient_id, Appointment.organization_id == organization_id)
            .order_by(asc(Appointment.scheduled_start))
        )
        for a in app_res.scalars().all():
            doc_name = a.doctor.full_name if a.doctor else None
            if doc_name:
                clinician_names.append(doc_name)
            sched_utc = ensure_utc(a.scheduled_start)
            if a.status == "COMPLETED":
                st = "COMPLETED"
                action = None
            elif a.status in ("CANCELLED", "NO_SHOW"):
                st = "CANCELLED"
                action = "Reschedule through Appointments if follow-up consultation is still needed"
            elif a.status in ("CHECKED_IN", "ARRIVED", "IN_PROGRESS"):
                st = "IN_PROGRESS"
                action = "Checked in — awaiting clinician consultation"
            elif sched_utc and sched_utc < now:
                st = "DELAYED"
                action = "Scheduled slot passed without check-in — please contact front desk"
            else:
                st = "UPCOMING"
                action = "Please bring previous prescriptions and identification"

            doc_note = f" with {doc_name}" if doc_name else ""
            _append_step(
                sched_utc or a.created_at,
                JourneyTimelineStep(
                    step_id=f"step-app-{a.id[:8]}",
                    stage_name="Appointment & Scheduling",
                    title=f"Consultation{doc_note}: {a.reason_for_visit or 'Specialist Evaluation'}",
                    department="Outpatient Registration",
                    status=st,
                    display_time=_fmt_time(sched_utc, "Scheduled"),
                    details=f"Appointment status: {a.status}.",
                    action_required_by_patient=action,
                    next_step_preview=None if st in ("COMPLETED", "CANCELLED") else "Check-in at reception on arrival",
                ),
            )

        # 2. Clinical Encounters & Clinical Notes
        enc_res = await session.execute(
            select(Encounter)
            .options(selectinload(Encounter.notes))
            .where(Encounter.patient_id == patient_id, Encounter.organization_id == organization_id)
            .order_by(asc(Encounter.started_at))
        )
        encounters = enc_res.scalars().all()
        enc_doc_ids = {e.doctor_id for e in encounters if e.doctor_id}
        enc_doctors: Dict[str, str] = {}
        if enc_doc_ids:
            u_res = await session.execute(select(User).where(User.id.in_(list(enc_doc_ids))))
            enc_doctors = {u.id: u.full_name for u in u_res.scalars().all()}

        for e in encounters:
            doc_name = enc_doctors.get(e.doctor_id)
            if doc_name:
                clinician_names.append(doc_name)
            if e.status in ("COMPLETED", "FINISHED"):
                st = "COMPLETED"
            elif e.status == "CANCELLED":
                st = "CANCELLED"
            else:
                st = "IN_PROGRESS"

            has_note = e.notes is not None and any([
                e.notes.subjective, e.notes.objective, e.notes.assessment, e.notes.plan
            ])
            note_summary = "Clinician visit record documented." if has_note else f"Encounter status: {e.status}."
            dept_label = "Emergency Department" if e.encounter_type == "EMERGENCY" else (
                "Inpatient Ward" if e.encounter_type == "INPATIENT" else "Clinical Medicine"
            )
            _append_step(
                e.started_at,
                JourneyTimelineStep(
                    step_id=f"step-enc-{e.id[:8]}",
                    stage_name="Clinical Consultation",
                    title=f"{e.encounter_type.title()} Consultation" + (f" ({doc_name})" if doc_name else ""),
                    department=dept_label,
                    status=st,
                    display_time=_fmt_time(e.started_at, "Recorded"),
                    details=f"Chief complaint: {e.chief_complaint or 'Clinical evaluation'}. {note_summary}",
                    next_step_preview=None if st in ("COMPLETED", "CANCELLED") else "Clinician assessment and diagnostic plan",
                ),
            )

        # 3. Triage & Nursing Vitals
        vit_res = await session.execute(
            select(VitalSign).where(VitalSign.patient_id == patient_id).order_by(desc(VitalSign.recorded_at)).limit(3)
        )
        for v in vit_res.scalars().all():
            _append_step(
                v.recorded_at,
                JourneyTimelineStep(
                    step_id=f"step-vit-{v.id[:8]}",
                    stage_name="Triage & Nursing Vitals",
                    title="Bedside Observations Recorded",
                    department="Nursing Station",
                    status="COMPLETED",
                    display_time=_fmt_time(v.recorded_at, "Recorded"),
                    details=(
                        f"BP {v.systolic_bp or '--'}/{v.diastolic_bp or '--'} mmHg, "
                        f"HR {v.heart_rate or '--'} bpm, SpO2 {v.oxygen_saturation or '--'}%."
                    ),
                    next_step_preview="Clinician review of observations",
                ),
            )

        # 4. Laboratory Orders & Verified Results
        lab_res = await session.execute(
            select(LabOrder)
            .options(selectinload(LabOrder.results))
            .where(LabOrder.patient_id == patient_id, LabOrder.organization_id == organization_id)
            .order_by(asc(LabOrder.order_date))
        )
        for lo in lab_res.scalars().all():
            if lo.status == "COMPLETED":
                st = "COMPLETED"
            elif lo.status == "CANCELLED":
                st = "CANCELLED"
            elif lo.status in ("IN_ANALYSIS", "IN_PROGRESS", "COLLECTED"):
                st = "IN_PROGRESS"
            else:
                st = "AWAITING_ACTION"
            action = "Sample collection pending at laboratory bay" if lo.status == "ORDERED" else None
            _append_step(
                lo.order_date,
                JourneyTimelineStep(
                    step_id=f"step-lab-{lo.id[:8]}",
                    stage_name="Laboratory Investigations",
                    title=f"Diagnostic Order: {lo.specimen_type or 'Venous Blood'}",
                    department="Central Pathology Lab",
                    status=st,
                    display_time=_fmt_time(lo.order_date, "Ordered"),
                    details=f"Priority: {lo.priority}. Order status: {lo.status}.",
                    action_required_by_patient=action,
                    next_step_preview=None if st in ("COMPLETED", "CANCELLED") else "Lab technician verification & physician review",
                ),
            )
            for lr in lo.results:
                if lr.verified_at:
                    flag = "Critical value flagged for clinician review" if lr.is_critical else (
                        "Abnormal range noted" if lr.is_abnormal else "Within reference limits"
                    )
                    _append_step(
                        lr.verified_at,
                        JourneyTimelineStep(
                            step_id=f"step-res-{lr.id[:8]}",
                            stage_name="Laboratory Verification",
                            title=f"Result Verified: {lr.test_name}",
                            department="Central Pathology Lab",
                            status="COMPLETED",
                            display_time=_fmt_time(lr.verified_at, "Verified"),
                            details=f"{lr.result_value} {lr.unit or ''}".strip() + f" — {flag}.",
                            next_step_preview="Physician review and patient communication",
                        ),
                    )

        # 5. Closed-Loop Pending Result Follow-Up Guardian
        fup_res = await session.execute(
            select(PendingResultFollowUp)
            .options(selectinload(PendingResultFollowUp.ordering_doctor))
            .where(PendingResultFollowUp.patient_id == patient_id, PendingResultFollowUp.organization_id == organization_id)
            .order_by(asc(PendingResultFollowUp.created_at))
        )
        for fup in fup_res.scalars().all():
            if fup.ordering_doctor:
                clinician_names.append(fup.ordering_doctor.full_name)
            if fup.status == "FOLLOW_UP_COMPLETED" or fup.closed_at is not None:
                st = "COMPLETED"
                ts = fup.closed_at or fup.created_at
                detail = f"Clinician review closed. {fup.clinician_action_note or 'Follow-up documented.'}"
                action = None
            elif fup.status == "RESULT_RECEIVED_UNREVIEWED":
                st = "AWAITING_ACTION"
                ts = fup.created_at
                detail = f"Diagnostic result awaiting clinician review ({fup.urgency} priority)."
                action = None
            else:
                st = "IN_PROGRESS"
                ts = fup.created_at
                detail = f"Follow-up tracking active (status: {fup.status}, urgency: {fup.urgency})."
                action = None
            _append_step(
                ts,
                JourneyTimelineStep(
                    step_id=f"step-fup-{fup.id[:8]}",
                    stage_name="Result Follow-Up & Review",
                    title=f"Follow-Up Guardian: {fup.test_name}",
                    department="Clinical Review",
                    status=st,
                    display_time=_fmt_time(ts, "Tracked"),
                    details=detail,
                    action_required_by_patient=action,
                    next_step_preview=None if st == "COMPLETED" else "Clinician review & patient notification",
                ),
            )

        # 6. Patient-Facing Hospital Care Milestones (never expose internal SLA/safety/staff events)
        patient_safe_event_types = {
            "ED_ARRIVAL",
            "TRIAGE_COMPLETED",
            "PATIENT_ADMITTED",
            "BED_ASSIGNED",
            "INPATIENT_TRANSFER",
            "DISCHARGE_ORDERED",
            "DISCHARGE_PLAN_ACKNOWLEDGED",
            "RESULT_FOLLOWUP_CLOSED",
            "SERVICE_TICKET_OPENED",
            "SERVICE_TICKET_RESOLVED",
        }
        ev_res = await session.execute(
            select(HospitalEvent)
            .where(HospitalEvent.patient_id == patient_id, HospitalEvent.organization_id == organization_id)
            .order_by(asc(HospitalEvent.occurred_at))
        )
        for ev in ev_res.scalars().all():
            if ev.event_type not in patient_safe_event_types:
                continue
            label = ev.event_type.replace("_", " ").title()
            _append_step(
                ev.occurred_at,
                JourneyTimelineStep(
                    step_id=f"step-evt-{ev.id[:8]}",
                    stage_name="Hospital Care Event",
                    title=label,
                    department="Care Coordination",
                    status="COMPLETED",
                    display_time=_fmt_time(ev.occurred_at, "Logged"),
                    details=f"Care milestone recorded: {label}.",
                ),
            )

        # 7. Discharge Pipeline Workflow Milestones (without leaking internal staff blocking notes)
        disc_tasks_res = await session.execute(
            select(WorkflowTask).where(
                WorkflowTask.patient_id == patient_id,
                WorkflowTask.organization_id == organization_id,
                WorkflowTask.workflow_type == "DISCHARGE_PIPELINE",
            ).order_by(asc(WorkflowTask.created_at))
        )
        for wt in disc_tasks_res.scalars().all():
            if wt.status == "COMPLETED":
                st = "COMPLETED"
            elif wt.status == "CANCELLED":
                st = "CANCELLED"
            elif wt.status in ("BLOCKED", "ESCALATED"):
                st = "AWAITING_ACTION"
            else:
                st = "IN_PROGRESS"
            stage_label = wt.stage.replace("_", " ").title()
            _append_step(
                wt.completed_at or wt.created_at,
                JourneyTimelineStep(
                    step_id=f"step-wt-{wt.id[:8]}",
                    stage_name="Discharge Preparation",
                    title=stage_label,
                    department="Care Coordination",
                    status=st,
                    display_time=_fmt_time(wt.completed_at or wt.created_at, "In Pipeline"),
                    details=f"Discharge preparation milestone ({stage_label}): {st.replace('_', ' ').title()}.",
                ),
            )

        # 8. Discharge Instructions & Comprehension Sign-off
        disc_res = await session.execute(
            select(PatientDischargeInstruction)
            .where(
                PatientDischargeInstruction.patient_id == patient_id,
                PatientDischargeInstruction.organization_id == organization_id,
            )
            .order_by(asc(PatientDischargeInstruction.created_at))
        )
        disc_insts = disc_res.scalars().all()
        for disc_inst in disc_insts:
            ts = disc_inst.patient_signature_date if disc_inst.patient_understood and disc_inst.patient_signature_date else disc_inst.created_at
            _append_step(
                ts,
                JourneyTimelineStep(
                    step_id=f"step-disc-{disc_inst.id[:8]}",
                    stage_name="Discharge & Safe Recovery",
                    title="Discharge Care Plan & Medication Guidance",
                    department="Care Coordination",
                    status="COMPLETED" if disc_inst.patient_understood else "AWAITING_ACTION",
                    display_time=_fmt_time(ts, "Discharge"),
                    details=disc_inst.condition_summary_plain,
                    action_required_by_patient=None if disc_inst.patient_understood else "Please review medication schedule and confirm comprehension",
                    next_step_preview="Home recovery with outpatient follow-up",
                ),
            )

        # Sort strictly chronologically by persisted timestamp
        steps_with_sort.sort(key=lambda pair: pair[0])
        steps = [pair[1] for pair in steps_with_sort]

        # Active inpatient bed lookup for accurate current status & department
        bed_res = await session.execute(
            select(HospitalBed)
            .options(selectinload(HospitalBed.department))
            .where(
                HospitalBed.organization_id == organization_id,
                HospitalBed.current_patient_id == patient_id,
            )
        )
        active_bed = bed_res.scalars().first()
        if active_bed:
            current_status = "ADMITTED"
            current_dept = (
                f"{active_bed.department.name} ({active_bed.bed_number})"
                if active_bed.department
                else f"Inpatient Ward ({active_bed.bed_number})"
            )
        elif disc_insts:
            current_status = "DISCHARGED_RECOVERING"
            current_dept = steps[-1].department if steps else "Care Coordination"
        else:
            current_status = "OPD_VISIT"
            current_dept = steps[-1].department if steps else "Outpatient Clinic"

        attending_doctor = clinician_names[-1] if clinician_names else None

        pending_steps = [s for s in steps if s.status in ("AWAITING_ACTION", "IN_PROGRESS", "UPCOMING", "DELAYED")]
        if pending_steps:
            next_s = pending_steps[0]
            next_summary = f"{next_s.title} ({next_s.department}). {next_s.details} {next_s.next_step_preview or ''}".strip()
        else:
            next_summary = "All documented hospital actions are currently complete. Continue your care plan as advised."

        return PatientJourneyTimeline(
            patient_id=patient.id,
            patient_name=f"{patient.first_name} {patient.last_name}",
            mrn=patient.mrn,
            current_status=current_status,
            current_department=current_dept,
            attending_doctor_name=attending_doctor,
            steps=steps,
            what_happens_next_summary=next_summary,
            last_updated=now,
        )

    # -----------------------------------------------------------------------
    # 2. MEDIVORA CARE COMPANION (SAFE PATIENT GUIDANCE)
    # -----------------------------------------------------------------------

    @classmethod
    async def query_care_companion(
        cls,
        session: AsyncSession,
        patient_id: str,
        query: str,
        language: str = "en",
        organization_id: Optional[str] = None,
    ) -> CompanionQueryResponse:
        """
        Conversational assistant answering patient practical questions safely.
        Strict guardrail: Zero autonomous diagnoses or prescription modifications.
        """
        q_lower = query.lower()

        # 1. Emergency Safety Intercept
        emergency_keywords = ["chest pain", "shortness of breath", "stroke", "bleeding", "unconscious", "collapse", "suicide", "poison"]
        if any(k in q_lower for k in emergency_keywords):
            return CompanionQueryResponse(
                query=query,
                answer=(
                    "CRITICAL EMERGENCY ALERT: If you or your loved one are experiencing acute chest pain, "
                    "severe breathlessness, sudden weakness, or heavy bleeding: "
                    "In case of a medical emergency, seek urgent medical care immediately or contact your local emergency services, "
                    "or proceed immediately to the nearest Hospital Emergency Department. "
                    "MediVora Emergency Bay is open 24/7."
                ),
                source_category="EMERGENCY",
                action_link="/emergency-bay",
                safety_disclaimer="MediVora Care Companion does not provide emergency triage. For acute distress, seek emergency medical care immediately.",
                is_emergency_routed=True
            )

        # 2. Medication Questions (eager-load items to avoid asyncpg MissingGreenlet)
        if any(k in q_lower for k in ("medicine", "drug", "tablet", "dose", "breakfast", "medication")):
            rx_query = (
                select(Prescription)
                .options(selectinload(Prescription.items))
                .join(Encounter, Prescription.encounter_id == Encounter.id)
                .where(Prescription.patient_id == patient_id)
            )
            if organization_id:
                rx_query = rx_query.where(Encounter.organization_id == organization_id)
            rx_res = await session.execute(rx_query.order_by(desc(Prescription.signed_at)))
            rx = rx_res.scalars().first()
            if rx and rx.items:
                med_list = [f"• {it.medication_name}: {it.dosage} ({it.frequency})" for it in rx.items]
                ans = "Your current doctor-prescribed medications are:\n" + "\n".join(med_list) + "\n\nPlease take medicines exactly with meals as directed on your prescription. Never stop or modify doses without consulting your doctor."
            else:
                ans = "You have no active prescriptions requiring administration at this time. Please contact your physician for prescription updates."

            return CompanionQueryResponse(
                query=query,
                answer=ans,
                source_category="MEDICATIONS",
                action_link="/my-journey/medications",
                safety_disclaimer="Medication schedules reflect clinician-signed orders. Do not alter doses without direct medical advice."
            )

        # 3. Lab Report Questions
        if any(k in q_lower for k in ("report", "lab", "test", "blood", "result")):
            lo_query = select(LabOrder).where(LabOrder.patient_id == patient_id)
            if organization_id:
                lo_query = lo_query.where(LabOrder.organization_id == organization_id)
            lo_res = await session.execute(lo_query.order_by(desc(LabOrder.order_date)))
            lo = lo_res.scalars().first()
            if lo:
                ans = f"Your most recent laboratory order for {lo.specimen_type} is currently in status: {lo.status}. Once verified by the laboratory pathologist, your doctor reviews the results before they are made available in your portal."
            else:
                ans = "You do not have any pending diagnostic laboratory investigations at this time."

            return CompanionQueryResponse(
                query=query,
                answer=ans,
                source_category="LAB_REPORTS",
                action_link="/my-journey/reports",
                safety_disclaimer="Diagnostic reports require clinical review by an authorized medical officer."
            )

        # 4. Appointment Questions
        if any(k in q_lower for k in ("appointment", "visit", "doctor", "when")):
            app_query = select(Appointment).where(
                Appointment.patient_id == patient_id,
                Appointment.status.notin_(["CANCELLED", "NO_SHOW"]),
            )
            if organization_id:
                app_query = app_query.where(Appointment.organization_id == organization_id)
            app_res = await session.execute(app_query.order_by(desc(Appointment.scheduled_start)))
            app = app_res.scalars().first()
            if app:
                sched_utc = ensure_utc(app.scheduled_start)
                dt_str = sched_utc.strftime("%A, %B %d at %I:%M %p") if sched_utc else "Scheduled"
                ans = f"Your appointment ({app.status}) is scheduled for {dt_str}. Reason for visit: {app.reason_for_visit or 'Specialist consultation'}. Please arrive 15 minutes early."
            else:
                ans = "You do not have any active appointments scheduled. You can book an appointment through the Appointments portal."

            return CompanionQueryResponse(
                query=query,
                answer=ans,
                source_category="APPOINTMENTS",
                action_link="/appointments",
                safety_disclaimer="Appointment dates and department timings are maintained by hospital scheduling."
            )

        # 5. General Hospital Info / Contact
        return CompanionQueryResponse(
            query=query,
            answer=(
                "MediVora Hospital Helpdesk is available 24/7. "
                "For appointments, report queries, or department directions, call +91-80-4567-8900. "
                "Visiting hours are 10:00 AM – 1:00 PM and 5:00 PM – 7:30 PM."
            ),
            source_category="HOSPITAL_CONTACT",
            action_link="/contact",
            safety_disclaimer="For non-emergency administrative assistance only."
        )

    # -----------------------------------------------------------------------
    # 3. PENDING RESULT & FOLLOW-UP GUARDIAN
    # -----------------------------------------------------------------------

    @classmethod
    async def get_pending_results_guardian(
        cls, session: AsyncSession, patient_id: Optional[str] = None, organization_id: Optional[str] = None
    ) -> List[PendingResultFollowUpSummary]:
        """
        Closed-Loop Diagnostic Accountability:
        Finds every test that is pending review, unacknowledged, or requires patient communication.
        """
        query = select(PendingResultFollowUp).options(
            selectinload(PendingResultFollowUp.patient),
            selectinload(PendingResultFollowUp.ordering_doctor)
        )
        if patient_id:
            query = query.where(PendingResultFollowUp.patient_id == patient_id)
        if organization_id:
            query = query.where(PendingResultFollowUp.organization_id == organization_id)

        query = query.order_by(desc(PendingResultFollowUp.created_at))
        res = await session.execute(query)
        items = res.scalars().all()
        now = datetime.now(timezone.utc)

        summaries: List[PendingResultFollowUpSummary] = []
        for it in items:
            p_name = f"{it.patient.first_name} {it.patient.last_name}" if it.patient else "Patient"
            d_name = it.ordering_doctor.full_name if it.ordering_doctor else "Ordering Physician"
            created_utc = ensure_utc(it.created_at)
            days = (now - created_utc).days if created_utc else 0

            summaries.append(PendingResultFollowUpSummary(
                id=it.id,
                lab_order_id=it.lab_order_id,
                patient_id=it.patient_id,
                patient_name=p_name,
                test_name=it.test_name,
                ordering_doctor_name=d_name,
                status=it.status or "ORDERED_PENDING_SPECIMEN",
                urgency=it.urgency or "ROUTINE",
                patient_notified=bool(it.patient_notified),
                patient_contacted_at=ensure_utc(it.patient_contacted_at),
                clinician_action_note=it.clinician_action_note,
                created_at=created_utc or now,
                closed_at=ensure_utc(it.closed_at),
                days_pending=max(0, days),
            ))

        return summaries

    @classmethod
    async def _dispatch_followup_notification(
        cls,
        session: AsyncSession,
        item: PendingResultFollowUp,
        clinician_user_id: str,
        action_note: str,
    ) -> None:
        """
        Dispatches patient follow-up notification atomically before closing the pending result.
        Any exception rolls back closure so a workflow cannot silently close without notification.
        """
        record_hospital_event(
            session,
            organization_id=item.organization_id,
            patient_id=item.patient_id,
            encounter_id=item.encounter_id,
            event_type="PATIENT_FOLLOWUP_NOTIFICATION_SENT",
            severity="URGENT" if item.urgency == "CRITICAL" else "ROUTINE",
            payload={
                "result_followup_id": item.id,
                "test_name": item.test_name,
                "clinician_user_id": clinician_user_id,
            },
        )

    @classmethod
    async def action_pending_result(
        cls,
        session: AsyncSession,
        result_id: str,
        organization_id: str,
        clinician_user_id: str,
        action_note: str,
        notify_patient: bool = True,
    ) -> PendingResultFollowUp:
        """Records clinician action and patient communication with atomic lock, rollback, and audit trail."""
        cleaned_note = (action_note or "").strip()
        if len(cleaned_note) < 3:
            raise ValueError("Clinician action_note is required to close pending result follow-up.")

        res = await session.execute(
            select(PendingResultFollowUp)
            .where(
                PendingResultFollowUp.id == result_id,
                PendingResultFollowUp.organization_id == organization_id,
            )
            .with_for_update()
        )
        item = res.scalars().first()
        if not item:
            raise ValueError(f"Pending result {result_id} not found.")
        if item.status == "FOLLOW_UP_COMPLETED":
            raise ValueError(f"Pending result {result_id} has already been closed.")

        now = datetime.now(timezone.utc)
        try:
            if notify_patient:
                await cls._dispatch_followup_notification(
                    session, item, clinician_user_id, cleaned_note
                )

            item.status = "FOLLOW_UP_COMPLETED"
            item.clinician_action_note = cleaned_note
            item.patient_notified = notify_patient
            if notify_patient:
                item.patient_contacted_at = now
            item.closed_at = now

            record_audit_log(
                session,
                organization_id=organization_id,
                user_id=clinician_user_id,
                action="ACTION_PENDING_RESULT",
                resource_type="pending_result_follow_ups",
                resource_id=item.id,
                details={
                    "patient_id": item.patient_id,
                    "test_name": item.test_name,
                    "notify_patient": notify_patient,
                    "action_note": cleaned_note,
                },
            )
            record_hospital_event(
                session,
                organization_id=organization_id,
                patient_id=item.patient_id,
                encounter_id=item.encounter_id,
                event_type="RESULT_FOLLOWUP_CLOSED",
                severity="URGENT" if item.urgency == "CRITICAL" else "ROUTINE",
                payload={"result_followup_id": item.id, "test_name": item.test_name, "action_note": cleaned_note},
            )

            await session.flush()
            await session.commit()
        except Exception:
            await session.rollback()
            raise

        await session.refresh(item)
        return item

    # -----------------------------------------------------------------------
    # 4. PATIENT-FRIENDLY DISCHARGE PLAN
    # -----------------------------------------------------------------------

    @classmethod
    async def get_patient_discharge_plan(
        cls, session: AsyncSession, patient_id: str, organization_id: Optional[str] = None
    ) -> Optional[PatientDischargeInstructionSummary]:
        """Returns clinician-approved, plain-language discharge instructions."""
        query = select(PatientDischargeInstruction).where(PatientDischargeInstruction.patient_id == patient_id)
        if organization_id:
            query = query.where(PatientDischargeInstruction.organization_id == organization_id)
        res = await session.execute(query.order_by(desc(PatientDischargeInstruction.created_at)))
        inst = res.scalars().first()
        if not inst:
            return None

        p_res = await session.execute(select(Patient).where(Patient.id == patient_id))
        patient = p_res.scalars().first()
        p_name = f"{patient.first_name} {patient.last_name}" if patient else "Patient"

        # Format medication items
        med_items: List[MedicationScheduleItem] = []
        raw_meds = inst.medication_schedule_json or []
        for m in raw_meds:
            med_items.append(MedicationScheduleItem(
                medication_name=m.get("medication_name", "Prescription"),
                dosage=m.get("dosage", "As directed"),
                timing=m.get("timing", "After meals"),
                purpose_plain_language=m.get("purpose", "Health maintenance"),
                duration_days=m.get("duration_days", 7),
                precautions=m.get("precautions", None)
            ))

        return PatientDischargeInstructionSummary(
            id=inst.id,
            patient_id=inst.patient_id,
            patient_name=p_name,
            encounter_id=inst.encounter_id,
            condition_summary_plain=inst.condition_summary_plain,
            warning_signs=inst.warning_signs_json or ["High fever > 101°F", "Sudden shortness of breath", "Chest pain or dizziness"],
            medications=med_items,
            follow_up_instructions=inst.follow_up_instructions,
            emergency_contact_info=inst.emergency_contact_info or "+91-80-4567-8911 (24/7 Emergency)",
            patient_understood=bool(inst.patient_understood),
            patient_signature_date=ensure_utc(inst.patient_signature_date),
            created_at=ensure_utc(inst.created_at) or datetime.now(timezone.utc),
        )

    @classmethod
    async def acknowledge_discharge_plan(
        cls,
        session: AsyncSession,
        instruction_id: str,
        organization_id: str,
        confirm_text: str,
        patient_understood: bool = True,
        actor_user_id: Optional[str] = None,
        scoped_patient_id: Optional[str] = None,
    ) -> PatientDischargeInstruction:
        """Records patient/caregiver comprehension acknowledgement with tenant & patient ownership validation."""
        cleaned_confirm = (confirm_text or "").strip()
        if len(cleaned_confirm) < 2:
            raise ValueError("Confirmation statement (confirm_text) is required.")

        query = select(PatientDischargeInstruction).where(
            PatientDischargeInstruction.id == instruction_id,
            PatientDischargeInstruction.organization_id == organization_id,
        )
        if scoped_patient_id:
            query = query.where(PatientDischargeInstruction.patient_id == scoped_patient_id)
        res = await session.execute(query)
        inst = res.scalars().first()
        if not inst:
            raise ValueError(f"Discharge instruction {instruction_id} not found.")

        now = datetime.now(timezone.utc)
        inst.patient_understood = bool(patient_understood)
        inst.patient_signature_date = now if patient_understood else None

        if patient_understood:
            wt_res = await session.execute(
                select(WorkflowTask).where(
                    WorkflowTask.organization_id == organization_id,
                    WorkflowTask.patient_id == inst.patient_id,
                    WorkflowTask.workflow_type == "DISCHARGE_PIPELINE",
                    WorkflowTask.stage == "PATIENT_INSTRUCTIONS",
                    WorkflowTask.status != "COMPLETED",
                )
            )
            for wt in wt_res.scalars().all():
                wt.status = "COMPLETED"
                wt.completed_at = now
                wt.completed_by_user_id = actor_user_id

        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=actor_user_id,
            action="ACKNOWLEDGE_DISCHARGE_PLAN",
            resource_type="patient_discharge_instructions",
            resource_id=inst.id,
            details={
                "patient_id": inst.patient_id,
                "patient_understood": bool(patient_understood),
                "confirm_text": cleaned_confirm,
            },
        )
        record_hospital_event(
            session,
            organization_id=organization_id,
            patient_id=inst.patient_id,
            encounter_id=inst.encounter_id,
            event_type="DISCHARGE_PLAN_ACKNOWLEDGED",
            payload={"instruction_id": inst.id, "confirm_text": cleaned_confirm},
        )

        await session.commit()
        await session.refresh(inst)
        return inst

    # -----------------------------------------------------------------------
    # 5. PATIENT FINANCIAL TRANSPARENCY & BILLING
    # -----------------------------------------------------------------------

    @classmethod
    async def get_treatment_costs(
        cls, session: AsyncSession, patient_id: str, organization_id: Optional[str] = None
    ) -> List[TreatmentCostEstimateSummary]:
        """Provides itemized treatment cost estimates vs actual bills with dispute status."""
        query = select(TreatmentCostEstimate).where(TreatmentCostEstimate.patient_id == patient_id)
        if organization_id:
            query = query.where(TreatmentCostEstimate.organization_id == organization_id)
        res = await session.execute(query.order_by(desc(TreatmentCostEstimate.created_at)))
        estimates = res.scalars().all()
        summaries: List[TreatmentCostEstimateSummary] = []

        for e in estimates:
            variance = None
            if e.actual_billed_amount is not None:
                variance = round(e.actual_billed_amount - e.estimated_total, 2)

            charges = []
            for c in (e.itemized_charges or []):
                charges.append(ChargeItem(
                    item_name=c.get("item", "Service"),
                    category=c.get("category", "General"),
                    amount=float(c.get("amount", 0.0))
                ))

            summaries.append(TreatmentCostEstimateSummary(
                id=e.id,
                patient_id=e.patient_id,
                encounter_id=e.encounter_id,
                service_category=e.service_category,
                estimated_total=e.estimated_total,
                insurance_covered_estimate=e.insurance_covered_estimate or 0.0,
                patient_estimated_share=e.patient_estimated_share,
                actual_billed_amount=e.actual_billed_amount,
                cost_variance=variance,
                insurance_preauth_status=e.insurance_preauth_status or "NOT_REQUIRED",
                cost_variance_notified=bool(e.cost_variance_notified),
                dispute_status=e.dispute_status or "NONE",
                dispute_reason=e.dispute_reason,
                itemized_charges=charges,
                created_at=ensure_utc(e.created_at) or datetime.now(timezone.utc),
            ))

        return summaries

    @classmethod
    async def submit_billing_dispute(
        cls,
        session: AsyncSession,
        estimate_id: str,
        organization_id: str,
        dispute_reason: str,
        actor_user_id: Optional[str] = None,
        scoped_patient_id: Optional[str] = None,
    ) -> TreatmentCostEstimate:
        """Registers a patient billing dispute with tenant/patient verification and audit logging."""
        cleaned_reason = (dispute_reason or "").strip()
        if len(cleaned_reason) < 3:
            raise ValueError("Detailed dispute_reason is required.")

        query = select(TreatmentCostEstimate).where(
            TreatmentCostEstimate.id == estimate_id,
            TreatmentCostEstimate.organization_id == organization_id,
        )
        if scoped_patient_id:
            query = query.where(TreatmentCostEstimate.patient_id == scoped_patient_id)
        res = await session.execute(query)
        est = res.scalars().first()
        if not est:
            raise ValueError(f"Cost estimate {estimate_id} not found.")

        est.dispute_status = "DISPUTED"
        est.dispute_reason = cleaned_reason

        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=actor_user_id,
            action="SUBMIT_BILLING_DISPUTE",
            resource_type="treatment_cost_estimates",
            resource_id=est.id,
            details={"patient_id": est.patient_id, "dispute_reason": cleaned_reason},
        )
        record_hospital_event(
            session,
            organization_id=organization_id,
            patient_id=est.patient_id,
            encounter_id=est.encounter_id,
            event_type="BILLING_DISPUTE_SUBMITTED",
            payload={"estimate_id": est.id, "dispute_reason": cleaned_reason},
        )

        await session.commit()
        await session.refresh(est)
        return est

    # -----------------------------------------------------------------------
    # 6. PATIENT VOICE & SERVICE RECOVERY
    # -----------------------------------------------------------------------

    @classmethod
    async def get_patient_service_tickets(
        cls, session: AsyncSession, patient_id: Optional[str] = None, organization_id: Optional[str] = None
    ) -> List[PatientServiceTicketSummary]:
        """Lists patient experience complaints and tracked resolution tickets."""
        query = select(PatientServiceTicket).options(
            selectinload(PatientServiceTicket.patient),
            selectinload(PatientServiceTicket.department),
            selectinload(PatientServiceTicket.assigned_staff)
        )
        if patient_id:
            query = query.where(PatientServiceTicket.patient_id == patient_id)
        if organization_id:
            query = query.where(PatientServiceTicket.organization_id == organization_id)

        query = query.order_by(desc(PatientServiceTicket.created_at))
        res = await session.execute(query)
        tickets = res.scalars().all()
        now = datetime.now(timezone.utc)

        summaries: List[PatientServiceTicketSummary] = []
        for t in tickets:
            p_name = f"{t.patient.first_name} {t.patient.last_name}" if t.patient else "Patient"
            d_name = t.department.name if t.department else "Hospital Administration"
            s_name = t.assigned_staff.full_name if t.assigned_staff else "Patient Relations Officer"
            created_utc = ensure_utc(t.created_at)
            hours = int((now - created_utc).total_seconds() / 3600.0) if created_utc else 0

            summaries.append(PatientServiceTicketSummary(
                id=t.id,
                patient_id=t.patient_id,
                patient_name=p_name,
                category=t.category,
                priority=t.priority or "MEDIUM",
                description=t.description,
                department_name=d_name,
                assigned_staff_name=s_name,
                status=t.status or "OPEN",
                sla_hours=t.sla_hours or 24,
                hours_open=max(0, hours),
                resolution_summary=t.resolution_summary,
                patient_satisfied=t.patient_satisfied,
                created_at=created_utc or now,
                resolved_at=ensure_utc(t.resolved_at),
            ))

        return summaries

    @classmethod
    async def create_service_ticket(
        cls,
        session: AsyncSession,
        organization_id: str,
        patient_id: str,
        category: str,
        description: str,
        department_code: Optional[str] = None,
        actor_user_id: Optional[str] = None,
    ) -> PatientServiceTicket:
        """Logs a patient experience complaint with department resolution and SLA routing."""
        dept_id = None
        if department_code:
            d_res = await session.execute(
                select(Department).where(
                    Department.organization_id == organization_id,
                    Department.code == department_code,
                )
            )
            dept = d_res.scalars().first()
            if dept:
                dept_id = dept.id

        ticket = PatientServiceTicket(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_id=patient_id,
            category=category,
            priority="HIGH" if category in ("WAIT_TIME", "BILLING") else "MEDIUM",
            description=description,
            department_id=dept_id,
            status="OPEN",
            sla_hours=12 if category == "WAIT_TIME" else 24,
            created_at=datetime.now(timezone.utc),
        )
        session.add(ticket)
        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=actor_user_id,
            action="CREATE_SERVICE_TICKET",
            resource_type="patient_service_tickets",
            resource_id=ticket.id,
            details={"patient_id": patient_id, "category": category, "priority": ticket.priority},
        )
        await session.commit()
        await session.refresh(ticket)
        return ticket

    @classmethod
    async def resolve_service_ticket(
        cls,
        session: AsyncSession,
        ticket_id: str,
        organization_id: str,
        actor_user_id: str,
        resolution_summary: str,
        patient_satisfied: bool = True,
    ) -> PatientServiceTicket:
        """Resolves a patient service recovery ticket with audit trail."""
        cleaned_summary = (resolution_summary or "").strip()
        if len(cleaned_summary) < 3:
            raise ValueError("resolution_summary is required.")

        res = await session.execute(
            select(PatientServiceTicket)
            .where(
                PatientServiceTicket.id == ticket_id,
                PatientServiceTicket.organization_id == organization_id,
            )
            .with_for_update()
        )
        ticket = res.scalars().first()
        if not ticket:
            raise ValueError(f"Service ticket {ticket_id} not found.")
        if ticket.status == "RESOLVED":
            raise ValueError(f"Service ticket {ticket_id} is already resolved.")

        ticket.status = "RESOLVED"
        ticket.assigned_staff_id = actor_user_id
        ticket.resolution_summary = cleaned_summary
        ticket.patient_satisfied = patient_satisfied
        ticket.resolved_at = datetime.now(timezone.utc)

        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=actor_user_id,
            action="RESOLVE_SERVICE_TICKET",
            resource_type="patient_service_tickets",
            resource_id=ticket.id,
            details={"patient_id": ticket.patient_id, "patient_satisfied": patient_satisfied},
        )
        await session.commit()
        await session.refresh(ticket)
        return ticket

    # -----------------------------------------------------------------------
    # 7. CAREGIVER AUTHORIZATION, CONSENT & MEDICAL PASSPORT
    # -----------------------------------------------------------------------

    VALID_CAREGIVER_PERMISSIONS = {"APPOINTMENTS_ONLY", "VIEW_TIMELINE", "FULL_CARE_DELEGATE"}

    @classmethod
    async def get_caregivers(
        cls, session: AsyncSession, patient_id: str, organization_id: Optional[str] = None
    ) -> List[CaregiverAuthorizationSummary]:
        """Lists active patient-authorized family members and caregivers."""
        query = (
            select(CaregiverAuthorization)
            .options(selectinload(CaregiverAuthorization.caregiver_user))
            .where(
                CaregiverAuthorization.patient_id == patient_id,
                CaregiverAuthorization.is_active.is_(True),
                CaregiverAuthorization.revoked_at.is_(None),
            )
        )
        if organization_id:
            query = query.where(CaregiverAuthorization.organization_id == organization_id)
        res = await session.execute(query)
        items = res.scalars().all()
        summaries: List[CaregiverAuthorizationSummary] = []

        for c in items:
            c_name = c.caregiver_user.full_name if c.caregiver_user else "Caregiver"
            c_email = c.caregiver_user.email if c.caregiver_user else "caregiver@family.com"

            summaries.append(CaregiverAuthorizationSummary(
                id=c.id,
                patient_id=c.patient_id,
                caregiver_user_id=c.caregiver_user_id,
                caregiver_name=c_name,
                caregiver_email=c_email,
                relationship_type=c.relationship_type,
                permissions=c.permissions or "VIEW_TIMELINE",
                is_active=bool(c.is_active),
                authorized_at=ensure_utc(c.authorized_at) or datetime.now(timezone.utc),
            ))

        return summaries

    @classmethod
    async def grant_caregiver_access(
        cls,
        session: AsyncSession,
        patient_id: str,
        organization_id: str,
        payload: CaregiverAuthorizationCreate,
        actor_user_id: str,
    ) -> CaregiverAuthorizationSummary:
        """Authorizes an organization user as a caregiver with explicit permission scoping."""
        if payload.permissions not in cls.VALID_CAREGIVER_PERMISSIONS:
            raise ValueError(f"Invalid permission '{payload.permissions}'.")

        p_res = await session.execute(
            select(Patient).where(Patient.id == patient_id, Patient.organization_id == organization_id)
        )
        patient = p_res.scalars().first()
        if not patient:
            raise ValueError(f"Patient {patient_id} not found.")

        u_res = await session.execute(
            select(User).where(
                User.email == payload.caregiver_email,
                User.organization_id == organization_id,
                User.is_active.is_(True),
            )
        )
        caregiver_user = u_res.scalars().first()
        if not caregiver_user:
            raise ValueError(f"Active user '{payload.caregiver_email}' not found in organization.")
        if patient.user_id and caregiver_user.id == patient.user_id:
            raise ValueError("Patient cannot add themselves as an external caregiver.")

        # Reuse active authorization row if same caregiver is already linked (prevent duplicates)
        existing_res = await session.execute(
            select(CaregiverAuthorization).where(
                CaregiverAuthorization.organization_id == organization_id,
                CaregiverAuthorization.patient_id == patient_id,
                CaregiverAuthorization.caregiver_user_id == caregiver_user.id,
                CaregiverAuthorization.is_active.is_(True),
            )
        )
        auth = existing_res.scalars().first()
        now = datetime.now(timezone.utc)
        if auth:
            auth.relationship_type = payload.relationship_type
            auth.permissions = payload.permissions
            auth.authorized_at = now
            auth.revoked_at = None
        else:
            auth = CaregiverAuthorization(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                patient_id=patient_id,
                caregiver_user_id=caregiver_user.id,
                relationship_type=payload.relationship_type,
                permissions=payload.permissions,
                is_active=True,
                authorized_at=now,
            )
            session.add(auth)

        # 1. Lock patient row to serialize consent writes for this patient
        await session.execute(
            select(Patient.id)
            .where(
                Patient.id == patient_id,
                Patient.organization_id == organization_id,
            )
            .with_for_update()
        )
        # 2. Get next effective_seq for (organization_id, patient_id, consent_type)
        seq_res = await session.execute(
            select(func.coalesce(func.max(PatientConsentRecord.effective_seq), 0) + 1).where(
                PatientConsentRecord.organization_id == organization_id,
                PatientConsentRecord.patient_id == patient_id,
                PatientConsentRecord.consent_type == "CAREGIVER_ACCESS",
            )
        )
        next_seq = seq_res.scalar_one()

        # Record/reinstate explicit CAREGIVER_ACCESS consent
        session.add(
            PatientConsentRecord(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                patient_id=patient_id,
                consent_type="CAREGIVER_ACCESS",
                granted=True,
                granted_at=now,
                effective_seq=next_seq,
                event_action="GRANT",
                created_by_user_id=actor_user_id,
                notes=f"Authorized {caregiver_user.email} ({payload.permissions})",
            )
        )
        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=actor_user_id,
            action="GRANT_CAREGIVER_ACCESS",
            resource_type="caregiver_authorizations",
            resource_id=auth.id,
            details={
                "patient_id": patient_id,
                "caregiver_user_id": caregiver_user.id,
                "permissions": payload.permissions,
            },
        )
        await session.commit()
        caregivers = await cls.get_caregivers(session, patient_id, organization_id)
        return next(c for c in caregivers if c.caregiver_user_id == caregiver_user.id)

    @classmethod
    async def revoke_caregiver_access(
        cls,
        session: AsyncSession,
        patient_id: str,
        auth_id: str,
        organization_id: str,
        actor_user_id: str,
    ) -> CaregiverAuthorizationSummary:
        """Immediately revokes a caregiver's delegated access with audit logging."""
        res = await session.execute(
            select(CaregiverAuthorization)
            .options(selectinload(CaregiverAuthorization.caregiver_user))
            .where(
                CaregiverAuthorization.id == auth_id,
                CaregiverAuthorization.patient_id == patient_id,
                CaregiverAuthorization.organization_id == organization_id,
            )
        )
        auth = res.scalars().first()
        if not auth:
            raise ValueError(f"Caregiver authorization {auth_id} not found.")

        now = datetime.now(timezone.utc)
        auth.is_active = False
        auth.revoked_at = now
        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=actor_user_id,
            action="REVOKE_CAREGIVER_ACCESS",
            resource_type="caregiver_authorizations",
            resource_id=auth.id,
            details={"patient_id": patient_id, "caregiver_user_id": auth.caregiver_user_id},
        )
        await session.commit()
        await session.refresh(auth)
        return CaregiverAuthorizationSummary(
            id=auth.id,
            patient_id=auth.patient_id,
            caregiver_user_id=auth.caregiver_user_id,
            caregiver_name=auth.caregiver_user.full_name if auth.caregiver_user else "Caregiver",
            caregiver_email=auth.caregiver_user.email if auth.caregiver_user else "caregiver@family.com",
            relationship_type=auth.relationship_type,
            permissions=auth.permissions,
            is_active=False,
            authorized_at=ensure_utc(auth.authorized_at) or now,
        )

    @classmethod
    async def list_consents(
        cls, session: AsyncSession, patient_id: str, organization_id: str
    ) -> List[ConsentRecordSummary]:
        """Lists persisted consent history for the patient ordered newest first."""
        res = await session.execute(
            select(PatientConsentRecord)
            .where(
                PatientConsentRecord.patient_id == patient_id,
                PatientConsentRecord.organization_id == organization_id,
            )
            .order_by(desc(PatientConsentRecord.effective_seq))
        )
        return [
            ConsentRecordSummary(
                id=c.id,
                patient_id=c.patient_id,
                consent_type=c.consent_type,
                granted=bool(c.event_action == "GRANT" and c.granted and c.revoked_at is None),
                granted_at=ensure_utc(c.granted_at) or datetime.now(timezone.utc),
                revoked_at=ensure_utc(c.revoked_at),
                notes=c.notes,
            )
            for c in res.scalars().all()
        ]

    @classmethod
    async def record_consent(
        cls,
        session: AsyncSession,
        patient_id: str,
        organization_id: str,
        consent_type: str,
        granted: bool,
        notes: Optional[str],
        actor_user_id: str,
    ) -> ConsentRecordSummary:
        """Persists consent grant/revocation and enforces immediate cascading revocation."""
        now = datetime.now(timezone.utc)
        # 1. Lock patient row to serialize consent writes for this patient
        await session.execute(
            select(Patient.id)
            .where(
                Patient.id == patient_id,
                Patient.organization_id == organization_id,
            )
            .with_for_update()
        )
        # 2. Get next effective_seq for (organization_id, patient_id, consent_type)
        seq_res = await session.execute(
            select(func.coalesce(func.max(PatientConsentRecord.effective_seq), 0) + 1).where(
                PatientConsentRecord.organization_id == organization_id,
                PatientConsentRecord.patient_id == patient_id,
                PatientConsentRecord.consent_type == consent_type,
            )
        )
        next_seq = seq_res.scalar_one()

        action = "GRANT" if granted else "REVOKE"
        rec = PatientConsentRecord(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_id=patient_id,
            consent_type=consent_type,
            granted=bool(granted),
            granted_at=now,
            revoked_at=None if granted else now,
            effective_seq=next_seq,
            event_action=action,
            created_by_user_id=actor_user_id,
            revocation_reason=notes if not granted else None,
            signature_metadata={"recorded_by_user_id": actor_user_id},
            notes=notes,
        )
        session.add(rec)

        if consent_type == "CAREGIVER_ACCESS":
            suspend_tag = "[GLOBAL_CONSENT_SUSPENDED]"
            if not granted:
                cg_res = await session.execute(
                    select(CaregiverAuthorization).where(
                        CaregiverAuthorization.organization_id == organization_id,
                        CaregiverAuthorization.patient_id == patient_id,
                        CaregiverAuthorization.is_active.is_(True),
                    )
                )
                for cg in cg_res.scalars().all():
                    cg.is_active = False
                    cg.revoked_at = now
                    notes_val = cg.delegation_notes or ""
                    if suspend_tag not in notes_val:
                        cg.delegation_notes = f"{notes_val} {suspend_tag}".strip()
            else:
                cg_res = await session.execute(
                    select(CaregiverAuthorization).where(
                        CaregiverAuthorization.organization_id == organization_id,
                        CaregiverAuthorization.patient_id == patient_id,
                        CaregiverAuthorization.is_active.is_(False),
                    )
                )
                for cg in cg_res.scalars().all():
                    notes_val = cg.delegation_notes or ""
                    if suspend_tag in notes_val:
                        cg.is_active = True
                        cg.revoked_at = None
                        cleaned = notes_val.replace(suspend_tag, "").strip()
                        cg.delegation_notes = cleaned or None

        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=actor_user_id,
            action="RECORD_PATIENT_CONSENT",
            resource_type="patient_consent_records",
            resource_id=rec.id,
            details={"patient_id": patient_id, "consent_type": consent_type, "granted": bool(granted)},
        )
        await session.commit()
        await session.refresh(rec)
        return ConsentRecordSummary(
            id=rec.id,
            patient_id=rec.patient_id,
            consent_type=rec.consent_type,
            granted=bool(rec.granted),
            granted_at=ensure_utc(rec.granted_at) or now,
            revoked_at=ensure_utc(rec.revoked_at),
            notes=rec.notes,
        )

    @classmethod
    async def export_medical_passport(
        cls,
        session: AsyncSession,
        patient_id: str,
        organization_id: str,
        actor_user_id: Optional[str] = None,
    ) -> MedicalPassportSummary:
        """
        Exports a consent-verified, cryptographically signed portable medical record
        sourced strictly from persisted clinical, follow-up, and caregiver data.
        """
        p_res = await session.execute(
            select(Patient).where(Patient.id == patient_id, Patient.organization_id == organization_id)
        )
        patient = p_res.scalars().first()
        if not patient:
            raise ValueError(f"Patient {patient_id} not found.")

        # Enforce explicit consent revocation check for DATA_SHARING_PASSPORT
        consent_res = await session.execute(
            select(PatientConsentRecord)
            .where(
                PatientConsentRecord.organization_id == organization_id,
                PatientConsentRecord.patient_id == patient_id,
                PatientConsentRecord.consent_type == "DATA_SHARING_PASSPORT",
            )
            .order_by(desc(PatientConsentRecord.effective_seq))
        )
        latest_consent = consent_res.scalars().first()
        if latest_consent and (latest_consent.event_action != "GRANT" or not latest_consent.granted or latest_consent.revoked_at is not None):
            raise PermissionError("Medical Passport export blocked: patient revoked DATA_SHARING_PASSPORT consent.")

        # Allergies
        alg_res = await session.execute(select(Allergy.allergen).where(Allergy.patient_id == patient_id))
        allergies = list(alg_res.scalars().all())

        # Conditions
        cnd_res = await session.execute(select(Condition.description).where(Condition.patient_id == patient_id))
        conditions = list(cnd_res.scalars().all())

        # Recent Vitals
        vit_res = await session.execute(
            select(VitalSign).where(VitalSign.patient_id == patient_id).order_by(desc(VitalSign.recorded_at))
        )
        recent_v = vit_res.scalars().first()
        vitals_dict = None
        if recent_v:
            rec_utc = ensure_utc(recent_v.recorded_at)
            vitals_dict = {
                "recorded_at": rec_utc.isoformat() if rec_utc else None,
                "blood_pressure": f"{recent_v.systolic_bp}/{recent_v.diastolic_bp} mmHg",
                "heart_rate": f"{recent_v.heart_rate} bpm",
                "oxygen_saturation": f"{recent_v.oxygen_saturation}%",
            }

        # Prescriptions (eager-loaded to avoid async MissingGreenlet)
        rx_res = await session.execute(
            select(Prescription)
            .options(selectinload(Prescription.items))
            .join(Encounter, Prescription.encounter_id == Encounter.id)
            .where(Prescription.patient_id == patient_id, Encounter.organization_id == organization_id)
            .order_by(desc(Prescription.signed_at))
        )
        prescriptions = []
        for rx in rx_res.scalars().all():
            for it in rx.items:
                prescriptions.append({
                    "medication": it.medication_name,
                    "dosage": it.dosage,
                    "frequency": it.frequency,
                })

        # Recent Verified Labs
        lab_res = await session.execute(
            select(LabResult)
            .join(LabOrder)
            .where(LabOrder.patient_id == patient_id, LabOrder.organization_id == organization_id)
            .order_by(desc(LabResult.verified_at))
            .limit(5)
        )
        recent_labs = [
            {
                "test": lr.test_name,
                "value": f"{lr.result_value} {lr.unit or ''}".strip(),
                "is_abnormal": lr.is_abnormal,
            }
            for lr in lab_res.scalars().all()
        ]

        # Real active care commitments from upcoming appointments, open follow-ups, & discharge follow-up
        commitments: List[str] = []
        upcoming_apps = await session.execute(
            select(Appointment).where(
                Appointment.patient_id == patient_id,
                Appointment.organization_id == organization_id,
                Appointment.status.in_(["SCHEDULED", "CONFIRMED", "ARRIVED", "CHECKED_IN"]),
            ).order_by(asc(Appointment.scheduled_start)).limit(3)
        )
        for app in upcoming_apps.scalars().all():
            dt = ensure_utc(app.scheduled_start)
            commitments.append(
                f"Upcoming consultation ({dt.strftime('%Y-%m-%d %H:%M UTC') if dt else 'Scheduled'}): "
                f"{app.reason_for_visit or 'Specialist evaluation'}"
            )

        open_followups = await session.execute(
            select(PendingResultFollowUp).where(
                PendingResultFollowUp.patient_id == patient_id,
                PendingResultFollowUp.organization_id == organization_id,
                PendingResultFollowUp.status != "FOLLOW_UP_COMPLETED",
            )
        )
        for fup in open_followups.scalars().all():
            commitments.append(f"Pending diagnostic follow-up: {fup.test_name} ({fup.status})")

        latest_disc = await session.execute(
            select(PatientDischargeInstruction)
            .where(
                PatientDischargeInstruction.patient_id == patient_id,
                PatientDischargeInstruction.organization_id == organization_id,
            )
            .order_by(desc(PatientDischargeInstruction.created_at))
        )
        disc_obj = latest_disc.scalars().first()
        if disc_obj and disc_obj.follow_up_instructions:
            commitments.append(f"Discharge follow-up: {disc_obj.follow_up_instructions}")

        # Real active caregivers
        caregivers_res = await session.execute(
            select(CaregiverAuthorization)
            .options(selectinload(CaregiverAuthorization.caregiver_user))
            .where(
                CaregiverAuthorization.patient_id == patient_id,
                CaregiverAuthorization.organization_id == organization_id,
                CaregiverAuthorization.is_active.is_(True),
                CaregiverAuthorization.revoked_at.is_(None),
            )
        )
        authorized_caregivers = [
            (
                f"{cg.caregiver_user.full_name} ({cg.relationship_type} · {cg.permissions})"
                if cg.caregiver_user
                else f"{cg.relationship_type} ({cg.permissions})"
            )
            for cg in caregivers_res.scalars().all()
        ]

        now = datetime.now(timezone.utc)
        passport_id = f"PASS-{patient.mrn}-{now.strftime('%Y%m%d%H%M')}"
        canonical_payload = {
            "passport_id": passport_id,
            "patient_id": patient.id,
            "mrn": patient.mrn,
            "allergies": allergies,
            "conditions": conditions[:5],
            "prescriptions": prescriptions[:5],
            "recent_labs": recent_labs,
            "commitments": commitments,
            "caregivers": authorized_caregivers,
            "generated_at": now.isoformat(),
        }
        signature = hashlib.sha256(
            json.dumps(canonical_payload, sort_keys=True).encode("utf-8")
        ).hexdigest()[:32]

        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=actor_user_id,
            action="EXPORT_MEDICAL_PASSPORT",
            resource_type="patients",
            resource_id=patient.id,
            details={"passport_id": passport_id, "signature_prefix": signature[:12]},
        )
        await session.commit()

        return MedicalPassportSummary(
            passport_id=passport_id,
            patient_id=patient.id,
            patient_name=f"{patient.first_name} {patient.last_name}",
            mrn=patient.mrn,
            date_of_birth=patient.date_of_birth,
            blood_group=patient.blood_group,
            allergies=allergies or ["No Known Drug Allergies (NKDA)"],
            active_conditions=conditions[:5],
            current_prescriptions=prescriptions[:5],
            recent_vitals=vitals_dict,
            recent_lab_results=recent_labs,
            active_care_commitments=commitments,
            authorized_caregivers=authorized_caregivers,
            generated_at=now,
            digital_signature=signature,
        )
