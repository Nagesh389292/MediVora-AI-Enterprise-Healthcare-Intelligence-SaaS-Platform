import uuid
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload
from sqlalchemy import func
from app.core.database import get_db
from app.core.access_helpers import get_caregiver_delegated_patient_ids
from app.models.all_models import Patient, Allergy, User, AuditLog, VitalSign, Encounter, Condition
from app.schemas.patient import (
    PatientCreate, PatientUpdate, PatientResponse, PaginatedPatientsResponse
)
from app.schemas.clinical import LongitudinalPatientChart
from app.api.deps import get_current_user, require_roles, verify_patient_access

router = APIRouter(prefix="/patients", tags=["Patient Management"])


@router.get("", response_model=PaginatedPatientsResponse)
async def list_patients(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    gender: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """List patients with organization scoping and role-based data isolation."""
    # 1. Patient self-scoping: Patients only see their own profile
    if current_user.role == "PATIENT":
        if not current_user.patient:
            return PaginatedPatientsResponse(total=0, items=[], page=1, page_size=page_size)
        
        res = await db.execute(
            select(Patient)
            .options(selectinload(Patient.allergies))
            .where(Patient.id == current_user.patient.id)
        )
        patient = res.scalars().first()
        return PaginatedPatientsResponse(
            total=1 if patient else 0,
            items=[patient] if patient else [],
            page=1,
            page_size=page_size
        )

    # 2. Caregiver scoping: Strictly delegated, unrevoked patients with active CAREGIVER_ACCESS consent
    if current_user.role == "CAREGIVER":
        delegated_ids = await get_caregiver_delegated_patient_ids(
            db, current_user, required_permission="APPOINTMENTS_ONLY"
        )
        if not delegated_ids:
            return PaginatedPatientsResponse(total=0, items=[], page=page, page_size=page_size)
        base_filter = [
            Patient.organization_id == current_user.organization_id,
            Patient.id.in_(delegated_ids),
        ]
    elif current_user.role in ("ADMIN", "DOCTOR", "NURSE", "LAB_TECH"):
        base_filter = [Patient.organization_id == current_user.organization_id]
    else:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operation not permitted: insufficient role for patient directory.",
        )

    # 3. Scoped patient query
    query = (
        select(Patient)
        .options(selectinload(Patient.allergies))
        .where(*base_filter)
    )
    count_query = select(func.count(Patient.id)).where(*base_filter)

    if search:
        term = f"%{search}%"
        query = query.where(
            Patient.first_name.ilike(term) |
            Patient.last_name.ilike(term) |
            Patient.mrn.ilike(term) |
            Patient.phone.ilike(term)
        )
        count_query = count_query.where(
            Patient.first_name.ilike(term) |
            Patient.last_name.ilike(term) |
            Patient.mrn.ilike(term) |
            Patient.phone.ilike(term)
        )

    if gender:
        query = query.where(Patient.gender == gender.upper())
        count_query = count_query.where(Patient.gender == gender.upper())

    total = (await db.execute(count_query)).scalar() or 0
    query = query.order_by(Patient.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    patients = (await db.execute(query)).scalars().all()

    return PaginatedPatientsResponse(
        total=total,
        items=list(patients),
        page=page,
        page_size=page_size
    )


@router.post("", response_model=PatientResponse, status_code=status.HTTP_201_CREATED)
async def create_patient(
    req: PatientCreate,
    current_user: User = Depends(require_roles(["DOCTOR", "ADMIN"])),
    db: AsyncSession = Depends(get_db)
):
    """Register a new patient record (Doctors & Admins only)."""
    mrn = f"MRN-{uuid.uuid4().hex[:8].upper()}"

    new_patient = Patient(
        organization_id=current_user.organization_id,
        mrn=mrn,
        first_name=req.first_name,
        last_name=req.last_name,
        date_of_birth=req.date_of_birth,
        gender=req.gender.upper(),
        blood_group=req.blood_group,
        phone=req.phone,
        email=req.email
    )
    db.add(new_patient)
    await db.flush()

    audit = AuditLog(
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="CREATE_PATIENT",
        resource_type="PATIENT",
        resource_id=new_patient.id,
        details={"mrn": mrn}
    )
    db.add(audit)
    await db.commit()

    # Reload with relationships
    res = await db.execute(
        select(Patient)
        .options(selectinload(Patient.allergies))
        .where(Patient.id == new_patient.id)
    )
    return res.scalars().first()


@router.get("/{patient_id}", response_model=PatientResponse)
async def get_patient_profile(
    patient_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Retrieve full patient profile with role-based and organization boundaries."""
    # Enforces organization isolation, patient self-scoping, and caregiver VIEW_TIMELINE tier
    patient_full = await verify_patient_access(
        patient_id,
        current_user,
        db,
        required_permission="VIEW_TIMELINE",
        options=[selectinload(Patient.allergies)],
    )

    # Append-only audit logging for PHI access
    audit = AuditLog(
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="READ_PATIENT",
        resource_type="PATIENT",
        resource_id=patient_id,
        details={"mrn": patient_full.mrn, "role": current_user.role}
    )
    db.add(audit)
    await db.commit()

    return patient_full


@router.get("/{patient_id}/chart", response_model=LongitudinalPatientChart)
async def get_longitudinal_patient_chart(
    patient_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Retrieve unified longitudinal Electronic Health Record (EHR) chart for a patient."""
    if current_user.role == "LAB_TECH":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access restricted: Lab personnel cannot access clinical consultation SOAP records"
        )

    patient = await verify_patient_access(patient_id, current_user, db, allow_caregiver=False)

    # 1. Patient with allergies
    res_pat = await db.execute(
        select(Patient)
        .options(selectinload(Patient.allergies))
        .where(Patient.id == patient.id)
    )
    pat = res_pat.scalars().first()

    # 2. Encounters with notes, vitals, conditions
    res_enc = await db.execute(
        select(Encounter)
        .options(
            selectinload(Encounter.notes),
            selectinload(Encounter.vitals),
            selectinload(Encounter.conditions)
        )
        .where(Encounter.patient_id == patient.id)
        .order_by(Encounter.started_at.desc())
    )
    encounters = list(res_enc.scalars().all())

    # 3. Vitals history
    res_vit = await db.execute(
        select(VitalSign)
        .where(VitalSign.patient_id == patient.id)
        .order_by(VitalSign.recorded_at.desc())
        .limit(100)
    )
    vitals = list(res_vit.scalars().all())

    # 4. Conditions
    res_cond = await db.execute(
        select(Condition)
        .where(Condition.patient_id == patient.id)
        .order_by(Condition.recorded_at.desc())
    )
    conditions = list(res_cond.scalars().all())

    # 5. Active allergies
    allergies = [a for a in pat.allergies]

    audit = AuditLog(
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="READ_LONGITUDINAL_CHART",
        resource_type="PATIENT",
        resource_id=patient_id,
        details={"mrn": patient.mrn, "encounters": len(encounters)}
    )
    db.add(audit)
    await db.commit()

    return LongitudinalPatientChart(
        patient=pat,
        encounters=encounters,
        vitals_history=vitals,
        active_allergies=allergies,
        conditions=conditions,
        total_encounters=len(encounters)
    )


