"""
MediVora Notification Dispatcher Worker (Phase 4A.2)
Transactional at-least-once outbox dispatcher using SELECT ... FOR UPDATE SKIP LOCKED.
Guarantees zero-PHI transport, bounded retries, and strict provider-account idempotency.
"""

from __future__ import annotations

import abc
import asyncio
from datetime import datetime, timezone, timedelta
import logging
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy import and_, asc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.models.care_companion_models import NotificationDeliveryAttempt, NotificationOutbox

logger = logging.getLogger(__name__)


# =============================================================================
# NOTIFICATION ADAPTER INTERFACES
# =============================================================================

class NotificationAdapter(abc.ABC):
    """Abstract interface for external notification delivery gateways."""

    @abc.abstractmethod
    async def send(
        self,
        channel: str,
        provider_name: str,
        provider_account_id: str,
        destination: str,
        idempotency_key: str,
        preview_text: str,
        deep_link_ref: str,
    ) -> Dict[str, Any]:
        """Dispatches notification to external carrier. Returns delivery metadata dict."""
        pass


class UnconfiguredNotificationAdapter(NotificationAdapter):
    """
    Default fail-safe adapter used when external transport provider is unconfigured.
    Returns explicit HTTP 503 and EMAIL_PROVIDER_UNCONFIGURED error code.
    Prevents false delivery claims and ensures transactional outbox records the failure accurately.
    """

    def __init__(self, channel: str = "EMAIL"):
        self.channel = channel

    async def send(
        self,
        channel: str,
        provider_name: str,
        provider_account_id: str,
        destination: str,
        idempotency_key: str,
        preview_text: str,
        deep_link_ref: str,
    ) -> Dict[str, Any]:
        return {
            "success": False,
            "provider_message_id": None,
            "http_status": 503,
            "error_code": "EMAIL_PROVIDER_UNCONFIGURED",
            "error_message": f"External transport provider for channel '{self.channel}' is not configured in environment.",
        }


def get_default_notification_adapter(channel: str = "EMAIL") -> NotificationAdapter:
    """
    Factory resolving configured notification adapter based on environment settings.
    Defaults safely to UnconfiguredNotificationAdapter if provider is not configured.
    """
    prov = getattr(settings, "EMAIL_PROVIDER", "unconfigured").strip().lower()
    if prov == "mock":
        return MockNotificationAdapter()
    return UnconfiguredNotificationAdapter(channel=channel)


class MockNotificationAdapter(NotificationAdapter):
    """Mock adapter for development, safety tests, and regression verification."""

    def __init__(self, simulate_failure: bool = False, error_code: str = "MOCK_PROVIDER_FAIL"):
        self.simulate_failure = simulate_failure
        self.error_code = error_code
        self.dispatched_log: List[Dict[str, Any]] = []

    async def send(
        self,
        channel: str,
        provider_name: str,
        provider_account_id: str,
        destination: str,
        idempotency_key: str,
        preview_text: str,
        deep_link_ref: str,
    ) -> Dict[str, Any]:
        msg_id = f"mock-msg-{uuid.uuid4().hex[:12]}"
        entry = {
            "channel": channel,
            "provider_name": provider_name,
            "provider_account_id": provider_account_id,
            "destination": destination,
            "idempotency_key": idempotency_key,
            "preview_text": preview_text,
            "deep_link_ref": deep_link_ref,
            "provider_message_id": msg_id,
            "timestamp": datetime.now(timezone.utc),
        }
        self.dispatched_log.append(entry)

        if self.simulate_failure:
            return {
                "success": False,
                "provider_message_id": msg_id,
                "http_status": 500,
                "error_code": self.error_code,
                "error_message": "Simulated mock provider failure",
            }

        return {
            "success": True,
            "provider_message_id": msg_id,
            "http_status": 200,
            "error_code": None,
            "error_message": None,
        }


# =============================================================================
# OUTBOX DISPATCHER WORKER
# =============================================================================

