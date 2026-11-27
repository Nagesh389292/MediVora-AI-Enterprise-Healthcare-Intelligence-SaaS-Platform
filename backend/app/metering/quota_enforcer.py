"""Row-locked quota enforcer with safety-critical feature bypass."""

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

SAFETY_CRITICAL_FEATURES = frozenset(
    {
        "emergency_triage",
        "break_glass_access",
        "clinical_safety_alert",
        "phi_audit_export",
    }
)


class QuotaExceededError(Exception):
    """Raised when an organization exceeds its allocated feature quota."""

    def __init__(self, organization_id: str, feature_key: str, used: int, limit: int) -> None:
        self.organization_id = organization_id
        self.feature_key = feature_key
        self.used = used
        self.limit = limit
        super().__init__(
            f"Quota exceeded for organization={organization_id} feature={feature_key} ({used}/{limit})"
        )


@dataclass(frozen=True)
class QuotaCheckResult:
    allowed: bool
    organization_id: str
    feature_key: str
    used_quantity: int
    quota_limit: int
    safety_bypass: bool = False


class QuotaEnforcer:
    """Enforces per-organization feature quotas using SELECT FOR UPDATE SKIP LOCKED."""

    async def check_and_consume(
        self,
        *,
        db: AsyncSession,
        organization_id: str,
        feature_key: str,
        quantity: int = 1,
    ) -> QuotaCheckResult:
        if quantity <= 0:
            raise ValueError("quantity must be positive")

        if feature_key in SAFETY_CRITICAL_FEATURES:
            return QuotaCheckResult(
                allowed=True,
                organization_id=organization_id,
                feature_key=feature_key,
                used_quantity=0,
                quota_limit=-1,
                safety_bypass=True,
            )

        now = datetime.now(timezone.utc)
        result = await db.execute(
            text(
                """
                SELECT id, used_quantity, quota_limit
                FROM usage_quotas
                WHERE organization_id = :org_id
                  AND feature_key = :feature_key
                  AND period_start <= :now
                  AND period_end >= :now
                ORDER BY period_start DESC
                LIMIT 1
                FOR UPDATE SKIP LOCKED
                """
            ),
            {
                "org_id": organization_id,
                "feature_key": feature_key,
                "now": now,
            },
        )
        row = result.first()
        if row is None:
            return QuotaCheckResult(
                allowed=True,
                organization_id=organization_id,
                feature_key=feature_key,
                used_quantity=0,
                quota_limit=-1,
                safety_bypass=False,
            )

        quota_id, used_quantity, quota_limit = str(row[0]), int(row[1]), int(row[2])
        if quota_limit >= 0 and (used_quantity + quantity) > quota_limit:
            raise QuotaExceededError(
                organization_id=organization_id,
                feature_key=feature_key,
                used=used_quantity,
                limit=quota_limit,
            )

        new_used = used_quantity + quantity
        await db.execute(
            text(
                """
                UPDATE usage_quotas
                SET used_quantity = :new_used, updated_at = :now
                WHERE id = :quota_id
                """
            ),
            {
                "new_used": new_used,
                "now": now,
                "quota_id": quota_id,
            },
        )
        await db.flush()

        return QuotaCheckResult(
            allowed=True,
            organization_id=organization_id,
            feature_key=feature_key,
            used_quantity=new_used,
            quota_limit=quota_limit,
            safety_bypass=False,
        )
