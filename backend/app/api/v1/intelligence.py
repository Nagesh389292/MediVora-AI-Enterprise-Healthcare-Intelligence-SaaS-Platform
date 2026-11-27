import logging
from typing import Optional, List, Dict
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.database import get_db
from app.models.all_models import User, Patient, AlertNotification
from app.api.deps import get_current_user, require_roles, verify_patient_access
from app.schemas.intelligence import (
    VitalIntelligenceSummary, LabIntelligenceSummary, CompactPatientAlertIndicator,
    AlertAcknowledgeRequest
)
from app.services.vital_intelligence import VitalIntelligenceService
from app.services.lab_intelligence import LabIntelligenceService

router = APIRouter(prefix="/intelligence", tags=["Clinical Intelligence Layer"])
logger = logging.getLogger("medivora.intelligence")


@router.get(
    "/vitals/{patient_id}/trends",
    response_model=VitalIntelligenceSummary,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "PATIENT"]))]
)
async def get_patient_vital_trends(
    patient_id: str,
    as_of: Optional[datetime] = Query(None, description="Optional evaluation timestamp cutoff (prevents lookahead bias)"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Evaluates longitudinal vital signs trajectories, serial trend statistics,
    and transparent clinical rule-based alerts up to the specified `as_of` timestamp.
    Enforces multi-tenant isolation and zero future-data leakage.
    """
    # Multi-tenant and role scoping check
    patient = await verify_patient_access(patient_id, current_user, db, allow_caregiver=False)

    try:
        summary = await VitalIntelligenceService.evaluate_patient_vitals(
            session=db,
            patient_id=patient.id,
            organization_id=current_user.organization_id,
            as_of=as_of
        )
        return summary
    except Exception as e:
        logger.exception("Clinical vital intelligence evaluation error for patient %s", patient.id, exc_info=e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to evaluate patient vital trends."
        )


@router.get(
    "/labs/{patient_id}/evaluation",
    response_model=LabIntelligenceSummary,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "LAB_TECH", "PATIENT"]))]
)
async def get_patient_lab_evaluation(
    patient_id: str,
    as_of: Optional[datetime] = Query(None, description="Optional evaluation timestamp cutoff"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Evaluates verified laboratory results for reference-range classification (Normal/Abnormal/Critical),
    serial trajectory changes, unit normalization, and diagnostic panic alerts.
    """
    patient = await verify_patient_access(patient_id, current_user, db, allow_caregiver=False)

    try:
        summary = await LabIntelligenceService.evaluate_patient_labs(
            session=db,
            patient_id=patient.id,
            organization_id=current_user.organization_id,
            as_of=as_of
        )
        return summary
    except Exception as e:
        logger.exception("Clinical laboratory intelligence evaluation error for patient %s", patient.id, exc_info=e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to evaluate patient laboratory results."
        )


@router.get(
    "/patients/{patient_id}/alert-indicator",
    response_model=CompactPatientAlertIndicator,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "LAB_TECH", "PATIENT"]))]
)
async def get_patient_alert_indicator(
    patient_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Returns a compact summary indicator of active unacknowledged alerts for a patient
    (used in the Patient Directory high-density clinical table).
    """
    patient = await verify_patient_access(patient_id, current_user, db, allow_caregiver=False)

    indicator = await LabIntelligenceService.get_patient_compact_alert_indicator(
        session=db,
        patient_id=patient.id,
        organization_id=current_user.organization_id
    )
    return indicator


@router.get(
    "/patients/alert-indicators",
    response_model=Dict[str, CompactPatientAlertIndicator],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "LAB_TECH"]))]
)
async def get_batch_patient_alert_indicators(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Batch returns active alert summary indicators for all patients in the clinician's organization.
    Powers directory alert badges with a single efficient query.
    """
    # Fetch all active unread alerts for the organization
    res = await db.execute(
        select(AlertNotification)
        .where(
            AlertNotification.organization_id == current_user.organization_id,
            AlertNotification.is_read == False
        )
        .order_by(AlertNotification.created_at.desc())
    )
    alerts = list(res.scalars().all())

    indicators: Dict[str, CompactPatientAlertIndicator] = {}
    grouped_alerts: Dict[str, List[AlertNotification]] = {}
    for a in alerts:
        if a.patient_id:
            grouped_alerts.setdefault(a.patient_id, []).append(a)

    for pid, p_alerts in grouped_alerts.items():
        severities = [a.severity for a in p_alerts]
        highest = "CRITICAL" if "CRITICAL" in severities else ("WARNING" if "WARNING" in severities else "INFO")
        types = list(set(a.alert_type for a in p_alerts))
        latest = p_alerts[0]

        indicators[pid] = CompactPatientAlertIndicator(
            patient_id=pid,
            has_active_alerts=True,
            highest_severity=highest,
            active_alert_count=len(p_alerts),
            latest_alert_timestamp=latest.created_at,
            latest_alert_summary=latest.message,
            alert_types=types
        )

    return indicators


@router.post(
    "/alerts/{alert_id}/acknowledge",
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def acknowledge_clinical_alert(
    alert_id: str,
    payload: AlertAcknowledgeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Acknowledges an active clinical alert and writes an immutable audit record to `audit_logs`.
    Enforces physician-in-the-loop governance.
    """
    success = await LabIntelligenceService.acknowledge_alert(
        session=db,
        alert_id=alert_id,
        user_id=current_user.id,
        organization_id=current_user.organization_id,
        note=payload.acknowledgement_note
    )
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Alert with ID '{alert_id}' not found in your organization."
        )

    return {
        "success": True,
        "alert_id": alert_id,
        "acknowledged_by": current_user.id,
        "acknowledged_at": datetime.now(timezone.utc).isoformat(),
        "message": "Alert acknowledged and logged to HIPAA clinical audit trail."
    }

