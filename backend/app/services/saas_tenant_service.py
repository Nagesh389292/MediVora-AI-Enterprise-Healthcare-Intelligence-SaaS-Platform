"""
MediVora Phase 7 SaaS Tenant Lifecycle Service.
Handles idempotent tenant registration, approval, suspension, reinstatement, and details.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.models.saas_models import PlatformAuditLog, TenantSubscription


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


async def _log_platform_audit(
    db: AsyncSession,
    *,
    actor_id: Optional[str],
    actor_role: str,
    action: str,
    resource_type: str,
    resource_id: Optional[str],
    organization_id: Optional[str],
    details: Optional[dict[str, Any]] = None,
) -> None:
    log = PlatformAuditLog(
        id=_uuid(),
        actor_id=actor_id,
        actor_role=actor_role,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        organization_id=organization_id,
        details=details or {},
    )
    db.add(log)


async def register_tenant(
    db: AsyncSession,
    *,
    name: str,
    contact_email: str,
    license_number: Optional[str] = None,
    contact_phone: Optional[str] = None,
    country_code: Optional[str] = None,
    timezone_name: Optional[str] = None,
    actor_id: Optional[str] = None,
) -> dict[str, Any]:
    """Register a new tenant organization idempotently by contact_email."""
    existing = await db.execute(
        text(
            "SELECT id, name, lifecycle_state, contact_email, license_number, "
            "onboarding_submitted_at FROM organizations WHERE contact_email = :email LIMIT 1"
        ),
        {"email": contact_email},
    )
    row = existing.mappings().first()
    if row is not None:
        return dict(row) | {"idempotent_replay": True}

    org_id = _uuid()
    now = _utcnow()
    await db.execute(
        text(
            "INSERT INTO organizations "
            "(id, name, license_number, created_at, lifecycle_state, contact_email, "
            "contact_phone, country_code, timezone, onboarding_submitted_at) "
            "VALUES (:id, :name, :license_number, :created_at, :lifecycle_state, "
            ":contact_email, :contact_phone, :country_code, :timezone, :submitted_at)"
        ),
        {
            "id": org_id,
            "name": name,
            "license_number": license_number,
            "created_at": now,
            "lifecycle_state": "PENDING_REVIEW",
            "contact_email": contact_email,
            "contact_phone": contact_phone,
            "country_code": country_code,
            "timezone": timezone_name,
            "submitted_at": now,
        },
    )
    await _log_platform_audit(
        db,
        actor_id=actor_id,
        actor_role="TENANT_APPLICANT",
        action="TENANT_REGISTERED",
        resource_type="ORGANIZATION",
        resource_id=org_id,
        organization_id=org_id,
        details={"contact_email": contact_email, "name": name},
    )
    await db.commit()
    return {
        "id": org_id,
        "name": name,
        "lifecycle_state": "PENDING_REVIEW",
        "contact_email": contact_email,
        "license_number": license_number,
        "onboarding_submitted_at": now,
        "idempotent_replay": False,
    }


async def approve_tenant(
    db: AsyncSession,
    organization_id: str,
    *,
    actor_id: Optional[str],
    actor_role: str = "PLATFORM_SUPER_ADMIN",
    trial_days: int = 30,
) -> dict[str, Any]:
    """Approve a pending tenant and transition it to TRIAL."""
    now = _utcnow()
    trial_expires = now + timedelta(days=trial_days)
    res = await db.execute(
        text(
            "UPDATE organizations SET lifecycle_state = 'TRIAL', "
            "onboarding_approved_at = :approved_at, trial_expires_at = :trial_expires "
            "WHERE id = :org_id RETURNING id, name, lifecycle_state, onboarding_approved_at, trial_expires_at"
        ),
        {"approved_at": now, "trial_expires": trial_expires, "org_id": organization_id},
    )
    row = res.mappings().first()
    if row is None:
        raise ValueError(f"Organization {organization_id} not found")

    await _log_platform_audit(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="TENANT_APPROVED",
        resource_type="ORGANIZATION",
        resource_id=organization_id,
        organization_id=organization_id,
        details={"trial_days": trial_days},
    )
    await db.commit()
    return dict(row)


async def suspend_tenant(
    db: AsyncSession,
    organization_id: str,
    *,
    actor_id: Optional[str],
    actor_role: str = "PLATFORM_SUPER_ADMIN",
    reason: Optional[str] = None,
) -> dict[str, Any]:
    """Suspend a tenant organization without deleting clinical data."""
    res = await db.execute(
        text(
            "UPDATE organizations SET lifecycle_state = 'SUSPENDED' "
            "WHERE id = :org_id RETURNING id, name, lifecycle_state"
        ),
        {"org_id": organization_id},
    )
    row = res.mappings().first()
    if row is None:
        raise ValueError(f"Organization {organization_id} not found")

    await _log_platform_audit(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="TENANT_SUSPENDED",
        resource_type="ORGANIZATION",
        resource_id=organization_id,
        organization_id=organization_id,
        details={"reason": reason},
    )
    await db.commit()
    return dict(row)


async def reinstate_tenant(
    db: AsyncSession,
    organization_id: str,
    *,
    actor_id: Optional[str],
    actor_role: str = "PLATFORM_SUPER_ADMIN",
    target_state: str = "ACTIVE",
) -> dict[str, Any]:
    """Reinstate a suspended tenant organization."""
    if target_state not in {"ACTIVE", "TRIAL"}:
        raise ValueError(f"Invalid target_state: {target_state}")
    res = await db.execute(
        text(
            "UPDATE organizations SET lifecycle_state = :target_state "
            "WHERE id = :org_id RETURNING id, name, lifecycle_state"
        ),
        {"target_state": target_state, "org_id": organization_id},
    )
    row = res.mappings().first()
    if row is None:
        raise ValueError(f"Organization {organization_id} not found")

    await _log_platform_audit(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="TENANT_REINSTATED",
        resource_type="ORGANIZATION",
        resource_id=organization_id,
        organization_id=organization_id,
        details={"target_state": target_state},
    )
    await db.commit()
    return dict(row)


async def get_tenant_details(db: AsyncSession, organization_id: str) -> Optional[dict[str, Any]]:
    """Fetch tenant metadata and active subscription summary."""
    res = await db.execute(
        text(
            "SELECT id, name, license_number, lifecycle_state, contact_email, "
            "contact_phone, country_code, timezone, onboarding_submitted_at, "
            "onboarding_approved_at, trial_expires_at, active_subscription_id, created_at "
            "FROM organizations WHERE id = :org_id LIMIT 1"
        ),
        {"org_id": organization_id},
    )
    row = res.mappings().first()
    if row is None:
        return None
    data = dict(row)
    sub_res = await db.execute(
        select(TenantSubscription)
        .where(TenantSubscription.organization_id == organization_id)
        .order_by(TenantSubscription.created_at.desc())
        .limit(1)
    )
    sub = sub_res.scalars().first()
    data["subscription"] = (
        {
            "id": sub.id,
            "plan_id": sub.plan_id,
            "status": sub.status,
            "current_period_start": sub.current_period_start,
            "current_period_end": sub.current_period_end,
        }
        if sub
        else None
    )
    return data
