"""SaaS Tenant Lifecycle API."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.models.all_models import User
from app.services import saas_tenant_service

router = APIRouter(prefix="/tenants", tags=["SaaS Tenants"])


class TenantRegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=255)
    contact_email: str = Field(..., min_length=3, max_length=255)
    license_number: Optional[str] = None
    contact_phone: Optional[str] = None
    country_code: Optional[str] = Field(default=None, max_length=3)
    timezone_name: Optional[str] = None


class TenantApproveRequest(BaseModel):
    trial_days: int = Field(default=30, ge=0, le=365)


class TenantSuspendRequest(BaseModel):
    reason: Optional[str] = None


class TenantReinstateRequest(BaseModel):
    target_state: str = Field(default="ACTIVE")


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register_tenant(
    payload: TenantRegisterRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await saas_tenant_service.register_tenant(
        db,
        name=payload.name,
        contact_email=payload.contact_email,
        license_number=payload.license_number,
        contact_phone=payload.contact_phone,
        country_code=payload.country_code,
        timezone_name=payload.timezone_name,
    )


@router.post("/{organization_id}/approve")
async def approve_tenant(
    organization_id: str,
    payload: TenantApproveRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["PLATFORM_SUPER_ADMIN", "ADMIN"])),
) -> dict[str, Any]:
    try:
        return await saas_tenant_service.approve_tenant(
            db,
            organization_id,
            actor_id=current_user.id,
            actor_role=current_user.role,
            trial_days=payload.trial_days,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{organization_id}/suspend")
async def suspend_tenant(
    organization_id: str,
    payload: TenantSuspendRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["PLATFORM_SUPER_ADMIN", "ADMIN"])),
) -> dict[str, Any]:
    try:
        return await saas_tenant_service.suspend_tenant(
            db,
            organization_id,
            actor_id=current_user.id,
            actor_role=current_user.role,
            reason=payload.reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{organization_id}/reinstate")
async def reinstate_tenant(
    organization_id: str,
    payload: TenantReinstateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["PLATFORM_SUPER_ADMIN", "ADMIN"])),
) -> dict[str, Any]:
    try:
        return await saas_tenant_service.reinstate_tenant(
            db,
            organization_id,
            actor_id=current_user.id,
            actor_role=current_user.role,
            target_state=payload.target_state,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/{organization_id}")
async def get_tenant_details(
    organization_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    if current_user.role != "PLATFORM_SUPER_ADMIN" and current_user.organization_id != organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant access denied")
    details = await saas_tenant_service.get_tenant_details(db, organization_id)
    if details is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    return details
