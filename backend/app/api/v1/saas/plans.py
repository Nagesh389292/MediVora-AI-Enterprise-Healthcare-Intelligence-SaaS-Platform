"""SaaS Subscription Plans API."""
from __future__ import annotations

import uuid
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api.deps import require_roles
from app.core.database import get_db
from app.models.all_models import User
from app.models.saas_models import PlanVersion, SubscriptionPlan

router = APIRouter(prefix="/plans", tags=["SaaS Plans"])


class PlanCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    display_name: str = Field(..., min_length=2, max_length=200)
    tier: str = Field(..., min_length=2, max_length=50)
    price_minor_units: int = Field(default=0, ge=0)
    currency_code: str = Field(default="USD", min_length=3, max_length=3)
    billing_interval: str = Field(default="MONTHLY")
    trial_days: int = Field(default=30, ge=0)
    max_users: Optional[int] = None
    max_patients: Optional[int] = None
    max_api_calls_per_month: Optional[int] = None
    max_storage_gb: Optional[int] = None
    max_ai_inferences_per_month: Optional[int] = None
    features: dict[str, Any] = Field(default_factory=dict)


@router.get("")
async def list_plans(
    active_only: bool = True,
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(SubscriptionPlan)
    if active_only:
        stmt = stmt.where(SubscriptionPlan.is_active.is_(True))
    res = await db.execute(stmt.order_by(SubscriptionPlan.price_minor_units.asc()))
    plans = res.scalars().all()
    return [
        {
            "id": p.id,
            "name": p.name,
            "display_name": p.display_name,
            "tier": p.tier,
            "is_active": p.is_active,
            "price_minor_units": p.price_minor_units,
            "currency_code": p.currency_code,
            "billing_interval": p.billing_interval,
            "trial_days": p.trial_days,
            "features": p.features,
        }
        for p in plans
    ]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_plan(
    payload: PlanCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["PLATFORM_SUPER_ADMIN", "ADMIN"])),
) -> dict[str, Any]:
    plan = SubscriptionPlan(
        id=str(uuid.uuid4()),
        name=payload.name,
        display_name=payload.display_name,
        tier=payload.tier,
        price_minor_units=payload.price_minor_units,
        currency_code=payload.currency_code.upper(),
        billing_interval=payload.billing_interval,
        trial_days=payload.trial_days,
        max_users=payload.max_users,
        max_patients=payload.max_patients,
        max_api_calls_per_month=payload.max_api_calls_per_month,
        max_storage_gb=payload.max_storage_gb,
        max_ai_inferences_per_month=payload.max_ai_inferences_per_month,
        features=payload.features,
    )
    db.add(plan)
    await db.flush()
    db.add(
        PlanVersion(
            id=str(uuid.uuid4()),
            plan_id=plan.id,
            version_number=1,
            snapshot=payload.model_dump(),
            changed_by=current_user.id,
        )
    )
    await db.commit()
    return {"id": plan.id, "name": plan.name, "tier": plan.tier}


@router.get("/{plan_id}")
async def get_plan(
    plan_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(select(SubscriptionPlan).where(SubscriptionPlan.id == plan_id))
    plan = res.scalars().first()
    if plan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found")
    return {
        "id": plan.id,
        "name": plan.name,
        "display_name": plan.display_name,
        "tier": plan.tier,
        "price_minor_units": plan.price_minor_units,
        "currency_code": plan.currency_code,
        "billing_interval": plan.billing_interval,
        "features": plan.features,
    }
