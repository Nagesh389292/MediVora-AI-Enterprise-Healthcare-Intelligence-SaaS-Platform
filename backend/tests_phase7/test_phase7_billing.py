"""Phase 7 tests: MockBillingProvider, webhook idempotency, signature validation, and invoicing."""
from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.invoice_service import InvoiceService
from app.billing.mock_provider import MockBillingProvider
from app.billing.webhook_processor import WebhookProcessor
from app.services import saas_tenant_service


@pytest.mark.asyncio
async def test_mock_billing_provider_and_invoice_minor_units(
    db_session: AsyncSession,
    seed_plan: Any,
) -> None:
    await seed_plan(price_minor_units=49900)
    email = f"bill-{uuid.uuid4().hex[:8]}@example.com"
    reg = await saas_tenant_service.register_tenant(
        db_session,
        name="Billing Clinic",
        contact_email=email,
    )
    org_id = reg["id"]

    provider = MockBillingProvider()
    customer = await provider.create_customer(
        organization_id=org_id,
        email=email,
        name="Billing Clinic",
    )
    assert customer.external_customer_id.startswith("mock_cus_")

    invoice_svc = InvoiceService(provider=provider)
    inv = await invoice_svc.issue_invoice(
        organization_id=org_id,
        external_customer_id=customer.external_customer_id,
        amount_minor_units=49900,
        currency_code="INR",
    )
    assert inv.amount_minor_units == 49900
    assert inv.currency_code == "INR"
    assert inv.external_invoice_id.startswith("mock_inv_")


@pytest.mark.asyncio
async def test_webhook_processor_idempotency_and_invalid_signature(
    db_session: AsyncSession,
    seed_plan: Any,
) -> None:
    await seed_plan()
    reg = await saas_tenant_service.register_tenant(
        db_session,
        name="Webhook Clinic",
        contact_email=f"wh-{uuid.uuid4().hex[:8]}@example.com",
    )
    org_id = reg["id"]

    provider = MockBillingProvider()
    processor = WebhookProcessor(provider=provider)

    payload_dict = {
        "id": f"evt_{uuid.uuid4().hex}",
        "type": "payment.succeeded",
        "organization_id": org_id,
        "data": {
            "organization_id": org_id,
            "amount_minor_units": 9900,
            "currency_code": "INR",
        },
    }
    raw_body = json.dumps(payload_dict).encode("utf-8")
    import hashlib, hmac
    valid_sig = hmac.new(b"mock_webhook_secret_dev", raw_body, hashlib.sha256).hexdigest()

    res1 = await processor.process_webhook(
        db=db_session, raw_body=raw_body, signature_header=valid_sig
    )
    res2 = await processor.process_webhook(
        db=db_session, raw_body=raw_body, signature_header=valid_sig
    )
    assert res1.payment_event_id == res2.payment_event_id

    with pytest.raises(PermissionError, match="(?i)signature"):
        await processor.process_webhook(
            db=db_session, raw_body=raw_body, signature_header="invalid_sig"
        )
