"""Abstract billing provider interface and PCI-DSS-safe domain types."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Optional


@dataclass(frozen=True)
class MonetaryAmount:
    """Monetary value represented strictly in integer minor currency units + ISO 4217."""

    amount_minor_units: int
    currency_code: str = "USD"

    def __post_init__(self) -> None:
        if not isinstance(self.amount_minor_units, int) or isinstance(self.amount_minor_units, bool):
            raise ValueError("amount_minor_units must be an integer")
        if self.amount_minor_units < 0:
            raise ValueError("amount_minor_units cannot be negative")
        if len(self.currency_code) != 3 or not self.currency_code.isalpha():
            raise ValueError("currency_code must be a 3-letter ISO 4217 code")


@dataclass(frozen=True)
class BillingCustomer:
    external_customer_id: str
    organization_id: str
    email: str
    provider: str


@dataclass(frozen=True)
class BillingSubscription:
    external_subscription_id: str
    external_customer_id: str
    plan_code: str
    status: str
    provider: str
    current_period_start: Optional[datetime] = None
    current_period_end: Optional[datetime] = None


@dataclass(frozen=True)
class BillingInvoice:
    external_invoice_id: str
    external_customer_id: str
    amount: MonetaryAmount
    status: str
    provider: str


@dataclass(frozen=True)
class BillingWebhookEvent:
    external_event_id: str
    event_type: str
    provider: str
    organization_id: Optional[str] = None
    invoice_id: Optional[str] = None
    amount_minor_units: int = 0
    currency_code: str = "USD"
    status: str = "received"
    raw_payload: Dict[str, Any] = field(default_factory=dict)


class BillingProvider(ABC):
    """Provider-agnostic billing interface (synthetic/sandbox only in Phase 7)."""

    provider_name: str

    @abstractmethod
    async def create_customer(
        self,
        *,
        organization_id: str,
        email: str,
        name: Optional[str] = None,
    ) -> BillingCustomer:
        """Create a customer record in the billing provider."""

    @abstractmethod
    async def create_subscription(
        self,
        *,
        external_customer_id: str,
        plan_code: str,
        trial_days: int = 0,
    ) -> BillingSubscription:
        """Create a subscription for an existing customer."""

    @abstractmethod
    async def cancel_subscription(
        self,
        *,
        external_subscription_id: str,
        immediate: bool = False,
    ) -> BillingSubscription:
        """Cancel an active subscription."""

    @abstractmethod
    async def create_invoice(
        self,
        *,
        external_customer_id: str,
        amount: MonetaryAmount,
        description: str,
    ) -> BillingInvoice:
        """Create a draft/open invoice in minor currency units."""

    @abstractmethod
    def verify_webhook_signature(
        self,
        *,
        payload: bytes,
        signature_header: str,
    ) -> bool:
        """Verify incoming webhook HMAC signature."""

    @abstractmethod
    def parse_webhook_event(self, payload: Dict[str, Any]) -> BillingWebhookEvent:
        """Normalize provider webhook payload into a BillingWebhookEvent."""
