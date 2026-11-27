"""Deterministic mock billing provider for synthetic workflow validation."""

import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from app.billing.provider_interface import (
    BillingCustomer,
    BillingInvoice,
    BillingProvider,
    BillingSubscription,
    BillingWebhookEvent,
    MonetaryAmount,
)


class MockBillingProvider(BillingProvider):
    """Deterministic in-memory/stateless billing provider (no external network calls)."""

    provider_name = "mock"

    def __init__(self, webhook_secret: str = "mock_webhook_secret_dev") -> None:
        self._webhook_secret = webhook_secret

    @staticmethod
    def _deterministic_id(prefix: str, seed: str) -> str:
        digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]
        return f"{prefix}_{digest}"

    async def create_customer(
        self,
        *,
        organization_id: str,
        email: str,
        name: Optional[str] = None,
    ) -> BillingCustomer:
        cid = self._deterministic_id("mock_cus", f"{organization_id}:{email}")
        return BillingCustomer(
            external_customer_id=cid,
            organization_id=organization_id,
            email=email,
            provider=self.provider_name,
        )

    async def create_subscription(
        self,
        *,
        external_customer_id: str,
        plan_code: str,
        trial_days: int = 0,
    ) -> BillingSubscription:
        now = datetime.now(timezone.utc)
        sid = self._deterministic_id("mock_sub", f"{external_customer_id}:{plan_code}")
        status = "trialing" if trial_days > 0 else "active"
        return BillingSubscription(
            external_subscription_id=sid,
            external_customer_id=external_customer_id,
            plan_code=plan_code,
            status=status,
            provider=self.provider_name,
            current_period_start=now,
            current_period_end=now + timedelta(days=30),
        )

    async def cancel_subscription(
        self,
        *,
        external_subscription_id: str,
        immediate: bool = False,
    ) -> BillingSubscription:
        return BillingSubscription(
            external_subscription_id=external_subscription_id,
            external_customer_id="mock_cus_unknown",
            plan_code="unknown",
            status="canceled" if immediate else "cancel_at_period_end",
            provider=self.provider_name,
        )

    async def create_invoice(
        self,
        *,
        external_customer_id: str,
        amount: MonetaryAmount,
        description: str,
    ) -> BillingInvoice:
        iid = self._deterministic_id(
            "mock_inv",
            f"{external_customer_id}:{amount.amount_minor_units}:{amount.currency_code}:{description}",
        )
        return BillingInvoice(
            external_invoice_id=iid,
            external_customer_id=external_customer_id,
            amount=amount,
            status="open",
            provider=self.provider_name,
        )

    def sign_payload(self, payload: bytes) -> str:
        """Helper for tests/synthetic workflows to generate a valid mock signature."""
        return hmac.new(
            self._webhook_secret.encode("utf-8"),
            payload,
            hashlib.sha256,
        ).hexdigest()

    def verify_webhook_signature(
        self,
        *,
        payload: bytes,
        signature_header: str,
    ) -> bool:
        if not signature_header:
            return False
        expected = self.sign_payload(payload)
        return hmac.compare_digest(expected, signature_header.strip())

    def parse_webhook_event(self, payload: Dict[str, Any]) -> BillingWebhookEvent:
        data_obj = payload.get("data", {}).get("object", {}) if isinstance(payload.get("data"), dict) else {}
        metadata = data_obj.get("metadata", {}) if isinstance(data_obj.get("metadata"), dict) else {}
        amount_raw = data_obj.get("amount_paid") or data_obj.get("amount_due") or payload.get("amount_minor_units") or 0
        currency = str(data_obj.get("currency") or payload.get("currency_code") or "USD").upper()
        return BillingWebhookEvent(
            external_event_id=str(payload.get("id") or payload.get("external_event_id") or ""),
            event_type=str(payload.get("type") or payload.get("event_type") or "unknown"),
            provider=self.provider_name,
            organization_id=metadata.get("organization_id") or payload.get("organization_id"),
            invoice_id=data_obj.get("id") or payload.get("invoice_id"),
            amount_minor_units=int(amount_raw),
            currency_code=currency,
            status=str(payload.get("status") or "processed"),
            raw_payload=payload,
        )
