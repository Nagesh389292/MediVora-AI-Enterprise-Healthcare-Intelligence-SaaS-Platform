"""
Enterprise Security, Emergency Break-Glass, Tamper-Evident Audit & Healthcare Privacy Router (Phase 6C Tasks 6C.5 & 6C.7).
All endpoints enforce authenticated tenant membership (`current_user.organization_id`) and fail closed.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api.deps import get_current_user, require_roles, verify_patient_access
from app.core.config import settings
from app.core.database import get_db
from app.core.kms_secrets import KeyManagementError, get_key_access_audit_events, get_kms_provider
from app.core.privacy_security import (
    append_tamper_evident_audit,
    mask_email,
    mask_phone,
    verify_tenant_audit_chain,
)
from app.models.all_models import (
    BreakGlassAccessGrant,
    Patient,
    PatientConsentRecord,
    PatientDataDeletionRequest,
    User,
)

router = APIRouter(prefix="/security", tags=["Enterprise Security & Healthcare Privacy"])

_VALID_BREAK_GLASS_CODES = {"EMERGENCY_TRIAGE", "ICU_RESUSCITATION", "UNRESPONSIVE_PATIENT"}


class BreakGlassCreateRequest(BaseModel):
    patient_id: str
    reason_code: str
    clinical_justification: str = Field(..., min_length=15, max_length=1000)
    duration_minutes: int = Field(default=60, ge=5, le=240)


class BreakGlassReviewRequest(BaseModel):
    review_status: str = Field(..., pattern="^(APPROVED|FLAGGED_VIOLATION)$")
    review_notes: Optional[str] = Field(default=None, max_length=500)


class KeyRotationRequest(BaseModel):
    new_version: Optional[str] = Field(default=None, max_length=64)


class DataDeletionCreateRequest(BaseModel):
    patient_id: str
    reason: str = Field(..., min_length=10, max_length=1000)
    legal_basis: str = Field(default="PATIENT_RIGHT_TO_ERASURE_REVIEW", max_length=64)


@router.post("/break-glass", status_code=status.HTTP_201_CREATED)
async def request_break_glass_access(
    payload: BreakGlassCreateRequest,
    request: Request,
    current_user: User = Depends(require_roles(["DOCTOR", "NURSE", "ADMIN"])),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """
    Create a time-bounded emergency break-glass access record inside the caller's own organization.
    Break-glass strictly CANNOT bypass hospital tenant boundaries or role gates.
    """
    code = payload.reason_code.strip().upper()
    if code not in _VALID_BREAK_GLASS_CODES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid break-glass reason_code. Allowed: {sorted(_VALID_BREAK_GLASS_CODES)}",
        )
    if payload.duration_minutes > settings.BREAK_GLASS_MAX_DURATION_MINUTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"duration_minutes exceeds policy maximum ({settings.BREAK_GLASS_MAX_DURATION_MINUTES}).",
        )

    pat_res = await db.execute(select(Patient).where(Patient.id == payload.patient_id))
    patient = pat_res.scalars().first()
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")
    if patient.organization_id != current_user.organization_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-organization access denied: break-glass cannot cross tenant boundaries.",
        )

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=payload.duration_minutes)
    grant = BreakGlassAccessGrant(
        organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
        patient_id=patient.id,
        reason_code=code,
        clinical_justification=payload.clinical_justification.strip(),
        granted_at=now,
        expires_at=expires_at,
        review_status="PENDING_REVIEW",
    )
    db.add(grant)
    await db.flush()

    client_ip = request.client.host if request.client else "unknown"
    await append_tamper_evident_audit(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="BREAK_GLASS_GRANTED",
        resource_type="PATIENT",
        resource_id=patient.id,
        ip_address=client_ip,
        details={
            "grant_id": grant.id,
            "reason_code": code,
            "duration_minutes": payload.duration_minutes,
            "expires_at": expires_at.isoformat(),
        },
    )
    await db.commit()
    return {
        "grant_id": grant.id,
        "organization_id": grant.organization_id,
        "patient_id": grant.patient_id,
        "reason_code": grant.reason_code,
        "granted_at": grant.granted_at,
        "expires_at": grant.expires_at,
        "review_status": grant.review_status,
    }


@router.get("/break-glass/reviews")
async def list_break_glass_reviews(
    current_user: User = Depends(require_roles(["ADMIN", "DOCTOR"])),
    db: AsyncSession = Depends(get_db),
) -> List[Dict[str, Any]]:
    """List emergency break-glass events scoped strictly to caller's hospital organization."""
    res = await db.execute(
        select(BreakGlassAccessGrant)
        .where(BreakGlassAccessGrant.organization_id == current_user.organization_id)
        .order_by(desc(BreakGlassAccessGrant.granted_at))
    )
    return [
        {
            "id": g.id,
            "organization_id": g.organization_id,
            "actor_user_id": g.actor_user_id,
            "patient_id": g.patient_id,
            "reason_code": g.reason_code,
            "clinical_justification": g.clinical_justification,
            "granted_at": g.granted_at,
            "expires_at": g.expires_at,
            "review_status": g.review_status,
            "reviewed_by_user_id": g.reviewed_by_user_id,
            "reviewed_at": g.reviewed_at,
        }
        for g in res.scalars().all()
    ]


