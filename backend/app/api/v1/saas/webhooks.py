"""SaaS billing webhook ingestion endpoint (synthetic/sandbox only)."""

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.provider_factory import get_billing_provider
from app.billing.webhook_processor import WebhookProcessor
from app.core.database import get_db

router = APIRouter(prefix="/webhooks", tags=["saas-webhooks"])


class WebhookAckResponse(BaseModel):
    external_event_id: str
    event_type: str
    provider: str
    status: str
    payment_event_id: str | None = None


@router.post(
    "/billing/{provider}",
    response_model=WebhookAckResponse,
    status_code=status.HTTP_200_OK,
    summary="Ingest idempotent billing provider webhook",
)
async def ingest_billing_webhook(
    provider: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    stripe_signature: str | None = Header(default=None, alias="Stripe-Signature"),
    mock_signature: str | None = Header(default=None, alias="X-Mock-Signature"),
) -> WebhookAckResponse:
    """Verify webhook signature, deduplicate by external_event_id, and persist event."""
    try:
        billing_provider = get_billing_provider(provider)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    signature = stripe_signature if provider.lower() == "stripe" else (mock_signature or "")
    raw_body = await request.body()
    processor = WebhookProcessor(billing_provider)

    try:
        result = await processor.process_webhook(
            db=db,
            raw_body=raw_body,
            signature_header=signature or "",
        )
    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid webhook signature",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return WebhookAckResponse(
        external_event_id=result.external_event_id,
        event_type=result.event_type,
        provider=result.provider,
        status=result.status,
        payment_event_id=result.payment_event_id,
    )
