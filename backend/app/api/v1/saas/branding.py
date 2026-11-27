"""SaaS Tenant Branding API."""
from __future__ import annotations

import uuid
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.models.all_models import User
from app.models.saas_models import TenantBranding

router = APIRouter(prefix="/branding", tags=["SaaS Branding"])


class BrandingUpsertRequest(BaseModel):
    logo_url: Optional[str] = Field(default=None, max_length=500)
    primary_color: Optional[str] = Field(default=None, max_length=7)
    secondary_color: Optional[str] = Field(default=None, max_length=7)
    portal_title: Optional[str] = Field(default=None, max_length=255)
    support_email: Optional[str] = Field(default=None, max_length=255)
    custom_css: Optional[str] = None


@router.get("/{organization_id}")
async def get_branding(
    organization_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    if current_user.role != "PLATFORM_SUPER_ADMIN" and current_user.organization_id != organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant access denied")
    res = await db.execute(
        select(TenantBranding).where(TenantBranding.organization_id == organization_id)
    )
    b = res.scalars().first()
    if b is None:
        return {"organization_id": organization_id, "configured": False}
    return {
        "organization_id": b.organization_id,
        "configured": True,
        "logo_url": b.logo_url,
        "primary_color": b.primary_color,
        "secondary_color": b.secondary_color,
        "portal_title": b.portal_title,
        "support_email": b.support_email,
    }


@router.put("/{organization_id}")
async def upsert_branding(
    organization_id: str,
    payload: BrandingUpsertRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["PLATFORM_SUPER_ADMIN", "ADMIN"])),
) -> dict[str, Any]:
    if current_user.role != "PLATFORM_SUPER_ADMIN" and current_user.organization_id != organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant access denied")
    res = await db.execute(
        select(TenantBranding).where(TenantBranding.organization_id == organization_id)
    )
    b = res.scalars().first()
    if b is None:
        b = TenantBranding(id=str(uuid.uuid4()), organization_id=organization_id)
        db.add(b)
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(b, field, val)
    await db.commit()
    return {"organization_id": organization_id, "updated": True}
