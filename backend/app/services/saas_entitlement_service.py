"""
MediVora Phase 7 SaaS Entitlement & Usage Metering Service.
- Fail-open for SAFETY_CRITICAL_FEATURES regardless of subscription state.
- Fail-closed for commercial features when subscription is inactive.
- SELECT ... FOR UPDATE on usage_quotas for concurrency safety.
- Idempotent usage event recording by idempotency_key.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.models.saas_models import (
    SAFETY_CRITICAL_FEATURES,
    FeatureEntitlement,
    TenantSubscription,
    UsageEvent,
    UsageQuota,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


async def check_entitlement(
    db: AsyncSession,
    organization_id: str,
    feature_key: str,
) -> dict[str, Any]:
    """Check whether an organization is entitled to use a feature."""
    if feature_key in SAFETY_CRITICAL_FEATURES:
        return {
            "allowed": True,
            "feature_key": feature_key,
            "is_safety_critical": True,
            "reason": "SAFETY_CRITICAL_FAIL_OPEN",
        }

    sub_res = await db.execute(
        select(TenantSubscription)
        .where(
            TenantSubscription.organization_id == organization_id,
            TenantSubscription.status.in_(["TRIAL", "ACTIVE"]),
        )
        .order_by(TenantSubscription.created_at.desc())
        .limit(1)
    )
    sub = sub_res.scalars().first()
    if sub is None:
        return {
            "allowed": False,
            "feature_key": feature_key,
            "is_safety_critical": False,
            "reason": "NO_ACTIVE_SUBSCRIPTION",
        }

    ent_res = await db.execute(
        select(FeatureEntitlement).where(
            FeatureEntitlement.plan_id == sub.plan_id,
            FeatureEntitlement.feature_key == feature_key,
        )
    )
    ent = ent_res.scalars().first()
    if ent is None or not ent.is_enabled:
        return {
            "allowed": False,
            "feature_key": feature_key,
            "is_safety_critical": False,
            "reason": "FEATURE_NOT_IN_PLAN",
        }

    return {
        "allowed": True,
        "feature_key": feature_key,
        "is_safety_critical": False,
        "quota_value": ent.quota_value,
        "quota_period": ent.quota_period,
        "reason": "ENTITLED",
    }


async def check_quota(
    db: AsyncSession,
    organization_id: str,
    feature_key: str,
    *,
    increment: int = 0,
) -> dict[str, Any]:
    """Check (and optionally reserve) quota using SELECT ... FOR UPDATE."""
    res = await db.execute(
        select(UsageQuota)
        .where(
            UsageQuota.organization_id == organization_id,
            UsageQuota.feature_key == feature_key,
        )
        .order_by(UsageQuota.period_end.desc())
        .limit(1)
        .with_for_update()
    )
    quota = res.scalars().first()
    if quota is None:
        return {
            "allowed": True,
            "used_quantity": 0,
            "quota_limit": None,
            "remaining": None,
        }

    if quota.quota_limit is None:
        return {
            "allowed": True,
            "used_quantity": quota.used_quantity,
            "quota_limit": None,
            "remaining": None,
        }

    allowed = (quota.used_quantity + increment) <= quota.quota_limit
    remaining = max(0, quota.quota_limit - quota.used_quantity)
    return {
        "allowed": allowed,
        "used_quantity": quota.used_quantity,
        "quota_limit": quota.quota_limit,
        "remaining": remaining,
    }


async def record_usage_event(
    db: AsyncSession,
    *,
    organization_id: str,
    feature_key: str,
    quantity: int = 1,
    subscription_id: Optional[str] = None,
    unit: Optional[str] = None,
    period_start: Optional[datetime] = None,
    period_end: Optional[datetime] = None,
    idempotency_key: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> UsageEvent:
    """Record a metered usage event idempotently and increment usage_quotas."""
    if idempotency_key:
        existing_res = await db.execute(
            select(UsageEvent).where(UsageEvent.idempotency_key == idempotency_key)
        )
        existing = existing_res.scalars().first()
        if existing is not None:
            return existing

    now = _utcnow()
    p_start = period_start or now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    p_end = period_end or (p_start + timedelta(days=30))

    event = UsageEvent(
        id=_uuid(),
        organization_id=organization_id,
        subscription_id=subscription_id,
        feature_key=feature_key,
        quantity=quantity,
        unit=unit,
        period_start=p_start,
        period_end=p_end,
        idempotency_key=idempotency_key,
        metadata_=metadata,
        recorded_at=now,
    )
    db.add(event)

    quota_res = await db.execute(
        select(UsageQuota)
        .where(
            UsageQuota.organization_id == organization_id,
            UsageQuota.feature_key == feature_key,
        )
        .order_by(UsageQuota.period_end.desc())
        .limit(1)
        .with_for_update()
    )
    quota = quota_res.scalars().first()
    if quota is None:
        quota = UsageQuota(
            id=_uuid(),
            organization_id=organization_id,
            feature_key=feature_key,
            period_start=p_start,
            period_end=p_end,
            used_quantity=quantity,
        )
        db.add(quota)
    else:
        quota.used_quantity += quantity

    await db.commit()
    await db.refresh(event)
    return event
