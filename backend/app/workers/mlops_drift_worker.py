"""
MediVora AI Scheduled MLOps Drift & Calibration Worker (Phase 6D).

Periodically evaluates PSI, calibration (ECE / Brier / O:E), and missingness drift
across active APPROVED (CHAMPION / SHADOW) model versions per organization via
`DriftMonitoringService.compute_and_record_drift`, respecting PostgreSQL tenant RLS.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import case, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.future import select

from app.core.config import settings
from app.core.utils import record_audit_log
from app.intelligence.monitoring.drift_service import DriftMonitoringService
from app.models.governance_models import MLModelVersion

logger = logging.getLogger("medivora.worker.mlops_drift")


class MLOpsDriftWorker:
    """Periodic drift & calibration worker with deterministic single-cycle `run_once()`."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        worker_id: str = "mlops-drift-worker",
        window_days: int = 7,
    ) -> None:
        self.session_factory = session_factory
        self.worker_id = worker_id
        self.window_days = max(1, int(window_days))
        self.running = False
        self._stop_event: Optional[asyncio.Event] = None
        self.last_run_summary: Dict[str, Any] = {
            "evaluated": 0,
            "alerts": 0,
            "errors": 0,
        }

    async def run_once(self) -> int:
        """Execute one full drift-evaluation sweep across all active APPROVED models."""
        async with self.session_factory() as list_db:
            stage_rank = case((MLModelVersion.deployment_stage == "CHAMPION", 0), else_=1)
            stmt = (
                select(MLModelVersion)
                .where(
                    MLModelVersion.status == "APPROVED",
                    MLModelVersion.deployment_stage.in_(["CHAMPION", "SHADOW", "NONE"]),
                )
                .order_by(MLModelVersion.organization_id.asc(), stage_rank, MLModelVersion.created_at.desc())
            )
            rows = (await list_db.execute(stmt)).scalars().all()
            targets: List[Tuple[str, str, str, str]] = [
                (r.organization_id, r.id, r.target_endpoint, r.version) for r in rows
            ]

        evaluated = 0
        alerts = 0
        errors = 0

        for org_id, version_id, endpoint, ver_str in targets:
            try:
                async with self.session_factory() as db:
                    if db.bind is not None and db.bind.dialect.name == "postgresql":
                        await db.execute(
                            text("SELECT set_config('app.current_organization_id', :org_id, true)"),
                            {"org_id": org_id},
                        )

                    metric = await DriftMonitoringService.compute_and_record_drift(
                        db=db,
                        organization_id=org_id,
                        model_version_id=version_id,
                        window_days=self.window_days,
                    )
                    evaluated += 1

                    if metric.drift_alert_level in {"WARNING_MODERATE_DRIFT", "CRITICAL_DRIFT_RETRAIN"}:
                        alerts += 1
                        logger.warning(
                            "Drift alert [%s] for org=%s endpoint=%s version=%s (PSI=%.4f, max_feat_PSI=%.4f)",
                            metric.drift_alert_level,
                            org_id,
                            endpoint,
                            ver_str,
                            float(metric.population_stability_index or 0.0),
                            float(metric.max_feature_psi or 0.0),
                        )
                        metric.alert_dispatched = True
                        record_audit_log(
                            db,
                            organization_id=org_id,
                            user_id=None,
                            action="MLOPS_DRIFT_ALERT_RECORDED",
                            resource_type="ml_drift_metrics",
                            resource_id=metric.id,
                            details={
                                "worker_id": self.worker_id,
                                "model_version_id": version_id,
                                "endpoint": endpoint,
                                "version": ver_str,
                                "drift_alert_level": metric.drift_alert_level,
                                "psi": metric.population_stability_index,
                                "max_feature_psi": metric.max_feature_psi,
                            },
                        )
                        await db.commit()
            except Exception as exc:
                errors += 1
                logger.exception(
                    "Drift worker %s failed for org=%s version=%s: %s",
                    self.worker_id,
                    org_id,
                    version_id,
                    exc,
                )

        self.last_run_summary = {
            "evaluated": evaluated,
            "alerts": alerts,
            "errors": errors,
        }
        return evaluated

    async def run_loop(self, interval_seconds: Optional[int] = None) -> None:
        """Run periodic drift evaluations until `stop()` is called."""
        self.running = True
        self._stop_event = asyncio.Event()
        sleep_secs = max(5, int(interval_seconds or settings.ML_DRIFT_WORKER_INTERVAL_SECONDS))
        logger.info("MLOpsDriftWorker %s started (interval=%ss).", self.worker_id, sleep_secs)

        while self.running:
            try:
                await self.run_once()
            except Exception as exc:
                logger.exception("Unhandled error in MLOpsDriftWorker %s loop: %s", self.worker_id, exc)

            if not self.running:
                break
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=float(sleep_secs))
            except asyncio.TimeoutError:
                continue

        logger.info("MLOpsDriftWorker %s stopped.", self.worker_id)

    def stop(self) -> None:
        """Signal the drift worker loop to stop promptly."""
        self.running = False
        if self._stop_event is not None:
            self._stop_event.set()
