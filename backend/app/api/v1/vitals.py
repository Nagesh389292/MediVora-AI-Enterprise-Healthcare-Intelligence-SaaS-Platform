from typing import Optional
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func
from app.core.database import get_db
from app.models.all_models import VitalSign, AlertNotification, User, AuditLog
from app.schemas.vitals import VitalSignCreate, VitalSignResponse, PaginatedVitalsResponse
from app.api.deps import get_current_user, require_roles, verify_patient_access

router = APIRouter(prefix="/vitals", tags=["Vitals Management"])


@router.get("/patient/{patient_id}", response_model=PaginatedVitalsResponse)
async def get_patient_vitals(
    patient_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Retrieve time-series vital signs for a given patient (Authorized scope only)."""
    # Enforces organization isolation and patient self-scoping
    patient = await verify_patient_access(patient_id, current_user, db, allow_caregiver=False)

    count_query = select(func.count(VitalSign.id)).where(VitalSign.patient_id == patient.id)
    total = (await db.execute(count_query)).scalar() or 0

    query = (
        select(VitalSign)
        .where(VitalSign.patient_id == patient.id)
        .order_by(VitalSign.recorded_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    vitals = (await db.execute(query)).scalars().all()

    return PaginatedVitalsResponse(
        total=total,
        items=list(vitals),
        page=page,
        page_size=page_size
    )


@router.post("", response_model=VitalSignResponse, status_code=status.HTTP_201_CREATED)
async def record_vital_signs(
    req: VitalSignCreate,
    current_user: User = Depends(require_roles(["DOCTOR", "LAB_TECH", "ADMIN"])),
    db: AsyncSession = Depends(get_db)
):
    """Record patient vital signs and trigger automated critical value alerts."""
    # Verify patient exists and belongs to current user's organization
    patient = await verify_patient_access(req.patient_id, current_user, db)

    vital = VitalSign(
        patient_id=patient.id,
        encounter_id=req.encounter_id,
        systolic_bp=req.systolic_bp,
        diastolic_bp=req.diastolic_bp,
        heart_rate=req.heart_rate,
        respiratory_rate=req.respiratory_rate,
        temperature_c=req.temperature_c,
        oxygen_saturation=req.oxygen_saturation,
        blood_glucose=req.blood_glucose,
        bmi=req.bmi,
        recorded_at=datetime.now(timezone.utc)
    )
    db.add(vital)
    await db.flush()

    # Automated clinical threshold evaluation for critical alerts
    is_critical = False
    alert_reasons = []

    if vital.systolic_bp and vital.systolic_bp >= 180:
        is_critical = True
        alert_reasons.append(f"Severe Hypertensive Crisis (Systolic: {vital.systolic_bp} mmHg)")
    elif vital.systolic_bp and vital.systolic_bp <= 85:
        is_critical = True
        alert_reasons.append(f"Hypotension Alert (Systolic: {vital.systolic_bp} mmHg)")

    if vital.oxygen_saturation and vital.oxygen_saturation <= 90:
        is_critical = True
        alert_reasons.append(f"Critical Hypoxemia (SpO2: {vital.oxygen_saturation}%)")

    if vital.heart_rate and (vital.heart_rate >= 140 or vital.heart_rate <= 40):
        is_critical = True
        alert_reasons.append(f"Cardiac Arrhythmia / Rate Alert (HR: {vital.heart_rate} bpm)")

    if is_critical:
        alert = AlertNotification(
            organization_id=current_user.organization_id,
            patient_id=patient.id,
            alert_type="HIGH_RISK_VITALS",
            severity="CRITICAL",
            message=f"Critical Vitals Alert for {patient.first_name} {patient.last_name}: " + "; ".join(alert_reasons)
        )
        db.add(alert)

    # Append-only audit logging
    audit = AuditLog(
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="RECORD_VITALS",
        resource_type="VITAL_SIGN",
        resource_id=vital.id,
        details={
            "patient_mrn": patient.mrn,
            "is_critical": is_critical
        }
    )
    db.add(audit)
    await db.commit()

    return vital

