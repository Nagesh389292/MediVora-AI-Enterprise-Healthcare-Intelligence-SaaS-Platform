"""Idempotent usage event recording service."""

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class UsageRecordResult:
    usage_event_id: str
    organization_id: str
    feature_key: str
    quantity: int
    status: str  # "recorded" | "duplicate"


class MeteringService:
    """Records metered usage events into `usage_events` with idempotency."""

    async def record_usage(
        self,
        *,
        db: AsyncSession,
        organization_id: str,
        feature_key: str,
        quantity: int = 1,
        unit: str = "count",
        subscription_id: Optional[str] = None,
        period_start: Optional[datetime] = None,
        period_end: Optional[datetime] = None,
        idempotency_key: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> UsageRecordResult:
        if quantity <= 0:
            raise ValueError("quantity must be positive")

        if idempotency_key:
            existing = await db.execute(
                text("SELECT id FROM usage_events WHERE idempotency_key = :ikey LIMIT 1"),
                {"ikey": idempotency_key},
            )
            row = existing.first()
            if row is not None:
                return UsageRecordResult(
                    usage_event_id=str(row[0]),
                    organization_id=organization_id,
                    feature_key=feature_key,
                    quantity=quantity,
                    status="duplicate",
                )

        now = datetime.now(timezone.utc)
        event_id = str(uuid.uuid4())
        await db.execute(
            text(
                """
                INSERT INTO usage_events (
                    id, organization_id, subscription_id, feature_key,
                    quantity, unit, period_start, period_end,
                    idempotency_key, metadata, recorded_at
                ) VALUES (
                    :id, :organization_id, :subscription_id, :feature_key,
                    :quantity, :unit, :period_start, :period_end,
                    :idempotency_key, CAST(:metadata AS json), :recorded_at
                )
                """
            ),
            {
                "id": event_id,
                "organization_id": organization_id,
                "subscription_id": subscription_id,
                "feature_key": feature_key,
                "quantity": quantity,
                "unit": unit,
                "period_start": period_start or now,
                "period_end": period_end or now,
                "idempotency_key": idempotency_key,
                "metadata": json.dumps(metadata or {}),
                "recorded_at": now,
            },
        )
        await db.flush()

        return UsageRecordResult(
            usage_event_id=event_id,
            organization_id=organization_id,
            feature_key=feature_key,
            quantity=quantity,
            status="recorded",
        )
