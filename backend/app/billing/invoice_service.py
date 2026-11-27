"""Invoice service using integer minor currency units and ISO 4217 currency codes."""

from dataclasses import dataclass
from typing import Optional

from app.billing.provider_interface import BillingProvider, MonetaryAmount


@dataclass(frozen=True)
class InvoiceRecord:
    external_invoice_id: str
    organization_id: str
    amount_minor_units: int
    currency_code: str
    status: str
    provider: str
    description: str


class InvoiceService:
    """Creates and formats invoices without floating-point currency math."""

    def __init__(self, provider: BillingProvider) -> None:
        self._provider = provider

    async def issue_invoice(
        self,
        *,
        organization_id: str,
        external_customer_id: str,
        amount_minor_units: int,
        currency_code: str = "USD",
        description: Optional[str] = None,
    ) -> InvoiceRecord:
        """Issue an invoice via the configured billing provider."""
        amount = MonetaryAmount(
            amount_minor_units=amount_minor_units,
            currency_code=currency_code.upper(),
        )
        desc = description or f"MediVora AI subscription ({organization_id})"
        inv = await self._provider.create_invoice(
            external_customer_id=external_customer_id,
            amount=amount,
            description=desc,
        )
        return InvoiceRecord(
            external_invoice_id=inv.external_invoice_id,
            organization_id=organization_id,
            amount_minor_units=inv.amount.amount_minor_units,
            currency_code=inv.amount.currency_code,
            status=inv.status,
            provider=inv.provider,
            description=desc,
        )
