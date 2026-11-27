"""SaaS Subscriptions API."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.database import get_db
from app.models.all_models import User
from app.services import saas_subscription_service

router = APIRouter(prefix="/subscriptions", tags=["SaaS Subscriptions"])


class SubscriptionActivateRequest(BaseModel):
    organization_id: str
    plan_id: str
    billing_provider: Optional[str] = None
    external_subscription_id: Optional[str] = None
    idempotency_key: Optional[str] = None
    period_days: int = Field(default=30, ge=1)


class SubscriptionReasonRequest(BaseModel):
    reason: Optional[str] = None


class SubscriptionRenewRequest(BaseModel):
    period_days: int = Field(default=30, ge=1)


@router.post("/activate", status_code=status.HTTP_201_CREATED)
async def activate_subscription(
    payload: SubscriptionActivateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["PLATFORM_SUPER_ADMIN", "ADMIN"])),
) -> dict[str, Any]:
    sub = await saas_subscription_service.activate_subscription(
        db,
        organization_id=payload.organization_id,
        plan_id=payload.plan_id,
        actor_id=current_user.id,
        actor_type=current_user.role,
        billing_provider=payload.billing_provider,
        external_subscription_id=payload.external_subscription_id,
        idempotency_key=payload.idempotency_key,
        period_days=payload.period_days,
    )
    return {"id": sub.id, "organization_id": sub.organization_id, "status": sub.status}


@router.post("/{subscription_id}/past-due")
async def mark_past_due(
    subscription_id: str,
    payload: SubscriptionReasonRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["PLATFORM_SUPER_ADMIN", "ADMIN"])),
) -> dict[str, Any]:
    try:
        sub = await saas_subscription_service.mark_past_due(
            db, subscription_id, actor_id=current_user.id, actor_type=current_user.role, reason=payload.reason
        )
        return {"id": sub.id, "status": sub.status}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{subscription_id}/cancel")
async def cancel_subscription(
    subscription_id: str,
    payload: SubscriptionReasonRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["PLATFORM_SUPER_ADMIN", "ADMIN"])),
) -> dict[str, Any]:
    try:
        sub = await saas_subscription_service.cancel_subscription(
            db, subscription_id, actor_id=current_user.id, actor_type=current_user.role, reason=payload.reason
        )
        return {"id": sub.id, "status": sub.status, "cancelled_at": sub.cancelled_at}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{subscription_id}/expire")
async def expire_subscription(
    subscription_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["PLATFORM_SUPER_ADMIN", "ADMIN"])),
) -> dict[str, Any]:
    try:
        sub = await saas_subscription_service.expire_subscription(
            db, subscription_id, actor_id=current_user.id, actor_type=current_user.role
        )
        return {"id": sub.id, "status": sub.status}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{subscription_id}/renew")
async def renew_subscription(
    subscription_id: str,
    payload: SubscriptionRenewRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["PLATFORM_SUPER_ADMIN", "ADMIN"])),
) -> dict[str, Any]:
    try:
        sub = await saas_subscription_service.renew_subscription(
            db,
            subscription_id,
            actor_id=current_user.id,
            actor_type=current_user.role,
            period_days=payload.period_days,
        )
        return {"id": sub.id, "status": sub.status, "current_period_end": sub.current_period_end}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
