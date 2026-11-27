"""Factory for resolving the configured billing provider."""

import os
from typing import Optional

from app.billing.mock_provider import MockBillingProvider
from app.billing.provider_interface import BillingProvider
from app.billing.stripe_adapter import StripeSandboxAdapter


def get_billing_provider(provider_name: Optional[str] = None) -> BillingProvider:
    """Return the configured BillingProvider ('mock' by default, or 'stripe' sandbox)."""
    selected = (provider_name or os.getenv("BILLING_PROVIDER", "mock")).strip().lower()
    if selected == "mock":
        secret = os.getenv("MOCK_BILLING_WEBHOOK_SECRET", "mock_webhook_secret_dev")
        return MockBillingProvider(webhook_secret=secret)
    if selected == "stripe":
        api_key = os.getenv("STRIPE_SANDBOX_API_KEY", "sk_test_medivora_sandbox")
        webhook_secret = os.getenv("STRIPE_WEBHOOK_SECRET", "whsec_medivora_sandbox")
        return StripeSandboxAdapter(api_key=api_key, webhook_secret=webhook_secret)
    raise ValueError(f"Unsupported billing provider: {selected}")
