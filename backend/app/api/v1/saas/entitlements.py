"""SaaS Feature Entitlements API."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.all_models import User
from app.services import saas_entitlement_service

router = APIRouter(prefix="/entitlements", tags=["SaaS Entitlements"])


@router.get("/{organization_id}/{feature_key}")
async def check_entitlement(
    organization_id: str,
    feature_key: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    if current_user.role != "PLATFORM_SUPER_ADMIN" and current_user.organization_id != organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant access denied")
    return await saas_entitlement_service.check_entitlement(db, organization_id, feature_key)
