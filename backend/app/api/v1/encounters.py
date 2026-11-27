from typing import List
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload
from app.core.database import get_db
from app.core.utils import record_audit_log
from app.models.all_models import Encounter, ClinicalNote, Condition, User, AuditLog
from app.schemas.clinical import (
    EncounterCreate, EncounterSummary, EncounterDetail,
    ClinicalNoteCreate, ClinicalNoteResponse, ConditionCreate, ConditionResponse
)
from app.api.deps import get_current_user, require_roles, verify_patient_access

router = APIRouter(prefix="/encounters", tags=["Clinical EHR & Consultations"])


@router.post("", response_model=EncounterDetail, status_code=status.HTTP_201_CREATED)
async def create_encounter(
    req: EncounterCreate,
    current_user: User = Depends(require_roles(["DOCTOR", "ADMIN"])),
    db: AsyncSession = Depends(get_db)
):
    """Initiate a new clinical consultation encounter (Doctors only)."""
    patient = await verify_patient_access(req.patient_id, current_user, db)

    encounter = Encounter(
        organization_id=current_user.organization_id,
        patient_id=patient.id,
        doctor_id=current_user.id,
        encounter_type=req.encounter_type.upper(),
        status="IN_PROGRESS",
        chief_complaint=req.chief_complaint,
        started_at=datetime.now(timezone.utc)
    )
    db.add(encounter)
    await db.flush()

    # Create associated clinical SOAP note
    note = ClinicalNote(
        encounter_id=encounter.id,
        subjective=req.initial_notes.subjective if req.initial_notes else None,
        objective=req.initial_notes.objective if req.initial_notes else None,
        assessment=req.initial_notes.assessment if req.initial_notes else None,
        plan=req.initial_notes.plan if req.initial_notes else None
    )
    db.add(note)

    # Add initial diagnoses if provided
    if req.diagnoses:
        for diag in req.diagnoses:
            cond = Condition(
                patient_id=patient.id,
                encounter_id=encounter.id,
                code=diag.code,
                description=diag.description,
                clinical_status=diag.clinical_status.upper(),
                onset_date=diag.onset_date or datetime.now(timezone.utc)
            )
            db.add(cond)

    audit = AuditLog(
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="START_ENCOUNTER",
        resource_type="ENCOUNTER",
        resource_id=encounter.id,
        details={"patient_mrn": patient.mrn, "type": encounter.encounter_type}
    )
    db.add(audit)
    await db.commit()

    # Reload with all relationships
    res = await db.execute(
        select(Encounter)
        .options(
            selectinload(Encounter.notes),
            selectinload(Encounter.vitals),
            selectinload(Encounter.conditions)
        )
        .where(Encounter.id == encounter.id)
    )
    return res.scalars().first()


