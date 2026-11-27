"""
MediVora Phase 7 SaaS Tenant Offboarding Service.
Enforces legal-hold, retention period, and dual-approval before any clinical record deletion.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.models.saas_models import TenantOffboardingRequest


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


async def request_offboarding(
    db: AsyncSession,
    *,
    organization_id: str,
    requested_by: Optional[str],
    reason: Optional[str] = None,
    retention_days: int = 90,
    legal_hold: bool = False,
) -> TenantOffboardingRequest:
    """Create a tenant offboarding request with retention window and legal-hold flag."""
    now = _utcnow()
    req = TenantOffboardingRequest(
        id=_uuid(),
        organization_id=organization_id,
        requested_by=requested_by,
        status="REQUESTED",
        reason=reason,
        deletion_eligible_at=now + timedelta(days=retention_days),
        clinical_records_deleted=False,
        metadata_={"legal_hold": legal_hold},
    )
    db.add(req)
    await db.commit()
    await db.refresh(req)
    return req


async def start_export(
    db: AsyncSession,
    offboarding_id: str,
    *,
    actor_id: Optional[str],
    export_file_ref: Optional[str] = None,
) -> TenantOffboardingRequest:
    """Start or record completion of tenant data export."""
    res = await db.execute(
        select(TenantOffboardingRequest).where(
            TenantOffboardingRequest.id == offboarding_id
        )
    )
    req = res.scalars().first()
    if req is None:
        raise ValueError(f"Offboarding request {offboarding_id} not found")

    if export_file_ref:
        req.status = "EXPORTED"
        req.export_file_ref = export_file_ref
        req.export_completed_at = _utcnow()
    else:
        req.status = "EXPORT_IN_PROGRESS"

    meta = dict(req.metadata_ or {})
    meta["export_initiated_by"] = actor_id
    req.metadata_ = meta
    await db.commit()
    await db.refresh(req)
    return req


async def complete_offboarding(
    db: AsyncSession,
    offboarding_id: str,
    *,
    primary_admin_id: str,
    secondary_admin_id: Optional[str] = None,
    delete_clinical_records: bool = False,
) -> TenantOffboardingRequest:
    """
    Complete tenant offboarding.
    clinical_records_deleted=True is ONLY permitted when:
      (a) legal_hold is False,
      (b) deletion_eligible_at has passed, and
      (c) two distinct admin IDs (primary_admin_id != secondary_admin_id) are provided.
    """
    res = await db.execute(
        select(TenantOffboardingRequest).where(
            TenantOffboardingRequest.id == offboarding_id
        )
    )
    req = res.scalars().first()
    if req is None:
        raise ValueError(f"Offboarding request {offboarding_id} not found")

    now = _utcnow()
    meta = dict(req.metadata_ or {})
    legal_hold = bool(meta.get("legal_hold", False))

    if delete_clinical_records:
        if legal_hold:
            raise ValueError("Cannot delete clinical records while legal_hold is active")
        if req.deletion_eligible_at is None or now < req.deletion_eligible_at:
            raise ValueError("Cannot delete clinical records before retention period expires")
        if not secondary_admin_id or primary_admin_id == secondary_admin_id:
            raise ValueError(
                "Dual-approval by two distinct admins is required to delete clinical records"
            )
        req.clinical_records_deleted = True
    else:
        req.clinical_records_deleted = False

    meta["secondary_approved_by"] = secondary_admin_id
    req.metadata_ = meta
    req.approved_by = primary_admin_id
    req.approved_at = now
    req.completed_at = now
    req.status = "COMPLETED"
    await db.commit()
    await db.refresh(req)
    return req
