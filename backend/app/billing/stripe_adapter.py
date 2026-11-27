"""Stripe sandbox adapter (SYNTHETIC_WORKFLOW_VALIDATION_ONLY)."""

import hashlib
import hmac
import time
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


class StripeSandboxAdapter(BillingProvider):
    """Stripe sandbox-only adapter; refuses live keys to prevent real charges."""

    provider_name = "stripe"

    def __init__(
        self,
        api_key: str = "sk_test_medivora_sandbox",
        webhook_secret: str = "whsec_medivora_sandbox",
        tolerance_seconds: int = 300,
    ) -> None:
        if api_key.startswith("sk_live_"):
            raise ValueError("Live Stripe keys are forbidden in SYNTHETIC_WORKFLOW_VALIDATION_ONLY mode")
        self._api_key = api_key
        self._webhook_secret = webhook_secret
        self._tolerance_seconds = tolerance_seconds

    @staticmethod
    def _sandbox_id(prefix: str, seed: str) -> str:
        digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:14]
        return f"{prefix}_test_{digest}"

    async def create_customer(
        self,
        *,
        organization_id: str,
        email: str,
        name: Optional[str] = None,
    ) -> BillingCustomer:
        cid = self._sandbox_id("cus", f"{organization_id}:{email}")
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
        sid = self._sandbox_id("sub", f"{external_customer_id}:{plan_code}")
        return BillingSubscription(
            external_subscription_id=sid,
            external_customer_id=external_customer_id,
            plan_code=plan_code,
            status="trialing" if trial_days > 0 else "active",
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
            external_customer_id="cus_test_unknown",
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
        iid = self._sandbox_id(
            "in",
            f"{external_customer_id}:{amount.amount_minor_units}:{amount.currency_code}:{description}",
        )
        return BillingInvoice(
            external_invoice_id=iid,
            external_customer_id=external_customer_id,
            amount=amount,
            status="open",
            provider=self.provider_name,
        )

    def verify_webhook_signature(
        self,
        *,
        payload: bytes,
        signature_header: str,
    ) -> bool:
        """Verify Stripe-Signature header (`t=<ts>,v1=<hmac_sha256>`)."""
        if not signature_header:
            return False

        parts: Dict[str, str] = {}
        for item in signature_header.split(","):
            if "=" in item:
                k, v = item.split("=", 1)
                parts[k.strip()] = v.strip()

        timestamp_str = parts.get("t")
        v1_sig = parts.get("v1")
        if not timestamp_str or not v1_sig:
            return False

        try:
            timestamp = int(timestamp_str)
        except ValueError:
            return False

        if abs(int(time.time()) - timestamp) > self._tolerance_seconds:
            return False

        signed_payload = f"{timestamp}.{payload.decode('utf-8')}".encode("utf-8")
        expected = hmac.new(
            self._webhook_secret.encode("utf-8"),
            signed_payload,
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, v1_sig)

    def parse_webhook_event(self, payload: Dict[str, Any]) -> BillingWebhookEvent:
        data_obj = payload.get("data", {}).get("object", {}) if isinstance(payload.get("data"), dict) else {}
        metadata = data_obj.get("metadata", {}) if isinstance(data_obj.get("metadata"), dict) else {}
        amount_raw = data_obj.get("amount_paid") or data_obj.get("amount_due") or 0
        currency = str(data_obj.get("currency") or "usd").upper()
        return BillingWebhookEvent(
            external_event_id=str(payload.get("id") or ""),
            event_type=str(payload.get("type") or "unknown"),
            provider=self.provider_name,
            organization_id=metadata.get("organization_id"),
            invoice_id=data_obj.get("id"),
            amount_minor_units=int(amount_raw),
            currency_code=currency,
            status="processed",
            raw_payload=payload,
        )
