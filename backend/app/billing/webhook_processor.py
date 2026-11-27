"""Idempotent billing webhook processor with PCI-DSS payload sanitization."""

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.provider_interface import BillingProvider, BillingWebhookEvent

_FORBIDDEN_PCI_KEYS = frozenset(
    {"card_number", "pan", "cvv", "cvc", "security_code", "track_data"}
)


@dataclass(frozen=True)
class WebhookProcessingResult:
    external_event_id: str
    event_type: str
    provider: str
    status: str  # "processed" | "duplicate"
    payment_event_id: Optional[str] = None


def _sanitize_pci_payload(obj: Any) -> Any:
    """Recursively strip any raw card/PAN fields before persistence or logging."""
    if isinstance(obj, dict):
        return {
            k: ("[REDACTED_PCI]" if k.lower() in _FORBIDDEN_PCI_KEYS else _sanitize_pci_payload(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_sanitize_pci_payload(item) for item in obj]
    return obj


class WebhookProcessor:
    """Verifies, deduplicates, and persists billing webhook events."""

    def __init__(self, provider: BillingProvider) -> None:
        self._provider = provider

    async def process_webhook(
        self,
        *,
        db: AsyncSession,
        raw_body: bytes,
        signature_header: str,
    ) -> WebhookProcessingResult:
        """Verify signature, deduplicate by external_event_id, and record in payment_events."""
        if not self._provider.verify_webhook_signature(
            payload=raw_body,
            signature_header=signature_header,
        ):
            raise PermissionError("Invalid webhook signature")

        payload_dict: Dict[str, Any] = json.loads(raw_body.decode("utf-8"))
        event: BillingWebhookEvent = self._provider.parse_webhook_event(payload_dict)
        if not event.external_event_id:
            raise ValueError("Webhook payload missing external_event_id")
        if not event.organization_id:
            raise ValueError("Webhook payload missing organization_id")

        # Bind PostgreSQL RLS tenant context after signature verification
        await db.execute(
            text("SELECT set_config('app.current_organization_id', :org_id, true)"),
            {"org_id": event.organization_id},
        )

        existing = await db.execute(
            text("SELECT id FROM payment_events WHERE external_event_id = :ext_id LIMIT 1"),
            {"ext_id": event.external_event_id},
        )
        row = existing.first()
        if row is not None:
            return WebhookProcessingResult(
                external_event_id=event.external_event_id,
                event_type=event.event_type,
                provider=event.provider,
                status="duplicate",
                payment_event_id=str(row[0]),
            )

        payment_event_id = str(uuid.uuid4())
        sanitized_payload = _sanitize_pci_payload(event.raw_payload)
        now = datetime.now(timezone.utc)

        await db.execute(
            text(
                """
                INSERT INTO payment_events (
                    id, organization_id, invoice_id, provider, event_type,
                    external_event_id, amount_minor_units, currency_code,
                    status, raw_payload, processed_at, created_at
                ) VALUES (
                    :id, :organization_id, :invoice_id, :provider, :event_type,
                    :external_event_id, :amount_minor_units, :currency_code,
                    :status, CAST(:raw_payload AS json), :processed_at, :created_at
                )
                """
            ),
            {
                "id": payment_event_id,
                "organization_id": event.organization_id,
                "invoice_id": event.invoice_id,
                "provider": event.provider,
                "event_type": event.event_type,
                "external_event_id": event.external_event_id,
                "amount_minor_units": event.amount_minor_units,
                "currency_code": event.currency_code,
                "status": "processed",
                "raw_payload": json.dumps(sanitized_payload),
                "processed_at": now,
                "created_at": now,
            },
        )
        await db.flush()

        return WebhookProcessingResult(
            external_event_id=event.external_event_id,
            event_type=event.event_type,
            provider=event.provider,
            status="processed",
            payment_event_id=payment_event_id,
        )