@router.post("/break-glass/{grant_id}/review")
async def review_break_glass_grant(
    grant_id: str,
    payload: BreakGlassReviewRequest,
    current_user: User = Depends(require_roles(["ADMIN"])),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Dual-oversight administrative review of an emergency break-glass grant."""
    res = await db.execute(select(BreakGlassAccessGrant).where(BreakGlassAccessGrant.id == grant_id))
    grant = res.scalars().first()
    if not grant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Break-glass grant not found")
    if grant.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-organization access denied")
    if grant.actor_user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-review prohibited: an independent administrator must review break-glass usage.",
        )

    grant.review_status = payload.review_status
    grant.reviewed_by_user_id = current_user.id
    grant.reviewed_at = datetime.now(timezone.utc)
    grant.review_notes = payload.review_notes

    await append_tamper_evident_audit(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="BREAK_GLASS_REVIEWED",
        resource_type="BREAK_GLASS_GRANT",
        resource_id=grant.id,
        details={"review_status": grant.review_status},
    )
    await db.commit()
    return {"grant_id": grant.id, "review_status": grant.review_status, "reviewed_at": grant.reviewed_at}


@router.get("/audit-chain/verify")
async def verify_organization_audit_chain(
    current_user: User = Depends(require_roles(["ADMIN"])),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Verify tamper-evident SHA-256 hash chain over chained audit events in the organization."""
    result = await verify_tenant_audit_chain(db, current_user.organization_id)
    return {"organization_id": current_user.organization_id, **result}


@router.get("/kms/status")
async def get_kms_security_status(
    current_user: User = Depends(require_roles(["ADMIN"])),
) -> Dict[str, Any]:
    """Inspect active KMS key version metadata and recent key access audit trail without key material."""
    provider = get_kms_provider()
    events = get_key_access_audit_events(organization_id=current_user.organization_id)[-20:]
    return {
        **provider.status_summary(),
        "recent_key_access_events": [
            {
                "timestamp": e.timestamp,
                "provider": e.provider,
                "operation": e.operation,
                "key_id": e.key_id,
                "key_version": e.key_version,
                "encryption_context_keys": list(e.encryption_context_keys),
                "status": e.status,
            }
            for e in events
        ],
    }


@router.post("/kms/rotate-key")
async def rotate_kms_key_version(
    payload: KeyRotationRequest,
    current_user: User = Depends(require_roles(["ADMIN"])),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Rotate active local DEK-wrapping KEK version while retaining prior keys for historical decryption."""
    provider = get_kms_provider()
    try:
        new_ver = provider.rotate_key_version(new_version=payload.new_version)
    except KeyManagementError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    await append_tamper_evident_audit(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="KMS_KEY_ROTATED",
        resource_type="KMS_KEY",
        resource_id=provider.status_summary().get("key_id"),
        details={"new_active_version": new_ver, "provider": provider.provider_name},
    )
    await db.commit()
    return {"rotated_to_version": new_ver, "status": provider.status_summary()}


@router.get("/privacy/patient-export/{patient_id}")
async def export_minimum_necessary_patient_summary(
    patient_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """
    Export tenant-scoped, minimum-necessary patient summary with automatic contact masking
    for delegated/administrative contexts and mandatory tamper-evident export logging.
    """
    patient = await verify_patient_access(patient_id, current_user, db, required_permission="FULL_CARE_DELEGATE")
    consent_res = await db.execute(
        select(PatientConsentRecord)
        .where(
            PatientConsentRecord.organization_id == current_user.organization_id,
            PatientConsentRecord.patient_id == patient.id,
        )
        .order_by(desc(PatientConsentRecord.effective_seq))
        .limit(5)
    )
    consents = [
        {
            "consent_type": c.consent_type,
            "event_action": c.event_action,
            "granted": c.granted,
            "recorded_at": c.recorded_at.isoformat() if c.recorded_at else None,
        }
        for c in consent_res.scalars().all()
    ]

    client_ip = request.client.host if request.client else "unknown"
    await append_tamper_evident_audit(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="EXPORT_PATIENT_DATA",
        resource_type="PATIENT",
        resource_id=patient.id,
        ip_address=client_ip,
        details={"mrn": patient.mrn, "redacted_contact_fields": True},
    )
    await db.commit()

    return {
        "patient_id": patient.id,
        "organization_id": patient.organization_id,
        "mrn": patient.mrn,
        "full_name": f"{patient.first_name} {patient.last_name}",
        "gender": patient.gender,
        "blood_group": patient.blood_group,
        "allergy_status": patient.allergy_status,
        "phone_masked": mask_phone(patient.phone),
        "email_masked": mask_email(patient.email),
        "retention_policy_days": settings.PHI_RETENTION_DAYS,
        "consents": consents,
        "exported_at": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/privacy/deletion-requests", status_code=status.HTTP_201_CREATED)
async def create_patient_deletion_request(
    payload: DataDeletionCreateRequest,
    current_user: User = Depends(require_roles(["ADMIN", "PATIENT"])),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Register a tenant-scoped patient data deletion request honoring statutory retention holds."""
    patient = await verify_patient_access(payload.patient_id, current_user, db, allow_caregiver=False)
    retention_until = datetime.now(timezone.utc) + timedelta(days=settings.PHI_RETENTION_DAYS)
    req_row = PatientDataDeletionRequest(
        organization_id=current_user.organization_id,
        patient_id=patient.id,
        requested_by_user_id=current_user.id,
        reason=payload.reason.strip(),
        legal_basis=payload.legal_basis.strip(),
        status="PENDING_COMPLIANCE_REVIEW",
        retention_hold_until=retention_until,
    )
    db.add(req_row)
    await db.flush()

    await append_tamper_evident_audit(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="PATIENT_DELETION_REQUESTED",
        resource_type="PATIENT",
        resource_id=patient.id,
        details={"request_id": req_row.id, "legal_basis": req_row.legal_basis},
    )
    await db.commit()
    return {
        "request_id": req_row.id,
        "organization_id": req_row.organization_id,
        "patient_id": req_row.patient_id,
        "status": req_row.status,
        "retention_hold_until": req_row.retention_hold_until,
    }


@router.get("/privacy/deletion-requests")
async def list_patient_deletion_requests(
    current_user: User = Depends(require_roles(["ADMIN"])),
    db: AsyncSession = Depends(get_db),
) -> List[Dict[str, Any]]:
    """List deletion governance requests strictly within caller's organization."""
    res = await db.execute(
        select(PatientDataDeletionRequest)
        .where(PatientDataDeletionRequest.organization_id == current_user.organization_id)
        .order_by(desc(PatientDataDeletionRequest.created_at))
    )
    return [
        {
            "id": r.id,
            "organization_id": r.organization_id,
            "patient_id": r.patient_id,
            "legal_basis": r.legal_basis,
            "status": r.status,
            "retention_hold_until": r.retention_hold_until,
            "created_at": r.created_at,
        }
        for r in res.scalars().all()
    ]
