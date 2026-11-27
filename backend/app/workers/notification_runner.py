"""
MediVora AI Dedicated Background Outbox & MLOps Drift Worker Runner (Phase 6B + Phase 6D).
Runs NotificationDispatcherWorker against PostgreSQL using SELECT ... FOR UPDATE SKIP LOCKED
and (when enabled) MLOpsDriftWorker with fail-closed production secret checks and
SIGTERM/SIGINT graceful shutdown.
"""
from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys

from app.core.config import settings
from app.core.database import AsyncSessionLocal, engine
from app.services.notification_worker import (
    NotificationDispatcherWorker,
    get_default_notification_adapter,
)
from app.workers.mlops_drift_worker import MLOpsDriftWorker

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("medivora.worker")


async def run_worker() -> None:
    settings.validate_production_secrets()
    if settings.ENVIRONMENT.strip().lower() == "production":
        settings.validate_phase5_production_security()

    worker_id = f"worker-{os.getpid()}"
    adapter = get_default_notification_adapter()
    worker = NotificationDispatcherWorker(
        session_factory=AsyncSessionLocal,
        adapter=adapter,
        worker_id=worker_id,
    )
    drift_worker = MLOpsDriftWorker(
        session_factory=AsyncSessionLocal,
        worker_id=f"drift-{worker_id}",
    )

    loop = asyncio.get_running_loop()

    def _request_shutdown() -> None:
        logger.info("Shutdown signal received for %s; stopping cleanly...", worker_id)
        worker.stop()
        drift_worker.stop()

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, _request_shutdown)
        except NotImplementedError:
            # Windows event loop fallback
            signal.signal(sig, lambda *_: _request_shutdown())

    try:
        poll_interval = float(os.environ.get("WORKER_POLL_INTERVAL_SECONDS", "2.0"))
        tasks = [worker.run_loop(poll_interval_seconds=poll_interval)]
        if settings.ML_DRIFT_WORKER_ENABLED:
            tasks.append(drift_worker.run_loop(interval_seconds=settings.ML_DRIFT_WORKER_INTERVAL_SECONDS))
        await asyncio.gather(*tasks)
    finally:
        await engine.dispose()
        logger.info("Database engine disposed cleanly for %s.", worker_id)


def main() -> None:
    try:
        asyncio.run(run_worker())
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
