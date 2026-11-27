import uuid
from typing import List, Optional
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload
from app.core.database import get_db
from app.core.utils import ensure_utc, record_audit_log
from app.core.access_helpers import get_caregiver_delegated_patient_ids
from app.models.all_models import Appointment, Patient, User, AuditLog
from app.schemas.appointment import AppointmentCreate, AppointmentResponse
from app.api.deps import get_current_user, require_roles

router = APIRouter(prefix="/appointments", tags=["Appointments & Scheduling"])


@router.get("", response_model=List[AppointmentResponse])
async def list_appointments(
    status_filter: Optional[str] = Query(None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Retrieve scheduled appointments with role-scoped isolation."""
    query = (
        select(Appointment)
        .options(
            selectinload(Appointment.patient).selectinload(Patient.allergies),
            selectinload(Appointment.doctor)
        )
        .where(Appointment.organization_id == current_user.organization_id)
    )

    if current_user.role == "PATIENT":
        if not current_user.patient:
            return []
        query = query.where(Appointment.patient_id == current_user.patient.id)
    elif current_user.role == "CAREGIVER":
        delegated_ids = await get_caregiver_delegated_patient_ids(
            db, current_user, required_permission="APPOINTMENTS_ONLY"
        )
        if not delegated_ids:
            return []
        query = query.where(Appointment.patient_id.in_(delegated_ids))
    elif current_user.role not in ("ADMIN", "DOCTOR", "NURSE", "LAB_TECH"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operation not permitted: insufficient role for appointment directory.",
        )

    if status_filter:
        query = query.where(Appointment.status == status_filter.upper())

    query = query.order_by(Appointment.scheduled_start.asc())
    res = await db.execute(query)
    appointments = res.scalars().all()
    return list(appointments)


@router.post("", response_model=AppointmentResponse, status_code=status.HTTP_201_CREATED)
async def create_appointment(
    req: AppointmentCreate,
    current_user: User = Depends(require_roles(["DOCTOR", "ADMIN"])),
    db: AsyncSession = Depends(get_db)
):
    """Schedule a new patient consultation appointment."""
    # Verify patient belongs to organization
    res_pat = await db.execute(
        select(Patient).where(
            Patient.id == req.patient_id,
            Patient.organization_id == current_user.organization_id
        )
    )
    patient = res_pat.scalars().first()
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient not found or belongs to another organization"
        )

    # Verify doctor belongs to same organization
    res_doc = await db.execute(
        select(User).where(
            User.id == req.doctor_id,
            User.organization_id == current_user.organization_id,
            User.is_active.is_(True),
            User.role.in_(["DOCTOR", "ADMIN"]),
        )
    )
    if not res_doc.scalars().first():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Assigned clinician not found in organization"
        )

    appt_id = str(uuid.uuid4())
    appt = Appointment(
        id=appt_id,
        organization_id=current_user.organization_id,
        patient_id=req.patient_id,
        doctor_id=req.doctor_id,
        scheduled_start=ensure_utc(req.scheduled_start),
        scheduled_end=ensure_utc(req.scheduled_end),
        status=req.status.upper(),
        reason_for_visit=req.reason_for_visit
    )
    db.add(appt)

    audit = AuditLog(
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="SCHEDULE_APPOINTMENT",
        resource_type="APPOINTMENT",
        resource_id=appt_id,
        details={"patient_id": req.patient_id, "start": str(req.scheduled_start)}
    )
    db.add(audit)
    await db.commit()

    # Reload with relationships
    res_full = await db.execute(
        select(Appointment)
        .options(
            selectinload(Appointment.patient).selectinload(Patient.allergies),
            selectinload(Appointment.doctor)
        )
        .where(Appointment.id == appt_id)
    )
    return res_full.scalars().first()


@router.put("/{appointment_id}/status", response_model=AppointmentResponse)
async def update_appointment_status(
    appointment_id: str,
    new_status: str = Query(..., pattern="^(SCHEDULED|IN_CONSULTATION|COMPLETED|CANCELLED)$"),
    current_user: User = Depends(require_roles(["DOCTOR", "ADMIN"])),
    db: AsyncSession = Depends(get_db)
):
    """Update appointment consultation status."""
    res = await db.execute(
        select(Appointment)
        .options(
            selectinload(Appointment.patient).selectinload(Patient.allergies),
            selectinload(Appointment.doctor)
        )
        .where(
            Appointment.id == appointment_id,
            Appointment.organization_id == current_user.organization_id
        )
    )
    appt = res.scalars().first()
    if not appt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")

    prev_status = appt.status
    appt.status = new_status
    record_audit_log(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="UPDATE_APPOINTMENT_STATUS",
        resource_type="APPOINTMENT",
        resource_id=appt.id,
        details={"previous_status": prev_status, "new_status": new_status},
    )
    await db.commit()
    return appt
