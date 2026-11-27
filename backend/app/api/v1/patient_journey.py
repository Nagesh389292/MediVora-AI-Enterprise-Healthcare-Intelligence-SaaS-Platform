"""
MediVora Patient — API Router
Patient Journey Timeline, Care Companion, Follow-Up Guardian, Financial Transparency, Service Recovery
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.database import get_db
from app.models.all_models import User, PatientDischargeInstruction, TreatmentCostEstimate
from app.api.deps import get_current_user, require_roles, verify_patient_access
from app.schemas.patient_journey import (
    PatientJourneyTimeline, CompanionQueryRequest, CompanionQueryResponse,
    PendingResultFollowUpSummary, PendingResultActionRequest,
    PatientDischargeInstructionSummary, PatientDischargeAcknowledgementRequest,
    TreatmentCostEstimateSummary, BillingDisputeRequest,
    PatientServiceTicketSummary, ServiceTicketCreateRequest, ServiceTicketResolveRequest,
    CaregiverAuthorizationSummary, CaregiverAuthorizationCreate,
    ConsentRecordSummary, ConsentRecordCreate, MedicalPassportSummary
)
from app.services.patient_journey_service import PatientJourneyService, NotificationDeliveryError

router = APIRouter(prefix="/patient-journey", tags=["MediVora Patient — Journey & Experience"])


def _raise_domain_error(exc: ValueError) -> None:
    msg = str(exc)
    code = status.HTTP_404_NOT_FOUND if "not found" in msg.lower() else status.HTTP_400_BAD_REQUEST
    raise HTTPException(status_code=code, detail=msg)


@router.get(
    "/timeline/{patient_id}",
    response_model=PatientJourneyTimeline,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))]
)
async def get_patient_timeline(
    patient_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Live event-driven patient journey timeline with clear 'What happens next?' guidance."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="VIEW_TIMELINE")
    try:
        return await PatientJourneyService.get_patient_timeline(db, patient.id, current_user.organization_id)
    except ValueError as e:
        _raise_domain_error(e)


@router.post(
    "/companion/{patient_id}/query",
    response_model=CompanionQueryResponse,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))]
)
async def query_care_companion(
    patient_id: str,
    payload: CompanionQueryRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Conversational assistant answering patient practical questions with strict clinical guardrails."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="VIEW_TIMELINE")
    return await PatientJourneyService.query_care_companion(
        db,
        patient.id,
        payload.query,
        payload.language or "en",
        organization_id=current_user.organization_id,
    )


@router.get(
    "/guardian",
    response_model=List[PendingResultFollowUpSummary],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def list_pending_results_guardian(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Closed-Loop Diagnostic Accountability: Lists pending or unacknowledged outpatient/discharge tests."""
    return await PatientJourneyService.get_pending_results_guardian(db, organization_id=current_user.organization_id)


