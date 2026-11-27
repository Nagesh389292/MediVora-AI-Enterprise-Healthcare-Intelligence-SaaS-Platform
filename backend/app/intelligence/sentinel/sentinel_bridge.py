"""
MediVora Sentinel Alert Bridge (Phase 5 Task 3).
Integrates governed Phase 5 predictions into Sentinel safety surveillance & alert
notifications under strict clinical safety guardrails:
  - Thresholded advisory routing ONLY (`HIGH` -> WARNING, `CRITICAL` -> CRITICAL).
  - Never triggers autonomous clinical diagnoses, prescriptions, or discharge actions.
  - Preserves prediction immutability and exposes clinician override/review workflow.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy import desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.utils import record_audit_log
from app.models.all_models import AlertNotification, Patient, SafetySurveillanceAlert
from app.models.governance_models import ClinicalPredictionReview, MLPredictionLog


ENDPOINT_ALERT_CATEGORY = {
    "30D_UNPLANNED_READMISSION": "PREDICTIVE_30D_READMISSION_RISK",
    "30D_SEVERE_DETERIORATION": "PREDICTIVE_30D_DETERIORATION_RISK",
    "30D_POST_DISCHARGE_MORTALITY": "PREDICTIVE_30D_MORTALITY_RISK",
    "30D_DIRECT_ICU_READMISSION": "PREDICTIVE_30D_ICU_RISK",
    "30D_ED_REPRESENTATION": "PREDICTIVE_30D_ED_RISK",
}


class SentinelBridge:
    """Routes high-risk governed ML predictions into Sentinel surveillance without autonomous execution."""

    @staticmethod
    async def evaluate_and_emit_alert(
        db: AsyncSession,
        prediction_log: MLPredictionLog,
        model_version: str,
    ) -> Optional[Dict[str, Any]]:
        if prediction_log.status not in {"SUCCESS", "DEGRADED_FALLBACK"}:
            return None
        if prediction_log.calibrated_probability is None:
            return None
        if prediction_log.risk_tier not in {"HIGH", "CRITICAL"}:
            return None

        severity = "CRITICAL" if prediction_log.risk_tier == "CRITICAL" else "WARNING"
        category = ENDPOINT_ALERT_CATEGORY.get(
            prediction_log.prediction_endpoint, "PREDICTIVE_CLINICAL_RISK"
        )
        prob_pct = round(prediction_log.calibrated_probability * 100.0, 1)

        pat = (
            await db.execute(
                select(Patient).where(
                    Patient.id == prediction_log.patient_id,
                    Patient.organization_id == prediction_log.organization_id,
                )
            )
        ).scalars().first()
        pat_label = f"{pat.first_name} {pat.last_name}" if pat else prediction_log.patient_id

        # Deduplicate active alert for same patient + category within session if still ACTIVE
        existing = (
            await db.execute(
                select(SafetySurveillanceAlert).where(
                    SafetySurveillanceAlert.organization_id == prediction_log.organization_id,
                    SafetySurveillanceAlert.patient_id == prediction_log.patient_id,
                    SafetySurveillanceAlert.alert_category == category,
                    SafetySurveillanceAlert.status == "ACTIVE",
                )
            )
        ).scalars().first()

        trigger_payload = {
            "prediction_id": prediction_log.id,
            "encounter_id": prediction_log.encounter_id,
            "target_endpoint": prediction_log.prediction_endpoint,
            "model_version": model_version,
            "model_artifact_sha256": prediction_log.model_artifact_sha256[:16],
            "calibrated_probability": prediction_log.calibrated_probability,
            "risk_tier": prediction_log.risk_tier,
            "top_shap_factors": prediction_log.top_shap_factors[:3],
            "advisory_only": True,
            "requires_human_clinician_review": True,
        }

        if existing is None:
            safety_alert = SafetySurveillanceAlert(
                id=str(uuid.uuid4()),
                organization_id=prediction_log.organization_id,
                patient_id=prediction_log.patient_id,
                alert_category=category,
                risk_score=prediction_log.calibrated_probability,
                severity=severity,
                trigger_features=trigger_payload,
                status="ACTIVE",
                created_at=datetime.now(timezone.utc),
            )
            db.add(safety_alert)
            alert_id = safety_alert.id
        else:
            existing.risk_score = prediction_log.calibrated_probability
            existing.severity = severity
            existing.trigger_features = trigger_payload
            alert_id = existing.id

        notif = AlertNotification(
            id=str(uuid.uuid4()),
            organization_id=prediction_log.organization_id,
            patient_id=prediction_log.patient_id,
            alert_type="PREDICTIVE_INTELLIGENCE_ADVISORY",
            severity=severity,
            message=(
                f"[Advisory Only] {prediction_log.risk_tier} {prediction_log.prediction_endpoint} risk "
                f"({prob_pct}%) flagged for {pat_label}. Clinician review required."
            )[:500],
            is_read=False,
        )
        db.add(notif)
        record_audit_log(
            db,
            organization_id=prediction_log.organization_id,
            user_id=None,
            action="SENTINEL_PREDICTIVE_ALERT_EMITTED",
            resource_type="safety_surveillance_alerts",
            resource_id=alert_id,
            details={
                "endpoint": prediction_log.prediction_endpoint,
                "tier": prediction_log.risk_tier,
                "probability": prediction_log.calibrated_probability,
                "autonomous_action": False,
            },
        )
        await db.commit()
        return {
            "safety_alert_id": alert_id,
            "notification_id": notif.id,
            "alert_category": category,
            "severity": severity,
            "advisory_only": True,
        }

    @staticmethod
    async def get_sentinel_overview(
        db: AsyncSession,
        organization_id: str,
        limit: int = 25,
    ) -> Dict[str, Any]:
        alerts_res = await db.execute(
            select(SafetySurveillanceAlert)
            .where(
                SafetySurveillanceAlert.organization_id == organization_id,
                SafetySurveillanceAlert.alert_category.like("PREDICTIVE_%"),
            )
            .order_by(desc(SafetySurveillanceAlert.created_at))
            .limit(limit)
        )
        alerts = alerts_res.scalars().all()

        notifs_res = await db.execute(
            select(AlertNotification)
            .where(
                AlertNotification.organization_id == organization_id,
                AlertNotification.alert_type == "PREDICTIVE_INTELLIGENCE_ADVISORY",
            )
            .order_by(desc(AlertNotification.created_at))
            .limit(limit)
        )
        notifications = notifs_res.scalars().all()

        preds_res = await db.execute(
            select(MLPredictionLog)
            .where(MLPredictionLog.organization_id == organization_id)
            .order_by(desc(MLPredictionLog.inference_timestamp))
            .limit(200)
        )
        preds = preds_res.scalars().all()
        pred_ids = [p.id for p in preds]

        reviews_by_pred: Dict[str, int] = {}
        agreed_count = 0
        dismissed_count = 0
        if pred_ids:
            rev_res = await db.execute(
                select(ClinicalPredictionReview).where(
                    ClinicalPredictionReview.organization_id == organization_id,
                    ClinicalPredictionReview.prediction_id.in_(pred_ids),
                )
            )
            for r in rev_res.scalars().all():
                reviews_by_pred[r.prediction_id] = reviews_by_pred.get(r.prediction_id, 0) + 1
                if r.disposition.startswith("AGREED_"):
                    agreed_count += 1
                elif r.disposition.startswith("DISMISSED_"):
                    dismissed_count += 1

        high_or_crit = [p for p in preds if p.risk_tier in {"HIGH", "CRITICAL"}]
        unreviewed_high = [p for p in high_or_crit if p.id not in reviews_by_pred]

        return {
            "total_predictions_scanned": len(preds),
            "high_risk_count": sum(1 for p in preds if p.risk_tier == "HIGH"),
            "critical_risk_count": sum(1 for p in preds if p.risk_tier == "CRITICAL"),
            "unreviewed_high_critical_count": len(unreviewed_high),
            "clinician_agreed_count": agreed_count,
            "clinician_dismissed_count": dismissed_count,
            "autonomous_actions_executed": 0,
            "active_safety_alerts": [
                {
                    "id": a.id,
                    "patient_id": a.patient_id,
                    "alert_category": a.alert_category,
                    "risk_score": a.risk_score,
                    "severity": a.severity,
                    "status": a.status,
                    "trigger_features": a.trigger_features,
                    "created_at": a.created_at.isoformat() if a.created_at else None,
                }
                for a in alerts
            ],
            "recent_notifications": [
                {
                    "id": n.id,
                    "patient_id": n.patient_id,
                    "severity": n.severity,
                    "message": n.message,
                    "is_read": n.is_read,
                    "created_at": n.created_at.isoformat() if n.created_at else None,
                }
                for n in notifications
            ],
        }
