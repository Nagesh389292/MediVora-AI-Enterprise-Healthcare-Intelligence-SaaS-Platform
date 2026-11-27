"""SaaS Tenant Offboarding API."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.database import get_db
from app.models.all_models import User
from app.services import saas_offboarding_service

router = APIRouter(prefix="/offboarding", tags=["SaaS Offboarding"])


class OffboardingCreateRequest(BaseModel):
    organization_id: str
    reason: Optional[str] = None
    retention_days: int = Field(default=90, ge=0)
    legal_hold: bool = False


class OffboardingExportRequest(BaseModel):
    export_file_ref: Optional[str] = None


class OffboardingCompleteRequest(BaseModel):
    secondary_admin_id: Optional[str] = None
    delete_clinical_records: bool = False


@router.post("/request", status_code=status.HTTP_201_CREATED)
async def request_offboarding(
    payload: OffboardingCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["PLATFORM_SUPER_ADMIN", "ADMIN"])),
) -> dict[str, Any]:
    req = await saas_offboarding_service.request_offboarding(
        db,
        organization_id=payload.organization_id,
        requested_by=current_user.id,
        reason=payload.reason,
        retention_days=payload.retention_days,
        legal_hold=payload.legal_hold,
    )
    return {"id": req.id, "status": req.status, "deletion_eligible_at": req.deletion_eligible_at}


@router.post("/{offboarding_id}/export")
async def start_export(
    offboarding_id: str,
    payload: OffboardingExportRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["PLATFORM_SUPER_ADMIN", "ADMIN"])),
) -> dict[str, Any]:
    try:
        req = await saas_offboarding_service.start_export(
            db, offboarding_id, actor_id=current_user.id, export_file_ref=payload.export_file_ref
        )
        return {"id": req.id, "status": req.status, "export_file_ref": req.export_file_ref}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{offboarding_id}/complete")
async def complete_offboarding(
    offboarding_id: str,
    payload: OffboardingCompleteRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["PLATFORM_SUPER_ADMIN", "ADMIN"])),
) -> dict[str, Any]:
    try:
        req = await saas_offboarding_service.complete_offboarding(
            db,
            offboarding_id,
            primary_admin_id=current_user.id,
            secondary_admin_id=payload.secondary_admin_id,
            delete_clinical_records=payload.delete_clinical_records,
        )
        return {
            "id": req.id,
            "status": req.status,
            "clinical_records_deleted": req.clinical_records_deleted,
            "completed_at": req.completed_at,
        }
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