@router.get(
    "/guardian/{patient_id}",
    response_model=List[PendingResultFollowUpSummary],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))]
)
async def get_patient_pending_results(
    patient_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Lists pending diagnostic test follow-ups for a specific patient."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="VIEW_TIMELINE")
    return await PatientJourneyService.get_pending_results_guardian(
        db, patient_id=patient.id, organization_id=current_user.organization_id
    )


@router.post(
    "/guardian/{result_id}/action",
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR"]))]
)
async def action_pending_result(
    result_id: str,
    payload: PendingResultActionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Physician reviews pending diagnostic result and triggers patient communication."""
    try:
        item = await PatientJourneyService.action_pending_result(
            db,
            result_id,
            current_user.organization_id,
            current_user.id,
            payload.action_note,
            payload.notify_patient,
        )
        return {"status": "SUCCESS", "result_id": item.id, "closed_at": item.closed_at}
    except NotificationDeliveryError as e:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Patient notification failed; clinical follow-up remains open: {e}",
        )
    except ValueError as e:
        _raise_domain_error(e)


@router.get(
    "/discharge-plan/{patient_id}",
    response_model=Optional[PatientDischargeInstructionSummary],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))]
)
async def get_patient_discharge_plan(
    patient_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Patient-friendly discharge instructions with warning signs and reconciled medication timing."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="VIEW_TIMELINE")
    return await PatientJourneyService.get_patient_discharge_plan(
        db, patient.id, organization_id=current_user.organization_id
    )


@router.post(
    "/discharge-plan/{instruction_id}/acknowledge",
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))]
)
async def acknowledge_discharge_plan(
    instruction_id: str,
    payload: PatientDischargeAcknowledgementRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Records that patient or delegated caregiver confirmed understanding of discharge instructions."""
    inst_res = await db.execute(
        select(PatientDischargeInstruction).where(PatientDischargeInstruction.id == instruction_id)
    )
    target = inst_res.scalars().first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Discharge instruction {instruction_id} not found.")
    if target.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-organization access denied")

    patient = await verify_patient_access(
        target.patient_id, current_user, db, required_permission="FULL_CARE_DELEGATE"
    )
    try:
        inst = await PatientJourneyService.acknowledge_discharge_plan(
            db,
            instruction_id,
            current_user.organization_id,
            payload.confirm_text,
            patient_understood=payload.patient_understood,
            actor_user_id=current_user.id,
            scoped_patient_id=patient.id,
        )
        return {"status": "SUCCESS", "patient_understood": inst.patient_understood, "signature_date": inst.patient_signature_date}
    except ValueError as e:
        _raise_domain_error(e)


@router.get(
    "/financials/{patient_id}",
    response_model=List[TreatmentCostEstimateSummary],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "PATIENT", "CAREGIVER"]))]
)
async def get_treatment_costs(
    patient_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Itemized treatment cost estimates vs actual bills with insurance pre-auth status."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="VIEW_TIMELINE")
    return await PatientJourneyService.get_treatment_costs(
        db, patient.id, organization_id=current_user.organization_id
    )


@router.post(
    "/financials/{estimate_id}/dispute",
    dependencies=[Depends(require_roles(["ADMIN", "PATIENT", "CAREGIVER"]))]
)
async def submit_billing_dispute(
    estimate_id: str,
    payload: BillingDisputeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Registers a patient billing dispute after enforcing patient/delegate ownership."""
    est_res = await db.execute(
        select(TreatmentCostEstimate).where(TreatmentCostEstimate.id == estimate_id)
    )
    target = est_res.scalars().first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Cost estimate {estimate_id} not found.")
    if target.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-organization access denied")

    patient = await verify_patient_access(
        target.patient_id, current_user, db, required_permission="FULL_CARE_DELEGATE"
    )
    try:
        est = await PatientJourneyService.submit_billing_dispute(
            db,
            estimate_id,
            current_user.organization_id,
            payload.dispute_reason,
            actor_user_id=current_user.id,
            scoped_patient_id=patient.id,
        )
        return {"status": "DISPUTED", "estimate_id": est.id, "dispute_reason": est.dispute_reason}
    except ValueError as e:
        _raise_domain_error(e)


@router.get(
    "/tickets",
    response_model=List[PatientServiceTicketSummary],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def list_service_tickets(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Lists all patient service tickets and tracked resolution SLAs."""
    return await PatientJourneyService.get_patient_service_tickets(db, organization_id=current_user.organization_id)


@router.get(
    "/tickets/patient/{patient_id}",
    response_model=List[PatientServiceTicketSummary],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))]
)
async def get_patient_service_tickets(
    patient_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Lists service recovery tickets scoped to an authorized patient."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="VIEW_TIMELINE")
    return await PatientJourneyService.get_patient_service_tickets(
        db, patient_id=patient.id, organization_id=current_user.organization_id
    )


@router.post(
    "/tickets/{patient_id}",
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))]
)
async def create_service_ticket(
    patient_id: str,
    payload: ServiceTicketCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Logs a patient experience concern (wait time, communication, cleanliness, billing) with SLA tracking."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="FULL_CARE_DELEGATE")
    ticket = await PatientJourneyService.create_service_ticket(
        db,
        current_user.organization_id,
        patient.id,
        payload.category,
        payload.description,
        payload.department_code,
        actor_user_id=current_user.id,
    )
    return {"status": "CREATED", "ticket_id": ticket.id, "sla_hours": ticket.sla_hours}


@router.post(
    "/tickets/{ticket_id}/resolve",
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def resolve_service_ticket(
    ticket_id: str,
    payload: ServiceTicketResolveRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Records staff service recovery resolution and patient satisfaction outcome."""
    try:
        ticket = await PatientJourneyService.resolve_service_ticket(
            db,
            ticket_id,
            current_user.organization_id,
            current_user.id,
            payload.resolution_summary,
            payload.patient_satisfied,
        )
        return {"status": ticket.status, "ticket_id": ticket.id, "resolved_at": ticket.resolved_at}
    except ValueError as e:
        _raise_domain_error(e)


@router.get(
    "/caregivers/{patient_id}",
    response_model=List[CaregiverAuthorizationSummary],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))]
)
async def get_caregivers(
    patient_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Lists authorized family caregivers for the patient."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="VIEW_TIMELINE")
    return await PatientJourneyService.get_caregivers(db, patient.id, organization_id=current_user.organization_id)


@router.post(
    "/caregivers/{patient_id}",
    response_model=CaregiverAuthorizationSummary,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT"]))]
)
async def grant_caregiver_access(
    patient_id: str,
    payload: CaregiverAuthorizationCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Authorizes a family caregiver (strictly limited to patient self or org clinical/admin staff)."""
    patient = await verify_patient_access(patient_id, current_user, db, allow_caregiver=False)
    try:
        return await PatientJourneyService.grant_caregiver_access(
            db, patient.id, current_user.organization_id, payload, current_user.id
        )
    except ValueError as e:
        _raise_domain_error(e)


@router.delete(
    "/caregivers/{patient_id}/{auth_id}",
    response_model=CaregiverAuthorizationSummary,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT"]))]
)
async def revoke_caregiver_access(
    patient_id: str,
    auth_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Revokes a caregiver's delegated access immediately."""
    patient = await verify_patient_access(patient_id, current_user, db, allow_caregiver=False)
    try:
        return await PatientJourneyService.revoke_caregiver_access(
            db, patient.id, auth_id, current_user.organization_id, current_user.id
        )
    except ValueError as e:
        _raise_domain_error(e)


@router.get(
    "/consent/{patient_id}",
    response_model=List[ConsentRecordSummary],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT"]))]
)
async def list_patient_consents(
    patient_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Lists consent grant and revocation history for the patient."""
    patient = await verify_patient_access(patient_id, current_user, db, allow_caregiver=False)
    return await PatientJourneyService.list_consents(db, patient.id, current_user.organization_id)


@router.post(
    "/consent/{patient_id}",
    response_model=ConsentRecordSummary,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT"]))]
)
async def record_patient_consent(
    patient_id: str,
    payload: ConsentRecordCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Records consent grant or revocation and cascades revocations where applicable."""
    patient = await verify_patient_access(patient_id, current_user, db, allow_caregiver=False)
    return await PatientJourneyService.record_consent(
        db,
        patient.id,
        current_user.organization_id,
        payload.consent_type,
        payload.granted,
        payload.notes,
        current_user.id,
    )


@router.get(
    "/passport/{patient_id}",
    response_model=MedicalPassportSummary,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "PATIENT", "CAREGIVER"]))]
)
async def get_medical_passport(
    patient_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Exports a consent-verified, cryptographically signed portable medical record summary."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="FULL_CARE_DELEGATE")
    try:
        return await PatientJourneyService.export_medical_passport(
            db, patient.id, current_user.organization_id, actor_user_id=current_user.id
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        _raise_domain_error(e)
