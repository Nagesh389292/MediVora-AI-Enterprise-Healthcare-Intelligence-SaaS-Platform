"""SaaS Platform Admin API (metadata & audit logs only; no patient clinical record access)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api.deps import require_roles
from app.core.database import get_db
from app.models.all_models import User
from app.models.saas_models import PlatformAuditLog

router = APIRouter(prefix="/admin", tags=["SaaS Platform Admin"])


@router.get("/audit-logs")
async def list_platform_audit_logs(
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["PLATFORM_SUPER_ADMIN"])),
) -> list[dict[str, Any]]:
    """List platform-level audit logs. PLATFORM_SUPER_ADMIN has no unrestricted patient record access."""
    res = await db.execute(
        select(PlatformAuditLog).order_by(PlatformAuditLog.created_at.desc()).limit(limit)
    )
    return [
        {
            "id": log.id,
            "actor_id": log.actor_id,
            "actor_role": log.actor_role,
            "action": log.action,
            "resource_type": log.resource_type,
            "resource_id": log.resource_id,
            "organization_id": log.organization_id,
            "created_at": log.created_at,
        }
        for log in res.scalars().all()
    ]