class NotificationDispatcherWorker:
    """
    Concurrent, safe, at-least-once outbox dispatcher.
    Claims rows with SELECT ... FOR UPDATE SKIP LOCKED to prevent duplicate concurrent deliveries.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        adapter: Optional[NotificationAdapter] = None,
        worker_id: Optional[str] = None,
    ):
        self.session_factory = session_factory
        self.adapter = adapter or get_default_notification_adapter()
        self.worker_id = worker_id or f"worker-{uuid.uuid4().hex[:8]}"
        self.running = False

    async def process_batch(self, batch_size: int = 10) -> int:
        """
        Polls and dispatches ready outbox notifications in an isolated transaction.
        Returns count of successfully claimed and processed items.
        """
        now = datetime.now(timezone.utc)
        processed_count = 0

        async with self.session_factory() as session:
            async with session.begin():
                # 1. Claim ready rows using FOR UPDATE SKIP LOCKED
                stmt = (
                    select(NotificationOutbox)
                    .where(
                        or_(
                            NotificationOutbox.status.in_(["QUEUED", "FAILED_RETRYABLE"]),
                            and_(
                                NotificationOutbox.status == "CLAIMED",
                                NotificationOutbox.lease_expires_at <= now,
                            ),
                        ),
                        NotificationOutbox.next_attempt_at <= now,
                        or_(
                            NotificationOutbox.lease_expires_at.is_(None),
                            NotificationOutbox.lease_expires_at <= now,
                        ),
                    )
                    .order_by(asc(NotificationOutbox.next_attempt_at))
                    .limit(batch_size)
                    .with_for_update(skip_locked=True)
                )
                res = await session.execute(stmt)
                messages = list(res.scalars().all())

                if not messages:
                    return 0

                # 2. Mark claimed lease
                for msg in messages:
                    msg.status = "CLAIMED"
                    msg.claimed_by_worker_id = self.worker_id
                    msg.claimed_at = now
                    msg.lease_expires_at = now + timedelta(seconds=60)
                    msg.updated_at = now

            # Commit the claim so other workers see them as CLAIMED
            await session.commit()

        # 3. Deliver each claimed message in its own transaction
        for msg_id in [m.id for m in messages]:
            async with self.session_factory() as session:
                async with session.begin():
                    # Re-fetch the message for delivery update
                    q = select(NotificationOutbox).where(NotificationOutbox.id == msg_id)
                    item = (await session.execute(q)).scalars().first()
                    if not item:
                        continue

                    attempt_no = item.attempt_count + 1
                    t0 = asyncio.get_event_loop().time()

                    try:
                        result = await self.adapter.send(
                            channel=item.channel,
                            provider_name=item.provider_name,
                            provider_account_id=item.provider_account_id,
                            destination=item.recipient_user_id,
                            idempotency_key=item.provider_idempotency_key,
                            preview_text=item.redacted_preview_text,
                            deep_link_ref=item.deep_link_ref,
                        )
                        latency_ms = int((asyncio.get_event_loop().time() - t0) * 1000)
                        is_success = bool(result.get("success", False))
                        provider_msg_id = result.get("provider_message_id")
                        http_code = result.get("http_status", 200 if is_success else 500)
                        err_code = result.get("error_code")
                    except Exception as exc:
                        latency_ms = int((asyncio.get_event_loop().time() - t0) * 1000)
                        is_success = False
                        provider_msg_id = None
                        http_code = 500
                        err_code = f"EXCEPTION_{type(exc).__name__}"
                        logger.exception("Unexpected error in notification adapter send: %s", exc)

                    attempt_outcome = "DELIVERED" if is_success else "FAILED"
                    att_now = datetime.now(timezone.utc)

                    # Insert delivery attempt with 4-column composite FK
                    attempt = NotificationDeliveryAttempt(
                        id=str(uuid.uuid4()),
                        organization_id=item.organization_id,
                        outbox_id=item.id,
                        attempt_no=attempt_no,
                        provider_name=item.provider_name,
                        provider_account_id=item.provider_account_id,
                        provider_message_id=provider_msg_id,
                        http_status=http_code,
                        outcome=attempt_outcome,
                        error_code=err_code,
                        attempted_at=att_now,
                    )
                    session.add(attempt)

                    # Update outbox state
                    item.attempt_count = attempt_no
                    item.provider_message_id = provider_msg_id
                    item.lease_expires_at = None
                    item.updated_at = att_now

                    if is_success:
                        item.status = "DELIVERED"
                        item.subtask_status = "DELIVERY_COMPLETED"
                        item.delivered_at = att_now
                    elif attempt_no >= item.max_attempts:
                        item.status = "DEAD_LETTER"
                    else:
                        item.status = "FAILED_RETRYABLE"
                        backoff_secs = 10 * (2 ** attempt_no)
                        item.next_attempt_at = att_now + timedelta(seconds=backoff_secs)

                    processed_count += 1
                await session.commit()

        return processed_count

    async def run_loop(self, poll_interval_seconds: float = 1.0) -> None:
        """Starts continuous polling loop until stop() is invoked."""
        self.running = True
        logger.info("NotificationDispatcherWorker %s started loop.", self.worker_id)
        while self.running:
            try:
                count = await self.process_batch(batch_size=10)
                if count == 0:
                    await asyncio.sleep(poll_interval_seconds)
            except Exception as e:
                logger.error("Error in dispatcher loop: %s", e)
                await asyncio.sleep(poll_interval_seconds)
        logger.info("NotificationDispatcherWorker %s stopped.", self.worker_id)

    def stop(self) -> None:
        """Signals worker to terminate gracefully."""
        self.running = False

