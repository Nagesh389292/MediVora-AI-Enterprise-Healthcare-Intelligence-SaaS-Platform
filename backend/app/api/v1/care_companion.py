"""
MediVora Care Companion — API Router (Phase 4A.2)
Instruction Versioning, Translation Governance, Understanding Teach-Backs,
Medication Reminders, Dose Tracking, Zero-PHI Outbox, Caregiver Scoping, and Recovery Check-Ins.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import desc, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

logger = logging.getLogger(__name__)

from app.api.deps import (
    CLINICAL_STAFF_ROLES,
    get_current_user,
    require_roles,
    verify_patient_access,
)
from app.core.database import get_db
from app.models.all_models import CaregiverAuthorization, Patient, User
from app.models.care_companion_models import (
    CareEscalation,
    HospitalEmergencyProfile,
    InstructionTranslation,
    MedicationDoseLog,
    MedicationReminderSchedule,
    NotificationOutbox,
    PatientContactOutreachLog,
    PatientInstruction,
    PatientUnderstandingCheck,
    RecoveryCheckinAssignment,
    RecoveryQuestionnaireTemplate,
)
from app.schemas.care_companion import (
    AssignedPatientResponse,
    CareEscalationAcknowledgeRequest,
    CareEscalationResolveRequest,
    CareEscalationResponse,
    CaregiverActivityLogCreate,
    CaregiverActivityRecordResponse,
    CaregiverAuthorizationCreate,
    CaregiverAuthorizationResponse,
    CaregiverClaimInvitationCreate,
    CaregiverClaimInvitationResponse,
    CaregiverInviteCreate,
    CaregiverListItemResponse,
    CaregiverPatientSummaryResponse,
    CaregiverResendVerificationRequest,
    CaregiverResendVerificationResponse,
    ConsentEventCreate,
    ConsentRecordResponse,
    GovernanceDashboardCounts,
    GovernanceDashboardResponse,
    HospitalEmergencyProfileResponse,
    HospitalEmergencyProfileUpdate,
    InstructionRejectionRequest,
    InstructionTranslationResponse,
    MedicationAdherenceSummary,
    MedicationDoseLogCreate,
    MedicationDoseLogResponse,
    MedicationReminderScheduleCreate,
    MedicationReminderScheduleResponse,
    NotificationEnqueueRequest,
    NotificationOutboxResponse,
    NotificationOutboxRetryRequest,
    NotificationOutboxRetryResponse,
    PatientContactOutreachCreate,
    PatientContactOutreachResponse,
    PatientInstructionCreate,
    PatientInstructionResponse,
    PatientUnderstandingCheckCreate,
    PatientUnderstandingCheckResponse,
    RecoveryAssignmentCreate,
    RecoveryAssignmentResponse,
    RecoverySubmissionCreate,
    RecoverySubmissionResponse,
    TranslationApprovalCreate,
    TranslationRejectionRequest,
    TranslationRequestCreate,
)
from app.services.care_companion_service import CareCompanionService

router = APIRouter(prefix="/care-companion", tags=["MediVora Care Companion"])


def _handle_error(exc: Exception) -> None:
    if isinstance(exc, HTTPException):
        raise exc
    msg = str(exc)
    code = status.HTTP_404_NOT_FOUND if "not found" in msg.lower() else status.HTTP_400_BAD_REQUEST
    raise HTTPException(status_code=code, detail=msg)


# =============================================================================
# 1. CONSENT LIFECYCLE ENDPOINTS
# =============================================================================

@router.post(
    "/consent/{patient_id}",
    response_model=ConsentRecordResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT"]))],
)
async def append_patient_consent_event(
    patient_id: str,
    payload: ConsentEventCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Appends an immutable consent GRANT or REVOKE event."""
    patient = await verify_patient_access(patient_id, current_user, db, allow_caregiver=False)
    try:
        rec = await CareCompanionService.append_consent_record(
            session=db,
            organization_id=current_user.organization_id,
            patient_id=patient.id,
            consent_type=payload.consent_type,
            event_action=payload.event_action,
            created_by_user_id=current_user.id,
            notes=payload.notes,
            revocation_reason=payload.revocation_reason,
            signature_metadata=payload.signature_metadata,
        )
        await db.commit()
        await db.refresh(rec)
        return rec
    except Exception as e:
        await db.rollback()
        _handle_error(e)