@router.get("/{encounter_id}", response_model=EncounterDetail)
async def get_encounter_detail(
    encounter_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Retrieve detailed clinical encounter including SOAP notes, recorded vitals, and diagnoses."""
    res = await db.execute(
        select(Encounter)
        .options(
            selectinload(Encounter.notes),
            selectinload(Encounter.vitals),
            selectinload(Encounter.conditions)
        )
        .where(Encounter.id == encounter_id)
    )
    enc = res.scalars().first()
    # Role restriction: Lab tech cannot read clinical SOAP notes
    if current_user.role == "LAB_TECH":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access restricted: Lab personnel cannot access clinical consultation SOAP records"
        )

    if not enc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Encounter not found")

    if enc.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-organization access denied")

    await verify_patient_access(enc.patient_id, current_user, db, allow_caregiver=False)

    return enc


@router.get("/patient/{patient_id}", response_model=List[EncounterSummary])
async def list_patient_encounters(
    patient_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """List historical encounters for a specific patient."""
    await verify_patient_access(patient_id, current_user, db, allow_caregiver=False)

    res = await db.execute(
        select(Encounter)
        .where(
            Encounter.patient_id == patient_id,
            Encounter.organization_id == current_user.organization_id,
        )
        .order_by(Encounter.started_at.desc())
    )
    return res.scalars().all()


@router.get("/patient/{patient_id}/conditions", response_model=List[ConditionResponse])
async def list_patient_conditions(
    patient_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """List diagnostic conditions recorded for a patient."""
    await verify_patient_access(patient_id, current_user, db, allow_caregiver=False)

    res = await db.execute(
        select(Condition)
        .where(Condition.patient_id == patient_id)
        .order_by(Condition.recorded_at.desc())
    )
    return res.scalars().all()


@router.post("/{encounter_id}/diagnoses", response_model=ConditionResponse, status_code=status.HTTP_201_CREATED)
async def add_diagnosis(
    encounter_id: str,
    req: ConditionCreate,
    current_user: User = Depends(require_roles(["DOCTOR"])),
    db: AsyncSession = Depends(get_db)
):
    """Record a clinical diagnosis linked to an encounter (Doctors only)."""
    res = await db.execute(select(Encounter).where(Encounter.id == encounter_id))
    enc = res.scalars().first()
    if not enc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Encounter not found")

    if enc.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-organization update denied")

    cond = Condition(
        patient_id=enc.patient_id,
        encounter_id=enc.id,
        code=req.code,
        description=req.description,
        clinical_status=req.clinical_status.upper(),
        onset_date=req.onset_date or datetime.now(timezone.utc)
    )
    db.add(cond)

    audit = AuditLog(
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="ADD_DIAGNOSIS",
        resource_type="CONDITION",
        resource_id=cond.id,
        details={"diagnosis": cond.description, "encounter_id": encounter_id}
    )
    db.add(audit)
    await db.commit()
    await db.refresh(cond)
    return cond


@router.put("/{encounter_id}/notes", response_model=ClinicalNoteResponse)
async def update_soap_notes(
    encounter_id: str,
    req: ClinicalNoteCreate,
    current_user: User = Depends(require_roles(["DOCTOR"])),
    db: AsyncSession = Depends(get_db)
):
    """Update clinical SOAP notes for an active consultation (Doctors only)."""
    res = await db.execute(select(Encounter).where(Encounter.id == encounter_id))
    enc = res.scalars().first()
    if not enc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Encounter not found")

    if enc.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-organization update denied")

    res_note = await db.execute(select(ClinicalNote).where(ClinicalNote.encounter_id == encounter_id))
    note = res_note.scalars().first()
    if not note:
        note = ClinicalNote(encounter_id=encounter_id)
        db.add(note)

    if req.subjective is not None:
        note.subjective = req.subjective
    if req.objective is not None:
        note.objective = req.objective
    if req.assessment is not None:
        note.assessment = req.assessment
    if req.plan is not None:
        note.plan = req.plan
    note.updated_at = datetime.now(timezone.utc)

    audit = AuditLog(
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="UPDATE_SOAP_NOTES",
        resource_type="CLINICAL_NOTE",
        resource_id=note.id,
        details={"encounter_id": encounter_id}
    )
    db.add(audit)
    await db.commit()
    await db.refresh(note)

    return note


@router.put("/{encounter_id}/complete", response_model=EncounterSummary)
async def complete_encounter(
    encounter_id: str,
    current_user: User = Depends(require_roles(["DOCTOR"])),
    db: AsyncSession = Depends(get_db)
):
    """Finalize a consultation encounter."""
    res = await db.execute(select(Encounter).where(Encounter.id == encounter_id))
    enc = res.scalars().first()
    if not enc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Encounter not found")
    if enc.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-organization access denied")

    enc.status = "COMPLETED"
    enc.ended_at = datetime.now(timezone.utc)
    record_audit_log(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="COMPLETE_ENCOUNTER",
        resource_type="encounters",
        resource_id=enc.id,
        details={"patient_id": enc.patient_id, "status": enc.status},
    )
    await db.commit()
    await db.refresh(enc)

    return enc
