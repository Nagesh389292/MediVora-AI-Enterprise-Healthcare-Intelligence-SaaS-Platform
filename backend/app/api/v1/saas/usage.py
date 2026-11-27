"""SaaS Usage Metering & Quotas API."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.all_models import User
from app.services import saas_entitlement_service

router = APIRouter(prefix="/usage", tags=["SaaS Usage"])


class UsageRecordRequest(BaseModel):
    organization_id: str
    feature_key: str
    quantity: int = Field(default=1, ge=1)
    unit: Optional[str] = None
    idempotency_key: Optional[str] = None


@router.post("/record", status_code=status.HTTP_201_CREATED)
async def record_usage(
    payload: UsageRecordRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    if current_user.role != "PLATFORM_SUPER_ADMIN" and current_user.organization_id != payload.organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant access denied")
    event = await saas_entitlement_service.record_usage_event(
        db,
        organization_id=payload.organization_id,
        feature_key=payload.feature_key,
        quantity=payload.quantity,
        unit=payload.unit,
        idempotency_key=payload.idempotency_key,
    )
    return {"id": event.id, "feature_key": event.feature_key, "quantity": event.quantity}


@router.get("/quota/{organization_id}/{feature_key}")
async def get_quota(
    organization_id: str,
    feature_key: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    if current_user.role != "PLATFORM_SUPER_ADMIN" and current_user.organization_id != organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant access denied")
    return await saas_entitlement_service.check_quota(db, organization_id, feature_key)
