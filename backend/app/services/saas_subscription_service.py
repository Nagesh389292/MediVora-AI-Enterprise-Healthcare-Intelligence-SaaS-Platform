"""
MediVora Phase 7 SaaS Subscription Lifecycle Service.
All state transitions are atomic and logged to subscription_events.
Clinical records are NEVER deleted on cancellation or expiration.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.models.saas_models import SubscriptionEvent, TenantSubscription


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


async def _record_event(
    db: AsyncSession,
    *,
    subscription_id: str,
    organization_id: str,
    event_type: str,
    from_status: Optional[str],
    to_status: str,
    actor_id: Optional[str],
    actor_type: str,
    details: Optional[dict[str, Any]] = None,
) -> None:
    db.add(
        SubscriptionEvent(
            id=_uuid(),
            subscription_id=subscription_id,
            organization_id=organization_id,
            event_type=event_type,
            from_status=from_status,
            to_status=to_status,
            actor_id=actor_id,
            actor_type=actor_type,
            details=details or {},
        )
    )


async def activate_subscription(
    db: AsyncSession,
    *,
    organization_id: str,
    plan_id: str,
    actor_id: Optional[str] = None,
    actor_type: str = "SYSTEM",
    billing_provider: Optional[str] = None,
    external_subscription_id: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    period_days: int = 30,
) -> TenantSubscription:
    """Activate a subscription for an organization (idempotent by idempotency_key)."""
    if idempotency_key:
        existing_res = await db.execute(
            select(TenantSubscription).where(
                TenantSubscription.idempotency_key == idempotency_key
            )
        )
        existing = existing_res.scalars().first()
        if existing is not None:
            return existing

    now = _utcnow()
    period_end = now + timedelta(days=period_days)
    sub = TenantSubscription(
        id=_uuid(),
        organization_id=organization_id,
        plan_id=plan_id,
        status="ACTIVE",
        current_period_start=now,
        current_period_end=period_end,
        billing_provider=billing_provider,
        external_subscription_id=external_subscription_id,
        idempotency_key=idempotency_key,
    )
    db.add(sub)
    await db.flush()

    await db.execute(
        text(
            "UPDATE organizations SET active_subscription_id = :sub_id, "
            "lifecycle_state = 'ACTIVE' WHERE id = :org_id"
        ),
        {"sub_id": sub.id, "org_id": organization_id},
    )
    await _record_event(
        db,
        subscription_id=sub.id,
        organization_id=organization_id,
        event_type="SUBSCRIPTION_ACTIVATED",
        from_status=None,
        to_status="ACTIVE",
        actor_id=actor_id,
        actor_type=actor_type,
        details={"plan_id": plan_id, "period_days": period_days},
    )
    await db.commit()
    await db.refresh(sub)
    return sub


async def mark_past_due(
    db: AsyncSession,
    subscription_id: str,
    *,
    actor_id: Optional[str] = None,
    actor_type: str = "SYSTEM",
    reason: Optional[str] = None,
) -> TenantSubscription:
    """Mark an active subscription as PAST_DUE."""
    res = await db.execute(
        select(TenantSubscription).where(TenantSubscription.id == subscription_id)
    )
    sub = res.scalars().first()
    if sub is None:
        raise ValueError(f"Subscription {subscription_id} not found")

    prev_status = sub.status
    sub.status = "PAST_DUE"
    await _record_event(
        db,
        subscription_id=sub.id,
        organization_id=sub.organization_id,
        event_type="SUBSCRIPTION_PAST_DUE",
        from_status=prev_status,
        to_status="PAST_DUE",
        actor_id=actor_id,
        actor_type=actor_type,
        details={"reason": reason},
    )
    await db.commit()
    await db.refresh(sub)
    return sub


async def cancel_subscription(
    db: AsyncSession,
    subscription_id: str,
    *,
    actor_id: Optional[str] = None,
    actor_type: str = "TENANT_ADMIN",
    reason: Optional[str] = None,
) -> TenantSubscription:
    """Cancel a subscription. Clinical records are NEVER auto-deleted."""
    res = await db.execute(
        select(TenantSubscription).where(TenantSubscription.id == subscription_id)
    )
    sub = res.scalars().first()
    if sub is None:
        raise ValueError(f"Subscription {subscription_id} not found")

    prev_status = sub.status
    sub.status = "CANCELLED"
    sub.cancelled_at = _utcnow()
    sub.cancel_reason = reason
    await _record_event(
        db,
        subscription_id=sub.id,
        organization_id=sub.organization_id,
        event_type="SUBSCRIPTION_CANCELLED",
        from_status=prev_status,
        to_status="CANCELLED",
        actor_id=actor_id,
        actor_type=actor_type,
        details={"reason": reason},
    )
    await db.commit()
    await db.refresh(sub)
    return sub


async def expire_subscription(
    db: AsyncSession,
    subscription_id: str,
    *,
    actor_id: Optional[str] = None,
    actor_type: str = "SYSTEM",
) -> TenantSubscription:
    """Expire a subscription. Clinical records are NEVER auto-deleted."""
    res = await db.execute(
        select(TenantSubscription).where(TenantSubscription.id == subscription_id)
    )
    sub = res.scalars().first()
    if sub is None:
        raise ValueError(f"Subscription {subscription_id} not found")

    prev_status = sub.status
    sub.status = "EXPIRED"
    await _record_event(
        db,
        subscription_id=sub.id,
        organization_id=sub.organization_id,
        event_type="SUBSCRIPTION_EXPIRED",
        from_status=prev_status,
        to_status="EXPIRED",
        actor_id=actor_id,
        actor_type=actor_type,
    )
    await db.commit()
    await db.refresh(sub)
    return sub


async def renew_subscription(
    db: AsyncSession,
    subscription_id: str,
    *,
    actor_id: Optional[str] = None,
    actor_type: str = "SYSTEM",
    period_days: int = 30,
) -> TenantSubscription:
    """Renew a subscription for a new billing period."""
    res = await db.execute(
        select(TenantSubscription).where(TenantSubscription.id == subscription_id)
    )
    sub = res.scalars().first()
    if sub is None:
        raise ValueError(f"Subscription {subscription_id} not found")

    prev_status = sub.status
    now = _utcnow()
    sub.status = "ACTIVE"
    sub.current_period_start = now
    sub.current_period_end = now + timedelta(days=period_days)
    await _record_event(
        db,
        subscription_id=sub.id,
        organization_id=sub.organization_id,
        event_type="SUBSCRIPTION_RENEWED",
        from_status=prev_status,
        to_status="ACTIVE",
        actor_id=actor_id,
        actor_type=actor_type,
        details={"period_days": period_days},
    )
    await db.commit()
    await db.refresh(sub)
    return sub