@router.get(
    "/consent/{patient_id}",
    response_model=List[ConsentRecordResponse],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))],
)
async def list_patient_consent_history(
    patient_id: str,
    consent_type: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists ordered consent event history for patient."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="VIEW_TIMELINE")
    return await CareCompanionService.get_consent_history(
        session=db,
        organization_id=current_user.organization_id,
        patient_id=patient.id,
        consent_type=consent_type,
    )


@router.get(
    "/consent/{patient_id}/status",
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))],
)
async def get_patient_consent_status(
    patient_id: str,
    consent_type: str = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Evaluates active consent fail-closed."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="APPOINTMENTS_ONLY")
    is_active = await CareCompanionService.check_consent(
        session=db,
        organization_id=current_user.organization_id,
        patient_id=patient.id,
        consent_type=consent_type,
    )
    return {"patient_id": patient.id, "consent_type": consent_type, "is_active": is_active}


# =============================================================================
# 2. CAREGIVER DELEGATION & ACTIVITY ENDPOINTS
# =============================================================================

@router.get(
    "/caregiver/patients",
    response_model=List[AssignedPatientResponse],
    dependencies=[Depends(require_roles(["CAREGIVER"]))],
)
async def list_caregiver_assigned_patients(
    include_inactive: bool = False,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists patients delegated to this caregiver with fail-closed consent verification."""
    return await CareCompanionService.get_caregiver_assigned_patients(
        session=db,
        organization_id=current_user.organization_id,
        caregiver_user_id=current_user.id,
        include_inactive=include_inactive,
    )


@router.get(
    "/caregiver/patient/{patient_id}/summary",
    response_model=CaregiverPatientSummaryResponse,
    dependencies=[Depends(require_roles(["CAREGIVER"]))],
)
async def get_caregiver_patient_summary(
    patient_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieves patient summary for caregiver workspace, bounded strictly by granted capability scopes."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="APPOINTMENTS_ONLY")
    auth_res = await db.execute(
        select(CaregiverAuthorization).where(
            CaregiverAuthorization.organization_id == current_user.organization_id,
            CaregiverAuthorization.patient_id == patient.id,
            CaregiverAuthorization.caregiver_user_id == current_user.id,
            CaregiverAuthorization.is_active == True,
            CaregiverAuthorization.revoked_at.is_(None),
        )
    )
    auth = auth_res.scalars().first()
    perms = auth.permissions if auth else "APPOINTMENTS_ONLY"
    now = datetime.now(timezone.utc)
    is_expired = auth.expires_at is not None and auth.expires_at <= now if auth else True

    # 1. Instructions (requires VIEW_TIMELINE or FULL_CARE_DELEGATE)
    instructions = []
    if perms in ("VIEW_TIMELINE", "FULL_CARE_DELEGATE"):
        instr_res = await db.execute(
            select(PatientInstruction).where(
                PatientInstruction.organization_id == current_user.organization_id,
                PatientInstruction.patient_id == patient.id,
                PatientInstruction.status == "ACTIVE",
            ).order_by(desc(PatientInstruction.created_at))
        )
        instructions = instr_res.scalars().all()

    # 2. Reminders (requires FULL_CARE_DELEGATE or VIEW_TIMELINE)
    reminders = []
    if perms in ("VIEW_TIMELINE", "FULL_CARE_DELEGATE"):
        rem_res = await db.execute(
            select(MedicationReminderSchedule).where(
                MedicationReminderSchedule.organization_id == current_user.organization_id,
                MedicationReminderSchedule.patient_id == patient.id,
                MedicationReminderSchedule.is_active == True,
            )
        )
        reminders = rem_res.scalars().all()

    # 3. Upcoming Appointments (available to all active caregivers)
    appts = []
    try:
        from app.models.all_models import Appointment
        appt_res = await db.execute(
            select(Appointment).where(
                Appointment.organization_id == current_user.organization_id,
                Appointment.patient_id == patient.id,
                Appointment.status.in_(["SCHEDULED", "CONFIRMED"]),
            ).order_by(Appointment.scheduled_start_time.asc()).limit(5)
        )
        appts_raw = appt_res.scalars().all()
        for a in appts_raw:
            appts.append({
                "id": a.id,
                "title": getattr(a, "reason", "Clinical Follow-Up"),
                "scheduled_start_time": a.scheduled_start_time.isoformat() if a.scheduled_start_time else None,
                "status": a.status,
                "location": getattr(a, "location", "Main Outpatient Clinic"),
            })
    except Exception:
        appts = []

    # 4. Emergency Profile
    em_prof = await CareCompanionService.create_or_get_emergency_profile(
        session=db,
        organization_id=current_user.organization_id,
    )

    # 5. Server-authenticated automatic audit log
    client_ip = request.client.host if request.client else "127.0.0.1"
    try:
        await CareCompanionService.auto_log_caregiver_activity(
            session=db,
            organization_id=current_user.organization_id,
            patient_id=patient.id,
            caregiver_user_id=current_user.id,
            activity_type="VIEW_PATIENT_SUMMARY",
            target_entity_type="patient_summary",
            target_entity_id=patient.id,
            permission_scope_used=perms,
            details={
                "event_origin": "SERVER_AUTOMATIC",
                "client_ip": client_ip,
                "action": "VIEW_PATIENT_SUMMARY",
            },
        )
        await db.commit()
    except Exception as e:
        logger.warning(f"Could not auto-log caregiver view summary: {e}")

    return {
        "patient_id": patient.id,
        "patient_name": f"{patient.first_name} {patient.last_name}",
        "mrn": patient.mrn,
        "date_of_birth": str(patient.date_of_birth) if patient.date_of_birth else None,
        "gender": patient.gender,
        "blood_group": patient.blood_group,
        "relationship_type": auth.relationship_type if auth else "CAREGIVER",
        "permissions": perms,
        "is_active": auth.is_active if auth else True,
        "expires_at": auth.expires_at if auth else None,
        "is_expired": is_expired,
        "consent_active": True,
        "legal_authority_verified": False,
        "instructions": instructions,
        "reminders": reminders,
        "upcoming_appointments": appts,
        "emergency_profile": em_prof,
        "emergency_guidance": em_prof,
    }


@router.get(
    "/caregivers/{patient_id}",
    response_model=List[CaregiverListItemResponse],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT"]))],
)
async def list_patient_caregivers(
    patient_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists authorized family caregivers for patient delegation management."""
    patient = await verify_patient_access(patient_id, current_user, db, allow_caregiver=False)
    return await CareCompanionService.get_patient_caregivers(
        session=db,
        organization_id=current_user.organization_id,
        patient_id=patient.id,
    )


@router.post(
    "/caregivers/{patient_id}/invite",
    response_model=CaregiverAuthorizationResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(["ADMIN", "PATIENT"]))],
)
async def invite_caregiver(
    patient_id: str,
    payload: CaregiverInviteCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Patient-authorized caregiver invitation and delegation."""
    patient = await verify_patient_access(patient_id, current_user, db, allow_caregiver=False)
    try:
        auth = await CareCompanionService.invite_caregiver(
            session=db,
            organization_id=current_user.organization_id,
            patient_id=patient.id,
            email=payload.caregiver_email,
            first_name=payload.first_name,
            last_name=payload.last_name,
            relationship_type=payload.relationship_type,
            permissions=payload.permissions,
            actor_user_id=current_user.id,
            expires_at=payload.expires_at,
            delegation_notes=payload.delegation_notes,
        )
        raw_token = getattr(auth, "invitation_token", None)
        inv_status = getattr(auth, "invitation_status", None)
        is_disp = getattr(auth, "verification_challenge_dispatched", False)
        await db.commit()
        await db.refresh(auth)
        auth.invitation_token = raw_token
        auth.invitation_status = inv_status
        auth.legal_authority_verified = False
        auth.verification_challenge_dispatched = is_disp
        return auth
    except Exception as e:
        await db.rollback()
        _handle_error(e)


@router.post(
    "/caregivers/accept-invitation",
    response_model=CaregiverClaimInvitationResponse,
    status_code=status.HTTP_200_OK,
)
async def accept_caregiver_invitation(
    payload: CaregiverClaimInvitationCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Claims single-use cryptographic invitation, verifies email ownership challenge, creates/activates caregiver account, and binds delegation."""
    try:
        client_ip = request.client.host if request.client else "127.0.0.1"
        res = await CareCompanionService.claim_caregiver_invitation(
            session=db,
            token=payload.invitation_token,
            email=payload.email,
            password=payload.password,
            verification_code=payload.verification_code,
            first_name=payload.first_name,
            last_name=payload.last_name,
            patient_id=payload.patient_id,
            client_ip=client_ip,
        )
        await db.commit()
        return res
    except Exception as e:
        await db.rollback()
        _handle_error(e)


@router.post(
    "/caregivers/resend-verification",
    response_model=CaregiverResendVerificationResponse,
    status_code=status.HTTP_200_OK,
)
async def resend_caregiver_verification(
    payload: CaregiverResendVerificationRequest,
    db: AsyncSession = Depends(get_db),
):
    """Regenerates and dispatches a fresh email ownership challenge code."""
    try:
        res = await CareCompanionService.resend_caregiver_verification_challenge(
            session=db,
            token=payload.invitation_token,
            email=payload.email,
        )
        await db.commit()
        return res
    except Exception as e:
        await db.rollback()
        _handle_error(e)


@router.post(
    "/caregivers/{patient_id}/{caregiver_user_id}/revoke",
    dependencies=[Depends(require_roles(["ADMIN", "PATIENT"]))],
)
@router.delete(
    "/caregivers/{patient_id}/{caregiver_user_id}",
    dependencies=[Depends(require_roles(["ADMIN", "PATIENT"]))],
)
async def revoke_caregiver(
    patient_id: str,
    caregiver_user_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Immediately revokes caregiver authorization."""
    patient = await verify_patient_access(patient_id, current_user, db, allow_caregiver=False)
    try:
        await CareCompanionService.revoke_caregiver_authorization(
            session=db,
            organization_id=current_user.organization_id,
            patient_id=patient.id,
            caregiver_user_id=caregiver_user_id,
            actor_user_id=current_user.id,
        )
        await db.commit()
        return {"success": True, "message": "Caregiver delegation revoked successfully"}
    except Exception as e:
        await db.rollback()
        _handle_error(e)


@router.post(
    "/caregivers/{patient_id}",
    response_model=CaregiverAuthorizationResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "PATIENT"]))],
)
async def authorize_caregiver(
    patient_id: str,
    payload: CaregiverAuthorizationCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Grants caregiver delegation and ensures active CAREGIVER_ACCESS consent event."""
    patient = await verify_patient_access(patient_id, current_user, db, allow_caregiver=False)
    try:
        auth = await CareCompanionService.authorize_caregiver(
            session=db,
            organization_id=current_user.organization_id,
            patient_id=patient.id,
            caregiver_user_id=payload.caregiver_user_id,
            relationship_type=payload.relationship_type,
            permissions=payload.permissions,
            actor_user_id=current_user.id,
            expires_at=payload.expires_at,
            delegation_notes=payload.delegation_notes,
        )
        raw_token = getattr(auth, "invitation_token", None)
        inv_status = getattr(auth, "invitation_status", None)
        is_disp = getattr(auth, "verification_challenge_dispatched", False)
        await db.commit()
        await db.refresh(auth)
        auth.invitation_token = raw_token
        auth.invitation_status = inv_status
        auth.legal_authority_verified = False
        auth.verification_challenge_dispatched = is_disp
        return auth
    except Exception as e:
        await db.rollback()
        _handle_error(e)


ALLOWED_CLIENT_TELEMETRY = {"UI_NAVIGATION", "UI_TAB_SWITCH", "PORTAL_SESSION_HEARTBEAT"}


@router.post(
    "/caregivers/{patient_id}/activity",
    response_model=CaregiverActivityRecordResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(["CAREGIVER"]))],
)
async def log_caregiver_activity(
    patient_id: str,
    payload: CaregiverActivityLogCreate,
    request: Request,
    authorization_id: str = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Logs caregiver portal interaction verified against composite authorization. Strictly restricts client submissions to telemetry."""
    if payload.activity_type not in ALLOWED_CLIENT_TELEMETRY:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Invalid client telemetry type '{payload.activity_type}'. Caregiver client cannot fabricate "
                f"transactional audit records. Transactional events (e.g., VIEW_PATIENT_SUMMARY, LOG_MEDICATION_DOSE, CLAIM_INVITATION) "
                f"are generated automatically by the server. Allowed telemetry: {sorted(list(ALLOWED_CLIENT_TELEMETRY))}."
            ),
        )

    patient = await verify_patient_access(patient_id, current_user, db, required_permission="APPOINTMENTS_ONLY")
    client_ip = request.client.host if request.client else "127.0.0.1"
    user_agent = request.headers.get("user-agent", "MediVora Caregiver Portal")
    details = dict(payload.details or {})
    details["event_origin"] = "CLIENT_TELEMETRY"
    details["client_ip"] = client_ip
    details["user_agent"] = user_agent

    try:
        rec = await CareCompanionService.log_caregiver_activity(
            session=db,
            organization_id=current_user.organization_id,
            patient_id=patient.id,
            caregiver_user_id=current_user.id,
            authorization_id=authorization_id,
            activity_type=payload.activity_type,
            target_entity_type=payload.accessed_resource_type,
            target_entity_id=payload.accessed_resource_id or "NONE",
            permission_scope_used="CAREGIVER_ACCESS",
            details=details,
        )
        await db.commit()
        await db.refresh(rec)
        return rec
    except Exception as e:
        await db.rollback()
        _handle_error(e)
        _handle_error(e)


# =============================================================================
# 3. PATIENT INSTRUCTION VERSIONING ENDPOINTS
# =============================================================================

@router.post(
    "/instructions/{patient_id}",
    response_model=PatientInstructionResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR"]))],
)
async def create_patient_instruction(
    patient_id: str,
    payload: PatientInstructionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Creates a versioned DRAFT instruction with SHA-256 fingerprint."""
    patient = await verify_patient_access(patient_id, current_user, db)
    try:
        items_dict = [item.model_dump() for item in payload.items]
        instr = await CareCompanionService.create_instruction(
            session=db,
            organization_id=current_user.organization_id,
            patient_id=patient.id,
            encounter_id=payload.encounter_id,
            title=payload.title,
            clinical_summary_plain=payload.clinical_summary_plain,
            structured_action_plan_json=payload.structured_action_plan_json,
            red_flag_warnings_json=payload.red_flag_warnings_json,
            emergency_instructions_plain=payload.emergency_instructions_plain,
            author_user_id=current_user.id,
            language_code=payload.language_code,
            instruction_series_id=payload.instruction_series_id,
            legacy_discharge_instruction_id=payload.legacy_discharge_instruction_id,
            items=items_dict,
        )
        await db.commit()
        await db.refresh(instr)
        return instr
    except Exception as e:
        await db.rollback()
        _handle_error(e)


@router.post(
    "/instructions/{instruction_id}/approve",
    response_model=PatientInstructionResponse,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR"]))],
)
async def approve_patient_instruction(
    instruction_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Activates instruction, superseding prior versions in series."""
    try:
        instr = await CareCompanionService.approve_instruction(
            session=db,
            organization_id=current_user.organization_id,
            instruction_id=instruction_id,
            approver_user_id=current_user.id,
        )
        await db.commit()
        await db.refresh(instr)
        return instr
    except Exception as e:
        await db.rollback()
        _handle_error(e)


@router.get(
    "/instructions/{instruction_id}",
    response_model=PatientInstructionResponse,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))],
)
async def get_patient_instruction(
    instruction_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieves patient instruction by ID."""
    res = await db.execute(
        select(PatientInstruction).where(
            PatientInstruction.organization_id == current_user.organization_id,
            PatientInstruction.id == instruction_id,
        )
    )
    instr = res.scalars().first()
    if not instr:
        raise HTTPException(status_code=404, detail="Instruction not found.")
    await verify_patient_access(instr.patient_id, current_user, db, required_permission="VIEW_TIMELINE")
    return instr


# =============================================================================
# 4. TRANSLATION WORKFLOW ENDPOINTS
# =============================================================================

@router.post(
    "/instructions/{instruction_id}/translations",
    response_model=InstructionTranslationResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))],
)
async def request_instruction_translation(
    instruction_id: str,
    payload: TranslationRequestCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Creates a draft translation for clinical governance approval."""
    try:
        trans = await CareCompanionService.request_translation(
            session=db,
            organization_id=current_user.organization_id,
            instruction_id=instruction_id,
            target_language=payload.target_language,
            translated_title=payload.translated_title,
            translated_content_json=payload.translated_content_json,
            author_user_id=current_user.id,
            translation_engine=payload.translation_engine,
            qualification_credentials=payload.qualification_credentials,
            clinical_governance_policy_id=payload.clinical_governance_policy_id,
        )
        await db.commit()
        await db.refresh(trans)
        return trans
    except Exception as e:
        await db.rollback()
        _handle_error(e)


@router.post(
    "/translations/{translation_id}/approve",
    response_model=InstructionTranslationResponse,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR"]))],
)
async def approve_instruction_translation(
    translation_id: str,
    payload: TranslationApprovalCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Approves translation. Strictly enforces author != approver separation of duties."""
    try:
        trans = await CareCompanionService.approve_translation(
            session=db,
            organization_id=current_user.organization_id,
            translation_id=translation_id,
            approver_user_id=current_user.id,
            clinical_governance_policy_id=payload.clinical_governance_policy_id,
            qualification_credentials=payload.qualification_credentials,
            review_notes=payload.review_notes,
        )
        await db.commit()
        await db.refresh(trans)
        return trans
    except Exception as e:
        await db.rollback()
        _handle_error(e)


# =============================================================================
# 5. PATIENT UNDERSTANDING CHECK ENDPOINTS
# =============================================================================

@router.post(
    "/instructions/{instruction_id}/understanding-check",
    response_model=PatientUnderstandingCheckResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))],
)
async def record_understanding_check(
    instruction_id: str,
    payload: PatientUnderstandingCheckCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Records teach-back comprehension check. Auto-escalates on comprehension deficit."""
    res = await db.execute(
        select(PatientInstruction).where(
            PatientInstruction.organization_id == current_user.organization_id,
            PatientInstruction.id == instruction_id,
        )
    )
    instr = res.scalars().first()
    if not instr:
        raise HTTPException(status_code=404, detail="Instruction not found.")

    patient = await verify_patient_access(instr.patient_id, current_user, db, required_permission="FULL_CARE_DELEGATE")
    try:
        check, _ = await CareCompanionService.record_understanding_check(
            session=db,
            organization_id=current_user.organization_id,
            patient_id=patient.id,
            instruction_id=instruction_id,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            questions_json=payload.questions_json,
            responses_json=payload.responses_json,
            comprehension_score=payload.comprehension_score,
            clarification_needed=payload.clarification_needed,
            clarification_notes=payload.clarification_notes,
        )
        await db.commit()
        await db.refresh(check)
        resp_dict = check.domain_responses_json if isinstance(check.domain_responses_json, dict) else {}
        final_score = (
            resp_dict.get("_server_calculated_score")
            if resp_dict.get("_server_calculated_score") is not None
            else resp_dict.get("_authoritative_score")
            if resp_dict.get("_authoritative_score") is not None
            else resp_dict.get("_final_comprehension_score")
        )
        if final_score is None:
            final_score = getattr(check, "comprehension_score", 1.0)
        final_score = float(final_score) if final_score is not None else 1.0
        check.comprehension_score = final_score
        check.clarification_needed = (
            payload.clarification_needed
            or (final_score < 0.70)
        )
        check.clarification_notes = payload.clarification_notes
        return check
    except Exception as e:
        await db.rollback()
        _handle_error(e)


@router.get(
    "/instructions/{instruction_id}/understanding-checks",
    response_model=List[PatientUnderstandingCheckResponse],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))],
)
async def list_instruction_understanding_checks(
    instruction_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists teach-back understanding evaluations for a given instruction."""
    res = await db.execute(
        select(PatientInstruction).where(
            PatientInstruction.organization_id == current_user.organization_id,
            PatientInstruction.id == instruction_id,
        )
    )
    instr = res.scalars().first()
    if not instr:
        raise HTTPException(status_code=404, detail="Instruction not found.")
    await verify_patient_access(instr.patient_id, current_user, db, required_permission="VIEW_TIMELINE")

    checks_res = await db.execute(
        select(PatientUnderstandingCheck)
        .where(
            PatientUnderstandingCheck.organization_id == current_user.organization_id,
            PatientUnderstandingCheck.patient_instruction_id == instruction_id,
        )
        .order_by(desc(PatientUnderstandingCheck.created_at))
    )
    return checks_res.scalars().all()


# =============================================================================
# 6. MEDICATION REMINDERS & DOSE LOG ENDPOINTS
# =============================================================================

@router.post(
    "/reminders/{patient_id}",
    response_model=MedicationReminderScheduleResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT"]))],
)
async def create_medication_reminder(
    patient_id: str,
    payload: MedicationReminderScheduleCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Creates medication schedule. DB trigger enforces prescription item patient/tenant match."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="FULL_CARE_DELEGATE")
    try:
        sched = await CareCompanionService.create_reminder_schedule(
            session=db,
            organization_id=current_user.organization_id,
            patient_id=patient.id,
            prescription_item_id=payload.prescription_item_id,
            owner_user_id=current_user.id,
            reminder_times_json=[payload.schedule_cron],
        )
        await db.commit()
        await db.refresh(sched)
        return sched
    except Exception as e:
        await db.rollback()
        _handle_error(e)


@router.post(
    "/medication-doses/{patient_id}",
    response_model=MedicationDoseLogResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))],
)
async def record_medication_dose(
    patient_id: str,
    payload: MedicationDoseLogCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Records taken/missed dose. DB trigger enforces prescription item patient/tenant match."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="FULL_CARE_DELEGATE")
    attribution = "CAREGIVER_REPORTED" if current_user.role == "CAREGIVER" else "PATIENT_CONFIRMED"
    client_ip = request.client.host if request.client else "127.0.0.1"
    try:
        log = await CareCompanionService.record_dose_log(
            session=db,
            organization_id=current_user.organization_id,
            patient_id=patient.id,
            prescription_item_id=payload.prescription_item_id,
            logged_by_user_id=current_user.id,
            logged_by_role=current_user.role,
            status=payload.action,
            attribution_source=attribution,
            reminder_schedule_id=payload.schedule_id,
            scheduled_for=payload.scheduled_dose_time,
            concern_note=payload.action_reason,
            client_ip=client_ip,
        )
        await db.commit()
        await db.refresh(log)
        return log
    except Exception as e:
        await db.rollback()
        _handle_error(e)


@router.get(
    "/medication-doses/{patient_id}/adherence",
    response_model=MedicationAdherenceSummary,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))],
)
async def get_medication_adherence(
    patient_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Computes medication adherence percentage for patient."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="VIEW_TIMELINE")
    return await CareCompanionService.compute_adherence(
        session=db,
        organization_id=current_user.organization_id,
        patient_id=patient.id,
    )


@router.get(
    "/reminders/{patient_id}",
    response_model=List[MedicationReminderScheduleResponse],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))],
)
async def list_medication_reminders(
    patient_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieves active medication reminder schedules for a patient."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="VIEW_TIMELINE")
    res = await db.execute(
        select(MedicationReminderSchedule)
        .where(
            MedicationReminderSchedule.organization_id == current_user.organization_id,
            MedicationReminderSchedule.patient_id == patient.id,
            MedicationReminderSchedule.is_active == True,
        )
        .order_by(desc(MedicationReminderSchedule.created_at))
    )
    return res.scalars().all()


@router.get(
    "/medication-doses/{patient_id}",
    response_model=List[MedicationDoseLogResponse],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))],
)
async def list_medication_doses(
    patient_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieves recent medication dose logs for a patient."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="VIEW_TIMELINE")
    res = await db.execute(
        select(MedicationDoseLog)
        .where(
            MedicationDoseLog.organization_id == current_user.organization_id,
            MedicationDoseLog.patient_id == patient.id,
        )
        .order_by(desc(MedicationDoseLog.logged_at))
        .limit(50)
    )
    return res.scalars().all()


# =============================================================================
# 7. NOTIFICATION OUTBOX ENDPOINTS
# =============================================================================

@router.post(
    "/notifications/outbox",
    response_model=NotificationOutboxResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))],
)
async def enqueue_notification_outbox(
    payload: NotificationEnqueueRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Enqueues at-least-once outbox notification with zero-PHI guarantee."""
    if payload.patient_id:
        await verify_patient_access(payload.patient_id, current_user, db)
    try:
        outbox = await CareCompanionService.enqueue_notification(
            session=db,
            organization_id=current_user.organization_id,
            channel=payload.channel,
            provider_name=payload.provider_name,
            provider_account_id=payload.provider_account_id,
            provider_idempotency_key=payload.provider_idempotency_key,
            event_type=payload.message_type,
            source_entity_type="API_TRIGGER",
            source_entity_id=current_user.id,
            recipient_user_id=payload.destination,
            deep_link_ref=f"/patient/notifications/{payload.provider_idempotency_key}",
            redacted_preview_text=f"New clinical update from {payload.provider_name}",
            patient_id=payload.patient_id,
            patient_instruction_id=payload.patient_instruction_id,
            pending_result_followup_id=payload.pending_result_followup_id,
            care_escalation_id=payload.care_escalation_id,
        )
        await db.commit()
        await db.refresh(outbox)
        return outbox
    except Exception as e:
        await db.rollback()
        _handle_error(e)


# =============================================================================
# 8. RECOVERY CHECK-INS & EMERGENCY TRIAGE ENDPOINTS
# =============================================================================

@router.post(
    "/recovery/{patient_id}/assign",
    response_model=RecoveryAssignmentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))],
)
async def assign_recovery_checkin(
    patient_id: str,
    payload: RecoveryAssignmentCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Assigns post-discharge recovery questionnaire."""
    patient = await verify_patient_access(patient_id, current_user, db)
    try:
        assignment = await CareCompanionService.assign_recovery_checkin(
            session=db,
            organization_id=current_user.organization_id,
            patient_id=patient.id,
            template_id=payload.template_id,
            assigned_by_user_id=current_user.id,
            encounter_id=payload.encounter_id,
        )
        await db.commit()
        await db.refresh(assignment)
        return assignment
    except Exception as e:
        await db.rollback()
        _handle_error(e)


@router.post(
    "/recovery/{patient_id}/submit",
    response_model=RecoverySubmissionResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))],
)
async def submit_recovery_checkin(
    patient_id: str,
    assignment_id: str,
    payload: RecoverySubmissionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Submits recovery check-in. Auto-escalates on emergency keyword detection."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="FULL_CARE_DELEGATE")
    attribution = "CAREGIVER_REPORTED" if current_user.role == "CAREGIVER" else "PATIENT_CONFIRMED"
    answers = dict(payload.responses_json)
    answers["symptom_severity_score"] = payload.symptom_severity_score
    if payload.free_text_notes:
        answers["free_text_notes"] = payload.free_text_notes

    try:
        sub, _ = await CareCompanionService.submit_recovery_checkin(
            session=db,
            organization_id=current_user.organization_id,
            patient_id=patient.id,
            assignment_id=assignment_id,
            submitted_by_user_id=current_user.id,
            submitted_by_role=current_user.role,
            answers_json=answers,
            attribution_source=attribution,
        )
        await db.commit()
        await db.refresh(sub)
        return sub
    except Exception as e:
        await db.rollback()
        _handle_error(e)


@router.get(
    "/recovery/{patient_id}/assignments",
    response_model=List[RecoveryAssignmentResponse],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))],
)
async def list_recovery_assignments(
    patient_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists active post-discharge recovery check-in assignments with questions."""
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="VIEW_TIMELINE")
    query = (
        select(RecoveryCheckinAssignment, RecoveryQuestionnaireTemplate)
        .outerjoin(
            RecoveryQuestionnaireTemplate,
            (RecoveryQuestionnaireTemplate.organization_id == RecoveryCheckinAssignment.organization_id)
            & (RecoveryQuestionnaireTemplate.id == RecoveryCheckinAssignment.template_id),
        )
        .where(
            RecoveryCheckinAssignment.organization_id == current_user.organization_id,
            RecoveryCheckinAssignment.patient_id == patient.id,
            RecoveryCheckinAssignment.status == "ACTIVE",
        )
        .order_by(desc(RecoveryCheckinAssignment.created_at))
    )
    res = await db.execute(query)
    results = []
    for asgn, tpl in res.all():
        item = RecoveryAssignmentResponse(
            id=asgn.id,
            organization_id=asgn.organization_id,
            patient_id=asgn.patient_id,
            template_id=asgn.template_id,
            template_title=tpl.title if tpl else "Post-Discharge Recovery Survey",
            questions_json=tpl.questions_json if tpl else {},
            encounter_id=asgn.encounter_id,
            status=asgn.status,
            created_at=asgn.created_at,
            assigned_at=asgn.created_at,
            next_due_at=asgn.next_due_at,
            due_at=asgn.next_due_at,
            completed_at=asgn.completed_at,
        )
        results.append(item)
    return results


@router.get(
    "/emergency-profile",
    response_model=HospitalEmergencyProfileResponse,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))],
)
async def get_hospital_emergency_profile(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Returns the emergency profile, ED hotline, and emergency routing with fail-safe fallback."""
    try:
        prof = await CareCompanionService.create_or_get_emergency_profile(
            session=db,
            organization_id=current_user.organization_id,
        )
        is_configured = bool(
            prof.is_active
            and prof.primary_emergency_number
            and prof.primary_emergency_number.strip()
        )
        mode = "CONFIGURED" if is_configured else "UNCONFIGURED_FALLBACK"

        # In UNCONFIGURED_FALLBACK mode, sanitize all phone numbers so stale or inactive numbers never leak
        if mode == "UNCONFIGURED_FALLBACK":
            return {
                "id": prof.id,
                "organization_id": prof.organization_id,
                "department_id": prof.department_id,
                "jurisdiction_code": prof.jurisdiction_code or "UNCONFIGURED",
                "primary_emergency_number": None,
                "ambulance_dispatch_number": None,
                "hospital_ed_hotline": None,
                "er_routing_path": prof.er_routing_path or "EMERGENCY_SERVICES",
                "localized_emergency_banners_json": prof.localized_emergency_banners_json or CareCompanionService.DEFAULT_NUMBER_FREE_BANNERS,
                "emergency_trigger_keywords_json": prof.emergency_trigger_keywords_json or CareCompanionService.EMERGENCY_KEYWORDS,
                "is_active": False,
                "updated_at": prof.updated_at,
                "operating_mode": "UNCONFIGURED_FALLBACK",
            }

        setattr(prof, "operating_mode", mode)
        return prof
    except Exception as e:
        logger.error(f"Emergency profile service exception for org {current_user.organization_id}: {e}")
        fb = CareCompanionService.get_number_free_fallback_profile(current_user.organization_id)
        fb["operating_mode"] = "DEGRADED_SERVICE_FALLBACK"
        fb["primary_emergency_number"] = None
        fb["ambulance_dispatch_number"] = None
        fb["hospital_ed_hotline"] = None
        return fb


@router.put(
    "/emergency-profile",
    response_model=HospitalEmergencyProfileResponse,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR"]))],
)
async def update_hospital_emergency_profile(
    payload: HospitalEmergencyProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Updates emergency profile, jurisdiction, ED hotline, or fallback banners for organization."""
    prof = await CareCompanionService.create_or_get_emergency_profile(
        session=db,
        organization_id=current_user.organization_id,
    )
    if payload.jurisdiction_code is not None:
        prof.jurisdiction_code = payload.jurisdiction_code
    if payload.primary_emergency_number is not None:
        prof.primary_emergency_number = payload.primary_emergency_number
    if payload.ambulance_dispatch_number is not None:
        prof.ambulance_dispatch_number = payload.ambulance_dispatch_number
    if payload.hospital_ed_hotline is not None:
        prof.hospital_ed_hotline = payload.hospital_ed_hotline
    if payload.er_routing_path is not None:
        prof.er_routing_path = payload.er_routing_path
    if payload.localized_emergency_banners_json is not None:
        prof.localized_emergency_banners_json = payload.localized_emergency_banners_json
    if payload.emergency_trigger_keywords_json is not None:
        prof.emergency_trigger_keywords_json = payload.emergency_trigger_keywords_json
    if payload.is_active is not None:
        prof.is_active = payload.is_active
    prof.updated_by_user_id = current_user.id
    prof.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(prof)
    return prof


@router.get(
    "/governance/dashboard",
    response_model=GovernanceDashboardResponse,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))],
)
async def get_governance_dashboard_summary(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieves live aggregate counts and pending review items for clinical governance."""
    org_id = current_user.organization_id

    # 1. Instruction counts by status
    draft_c = (await db.execute(
        select(func.count(PatientInstruction.id)).where(
            PatientInstruction.organization_id == org_id,
            PatientInstruction.status == "DRAFT",
        )
    )).scalar() or 0

    pending_c = (await db.execute(
        select(func.count(PatientInstruction.id)).where(
            PatientInstruction.organization_id == org_id,
            PatientInstruction.status == "PENDING_APPROVAL",
        )
    )).scalar() or 0

    active_c = (await db.execute(
        select(func.count(PatientInstruction.id)).where(
            PatientInstruction.organization_id == org_id,
            PatientInstruction.status == "ACTIVE",
        )
    )).scalar() or 0

    superseded_c = (await db.execute(
        select(func.count(PatientInstruction.id)).where(
            PatientInstruction.organization_id == org_id,
            PatientInstruction.status == "SUPERSEDED",
        )
    )).scalar() or 0

    rejected_c = (await db.execute(
        select(func.count(PatientInstruction.id)).where(
            PatientInstruction.organization_id == org_id,
            PatientInstruction.status == "DRAFT",
            PatientInstruction.revision_reason.like("REJECTED%"),
        )
    )).scalar() or 0

    # 2. Translation counts by review_status
    pending_trans_c = (await db.execute(
        select(func.count(InstructionTranslation.id)).where(
            InstructionTranslation.organization_id == org_id,
            InstructionTranslation.review_status.in_(["PENDING_REVIEW", "DRAFT"]),
        )
    )).scalar() or 0

    # 3. Failed notifications
    failed_notifs_c = (await db.execute(
        select(func.count(NotificationOutbox.id)).where(
            NotificationOutbox.organization_id == org_id,
            NotificationOutbox.status.in_(["FAILED_EXHAUSTED", "FAILED_RETRYABLE"]),
        )
    )).scalar() or 0

    # 4. Open escalations
    open_esc_c = (await db.execute(
        select(func.count(CareEscalation.id)).where(
            CareEscalation.organization_id == org_id,
            CareEscalation.status.in_(["PENDING", "ACKNOWLEDGED"]),
        )
    )).scalar() or 0

    # Pending items for action
    pending_instructions = (await db.execute(
        select(PatientInstruction)
        .where(
            PatientInstruction.organization_id == org_id,
            PatientInstruction.status.in_(["DRAFT", "PENDING_APPROVAL"]),
        )
        .order_by(desc(PatientInstruction.created_at))
        .limit(10)
    )).scalars().all()

    pending_translations = (await db.execute(
        select(InstructionTranslation)
        .where(
            InstructionTranslation.organization_id == org_id,
            InstructionTranslation.review_status.in_(["PENDING_REVIEW", "DRAFT"]),
        )
        .order_by(desc(InstructionTranslation.created_at))
        .limit(10)
    )).scalars().all()

    failed_notifications = (await db.execute(
        select(NotificationOutbox)
        .where(
            NotificationOutbox.organization_id == org_id,
            NotificationOutbox.status.in_(["FAILED_EXHAUSTED", "FAILED_RETRYABLE"]),
        )
        .order_by(desc(NotificationOutbox.created_at))
        .limit(10)
    )).scalars().all()

    open_escalations = (await db.execute(
        select(CareEscalation)
        .where(
            CareEscalation.organization_id == org_id,
            CareEscalation.status.in_(["PENDING", "ACKNOWLEDGED"]),
        )
        .order_by(desc(CareEscalation.created_at))
        .limit(10)
    )).scalars().all()

    return GovernanceDashboardResponse(
        counts=GovernanceDashboardCounts(
            draft_instructions=draft_c,
            pending_approvals=pending_c,
            active_instructions=active_c,
            superseded_instructions=superseded_c,
            rejected_instructions=rejected_c,
            pending_translations=pending_trans_c,
            failed_notifications=failed_notifs_c,
            open_escalations=open_esc_c,
        ),
        pending_approvals=list(pending_instructions),
        pending_translations=list(pending_translations),
        failed_notifications=list(failed_notifications),
        open_escalations=list(open_escalations),
    )


@router.get(
    "/instructions",
    response_model=List[PatientInstructionResponse],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))],
)
async def list_patient_instructions(
    patient_id: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    series_id: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists instructions scoped to user organization with optional status, patient, or series filters."""
    query = select(PatientInstruction).where(PatientInstruction.organization_id == current_user.organization_id)
    if current_user.role == "PATIENT":
        target_patient_id = current_user.patient.id if current_user.patient else None
        if not target_patient_id:
            return []
        query = query.where(PatientInstruction.patient_id == target_patient_id)
        if status:
            query = query.where(PatientInstruction.status == status)
        else:
            query = query.where(PatientInstruction.status.in_(["ACTIVE", "SUPERSEDED"]))
    elif current_user.role == "CAREGIVER":
        if not patient_id:
            raise HTTPException(status_code=400, detail="patient_id is required for caregiver instruction directory.")
        await verify_patient_access(patient_id, current_user, db, required_permission="VIEW_TIMELINE")
        query = query.where(PatientInstruction.patient_id == patient_id)
        if status:
            query = query.where(PatientInstruction.status == status)
        else:
            query = query.where(PatientInstruction.status.in_(["ACTIVE", "SUPERSEDED"]))
    else:
        if patient_id:
            query = query.where(PatientInstruction.patient_id == patient_id)
        if status:
            query = query.where(PatientInstruction.status == status)

    if series_id:
        query = query.where(PatientInstruction.instruction_series_id == series_id)
    query = query.order_by(desc(PatientInstruction.created_at)).limit(100)
    res = await db.execute(query)
    return res.scalars().all()


@router.get(
    "/instructions/patient/{patient_id}",
    response_model=List[PatientInstructionResponse],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT", "CAREGIVER"]))],
)
async def list_instructions_for_patient(
    patient_id: str,
    status: Optional[str] = Query(None),
    series_id: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists instructions for a specific patient with authorized access check."""
    await verify_patient_access(patient_id, current_user, db, required_permission="VIEW_TIMELINE")
    query = select(PatientInstruction).where(
        PatientInstruction.organization_id == current_user.organization_id,
        PatientInstruction.patient_id == patient_id,
    )
    if current_user.role in ("PATIENT", "CAREGIVER"):
        if status:
            query = query.where(PatientInstruction.status == status)
        else:
            query = query.where(PatientInstruction.status.in_(["ACTIVE", "SUPERSEDED"]))
    elif status:
        query = query.where(PatientInstruction.status == status)

    if series_id:
        query = query.where(PatientInstruction.instruction_series_id == series_id)
    query = query.order_by(desc(PatientInstruction.created_at)).limit(100)
    res = await db.execute(query)
    return res.scalars().all()


@router.post(
    "/instructions/{instruction_id}/reject",
    response_model=PatientInstructionResponse,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR"]))],
)
async def reject_patient_instruction(
    instruction_id: str,
    payload: InstructionRejectionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Rejects an instruction draft with audit reason."""
    res = await db.execute(
        select(PatientInstruction).where(
            PatientInstruction.organization_id == current_user.organization_id,
            PatientInstruction.id == instruction_id,
        )
    )
    instr = res.scalars().first()
    if not instr:
        raise HTTPException(status_code=404, detail="Instruction not found.")
    if instr.status == "ACTIVE":
        raise HTTPException(status_code=400, detail="Cannot reject an ACTIVE published instruction. Create a new revision instead.")
    instr.revision_reason = f"REJECTED: {payload.rejection_reason}"
    instr.status = "DRAFT"
    await db.commit()
    await db.refresh(instr)
    return instr


@router.get(
    "/translations",
    response_model=List[InstructionTranslationResponse],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))],
)
async def list_instruction_translations(
    instruction_id: Optional[str] = Query(None),
    target_language: Optional[str] = Query(None),
    review_status: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists translations scoped to user organization with optional filters."""
    query = select(InstructionTranslation).where(InstructionTranslation.organization_id == current_user.organization_id)
    if instruction_id:
        query = query.where(InstructionTranslation.patient_instruction_id == instruction_id)
    if target_language:
        query = query.where(InstructionTranslation.target_language == target_language)
    if review_status:
        query = query.where(InstructionTranslation.review_status == review_status)
    query = query.order_by(desc(InstructionTranslation.created_at)).limit(100)
    res = await db.execute(query)
    return res.scalars().all()


@router.post(
    "/translations/{translation_id}/reject",
    response_model=InstructionTranslationResponse,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR"]))],
)
async def reject_instruction_translation(
    translation_id: str,
    payload: TranslationRejectionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Rejects a translation draft with audit reason."""
    res = await db.execute(
        select(InstructionTranslation).where(
            InstructionTranslation.organization_id == current_user.organization_id,
            InstructionTranslation.id == translation_id,
        )
    )
    trans = res.scalars().first()
    if not trans:
        raise HTTPException(status_code=404, detail="Translation not found.")
    trans.review_status = "REJECTED"
    trans.translation_status = "REJECTED"
    await db.commit()
    await db.refresh(trans)
    return trans


@router.get(
    "/escalations",
    response_model=List[CareEscalationResponse],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))],
)
async def list_care_escalations(
    status: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists care escalations requiring clinician follow-up."""
    query = select(CareEscalation).where(CareEscalation.organization_id == current_user.organization_id)
    if status:
        query = query.where(CareEscalation.status == status)
    query = query.order_by(desc(CareEscalation.created_at)).limit(50)
    res = await db.execute(query)
    return res.scalars().all()


@router.get(
    "/notifications/failed",
    response_model=List[NotificationOutboxResponse],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))],
)
async def list_failed_notifications(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists failed notification deliveries requiring staff attention."""
    query = select(NotificationOutbox).where(
        NotificationOutbox.organization_id == current_user.organization_id,
        NotificationOutbox.status.in_(["FAILED_EXHAUSTED", "FAILED_RETRYABLE"]),
    ).order_by(desc(NotificationOutbox.created_at)).limit(50)
    res = await db.execute(query)
    return res.scalars().all()


@router.post(
    "/escalations/{escalation_id}/acknowledge",
    response_model=CareEscalationResponse,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))],
)
async def acknowledge_care_escalation(
    escalation_id: str,
    payload: Optional[CareEscalationAcknowledgeRequest] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Staff acknowledges an active escalation and assigns ownership."""
    try:
        esc = await CareCompanionService.acknowledge_care_escalation(
            session=db,
            organization_id=current_user.organization_id,
            escalation_id=escalation_id,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            assigned_user_id=payload.assigned_user_id if payload else None,
            note=payload.note if payload else None,
        )
        return esc
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post(
    "/escalations/{escalation_id}/resolve",
    response_model=CareEscalationResponse,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))],
)
async def resolve_care_escalation(
    escalation_id: str,
    payload: CareEscalationResolveRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Clinician or navigator marks an escalation as RESOLVED with mandatory rationale."""
    try:
        esc = await CareCompanionService.resolve_care_escalation(
            session=db,
            organization_id=current_user.organization_id,
            escalation_id=escalation_id,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            resolution_note=payload.resolution_note,
            outreach_log_id=payload.outreach_log_id,
        )
        return esc
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post(
    "/outreach",
    response_model=PatientContactOutreachResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))],
)
async def record_patient_contact_outreach(
    payload: PatientContactOutreachCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Records an immutable telephone outreach log.
    Enforces clinical safety: escalation resolution requires confirmed contact outcome."""
    try:
        outreach, esc_resolved = await CareCompanionService.create_patient_contact_outreach(
            session=db,
            organization_id=current_user.organization_id,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            patient_id=payload.patient_id,
            verification_method=payload.verification_method,
            outcome=payload.outcome,
            summary_note=payload.summary_note,
            channel=payload.channel,
            recipient_type=payload.recipient_type,
            recipient_user_id=payload.recipient_user_id,
            spoken_language=payload.spoken_language,
            care_escalation_id=payload.care_escalation_id,
            outbox_id=payload.outbox_id,
            resolve_escalation=payload.resolve_escalation,
        )
        resp = PatientContactOutreachResponse.model_validate(outreach)
        resp.escalation_resolved = esc_resolved
        return resp
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get(
    "/outreach",
    response_model=List[PatientContactOutreachResponse],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))],
)
async def list_patient_contact_outreaches(
    patient_id: Optional[str] = Query(None),
    care_escalation_id: Optional[str] = Query(None),
    outbox_id: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists immutable telephone outreach contact logs scoped to organization."""
    logs = await CareCompanionService.get_patient_contact_outreaches(
        session=db,
        organization_id=current_user.organization_id,
        patient_id=patient_id,
        care_escalation_id=care_escalation_id,
        outbox_id=outbox_id,
    )
    return [PatientContactOutreachResponse.model_validate(l) for l in logs]


@router.post(
    "/notifications/outbox/{outbox_id}/retry",
    response_model=NotificationOutboxRetryResponse,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))],
)
async def retry_notification_outbox(
    outbox_id: str,
    payload: Optional[NotificationOutboxRetryRequest] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Idempotently re-queues a failed notification outbox record."""
    try:
        outbox, msg = await CareCompanionService.retry_notification_outbox(
            session=db,
            organization_id=current_user.organization_id,
            outbox_id=outbox_id,
            actor_user_id=current_user.id,
            reason=payload.reason if payload else None,
        )
        return NotificationOutboxRetryResponse(
            id=outbox.id,
            status=outbox.status,
            attempt_count=outbox.attempt_count,
            next_attempt_at=outbox.next_attempt_at,
            message=msg,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get(
    "/notifications/dlq",
    response_model=List[NotificationOutboxResponse],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))],
)
async def list_notification_dlq(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists dead-letter and exhausted notifications with failure diagnostics."""
    query = (
        select(NotificationOutbox)
        .where(
            NotificationOutbox.organization_id == current_user.organization_id,
            NotificationOutbox.status.in_(["FAILED_EXHAUSTED", "FAILED_RETRYABLE", "DEAD_LETTER", "UNCERTAIN_RECONCILIATION_REQUIRED"]),
        )
        .order_by(desc(NotificationOutbox.created_at))
        .limit(50)
    )
    res = await db.execute(query)
    return res.scalars().all()


