"""
Model Drift, Calibration, Missingness & Fairness Monitoring Service (Phase 5 + Phase 6D).
Computes Population Stability Index (PSI) across predicted probabilities & decrypted
point-in-time features vs `baseline_profile.json`, surfaces snapshot decryption errors,
tracks missingness drift vs baseline, builds decile calibration bins, evaluates
demographic subgroup fairness (`fairness.py`), and dispatches governed Sentinel
`SafetySurveillanceAlert` records whenever drift/calibration/integrity thresholds breach.
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from sklearn.metrics import brier_score_loss
from sqlalchemy import desc, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.utils import record_audit_log
from app.intelligence.models.loader import GovernanceModelError, resolve_safe_artifact_path
from app.intelligence.monitoring.fairness import (
    build_fairness_records_from_patients,
    compute_ece_and_bins,
    evaluate_subgroup_fairness,
)
from app.intelligence.security.snapshot_crypto import FeatureSnapshotEncryptor
from app.models.all_models import AlertNotification, Patient, SafetySurveillanceAlert
from app.models.governance_models import (
    MLDriftMetric,
    MLGroundTruthOutcome,
    MLModelVersion,
    MLPredictionLog,
)

logger = logging.getLogger("medivora.intelligence.monitoring")


def compute_psi(expected_probs: List[float], edges: List[float], actual_values: List[float]) -> float:
    """Compute Population Stability Index against baseline histogram bin edges and proportions."""
    if not actual_values or len(edges) < 2 or len(expected_probs) == 0:
        return 0.0
    counts, _ = np.histogram(np.asarray(actual_values, dtype=float), bins=np.asarray(edges, dtype=float))
    total = max(int(counts.sum()), 1)
    psi = 0.0
    for exp_p, act_cnt in zip(expected_probs, counts, strict=False):
        p = max(float(exp_p), 1e-4)
        q = max(float(act_cnt) / total, 1e-4)
        psi += (q - p) * float(np.log(q / p))
    return round(max(0.0, psi), 4)


def _compute_ece(y_true: List[int], y_prob: List[float], n_bins: int = 10) -> float:
    ece, _ = compute_ece_and_bins(y_true, y_prob, n_bins=n_bins)
    return float(ece) if ece is not None else 0.0


class DriftMonitoringService:
    """Computes and governs prediction, feature, missingness, decryption, calibration, and fairness drift."""

    @staticmethod
    async def compute_and_record_drift(
        db: AsyncSession,
        organization_id: str,
        model_version_id: str,
        window_days: int = 35,
        operating_threshold: float = 0.45,
    ) -> MLDriftMetric:
        ver = (
            await db.execute(
                select(MLModelVersion).where(
                    MLModelVersion.id == model_version_id,
                    MLModelVersion.organization_id == organization_id,
                )
            )
        ).scalars().first()
        if ver is None:
            raise GovernanceModelError("Model version not found in organization.")

        artifact_path = resolve_safe_artifact_path(ver.artifact_uri)
        baseline_path = artifact_path.parent / "baseline_profile.json"
        if not baseline_path.exists():
            raise GovernanceModelError(f"Baseline profile not found at '{baseline_path}'.")
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))

        now_ts = datetime.now(timezone.utc)
        window_start = now_ts - timedelta(days=window_days)
        # Maturation lookback ensures 30-day outcomes whose index prediction fell slightly before
        # window_start (e.g., when window_days=7 or 35) are still paired cleanly.
        outcome_pred_lookback = now_ts - timedelta(days=max(window_days, 35) + 35)

        logs = (
            await db.execute(
                select(MLPredictionLog).where(
                    MLPredictionLog.organization_id == organization_id,
                    MLPredictionLog.model_version_id == model_version_id,
                    MLPredictionLog.inference_timestamp >= window_start,
                    or_(
                        MLPredictionLog.deployment_role == "CHAMPION",
                        MLPredictionLog.deployment_role.is_(None),
                    ),
                )
            )
        ).scalars().all()

        scored_probs = [
            float(log.calibrated_probability)
            for log in logs
            if log.calibrated_probability is not None and log.status in {"SUCCESS", "DEGRADED_FALLBACK"}
        ]
        pred_bin = baseline.get("prediction_bins", {})
        pred_psi = (
            compute_psi(pred_bin.get("proportions", []), pred_bin.get("edges", []), scored_probs)
            if scored_probs
            else 0.0
        )

        # Decrypt snapshots in memory; surface decryption failures explicitly via decryption_error_count
        encryptor = FeatureSnapshotEncryptor()
        feature_values: Dict[str, List[float]] = {k: [] for k in baseline.get("feature_bins", {}).keys()}
        missing_counts: Dict[str, int] = {k: 0 for k in feature_values.keys()}
        decrypted_total = 0
        decryption_error_count = 0

        for log in logs:
            aad = f"{log.organization_id}:{log.patient_id}:{log.encounter_id}:{log.model_version_id}"
            try:
                snap = encryptor.decrypt_snapshot(log.feature_snapshot_payload, aad_context=aad)
                if not isinstance(snap, dict):
                    raise ValueError("Decrypted snapshot payload is not a JSON object.")
                decrypted_total += 1
                for fname in feature_values.keys():
                    val = snap.get(fname)
                    if val is None:
                        missing_counts[fname] += 1
                    else:
                        feature_values[fname].append(float(val))
            except Exception as exc:
                decryption_error_count += 1
                logger.warning(
                    "Snapshot decryption failed for prediction_id=%s org=%s: %s",
                    log.id,
                    organization_id,
                    type(exc).__name__,
                )

        feature_drift_details: Dict[str, float] = {}
        for fname, binfo in baseline.get("feature_bins", {}).items():
            vals = feature_values.get(fname, [])
            feature_drift_details[fname] = (
                compute_psi(binfo.get("proportions", []), binfo.get("edges", []), vals)
                if len(vals) >= 3 and len(binfo.get("edges", [])) >= 2
                else 0.0
            )

        max_feature_psi = max(feature_drift_details.values(), default=0.0)
        missingness_rates = {
            fname: round(missing_counts[fname] / decrypted_total, 4) if decrypted_total > 0 else 0.0
            for fname in feature_values.keys()
        }

        baseline_missingness = baseline.get("baseline_missingness", {})
        missingness_drift_details: Dict[str, Any] = {}
        max_missingness_delta = 0.0
        if decrypted_total > 0:
            for fname, live_rate in missingness_rates.items():
                base_rate = float(baseline_missingness.get(fname, 0.0))
                delta = round(live_rate - base_rate, 4)
                abs_delta = round(abs(delta), 4)
                max_missingness_delta = max(max_missingness_delta, abs_delta)
                missingness_drift_details[fname] = {
                    "baseline_rate": round(base_rate, 4),
                    "live_rate": round(live_rate, 4),
                    "delta": delta,
                    "abs_delta": abs_delta,
                }

        # Calibration & fairness metrics against linked ACTIVE_VALID matured outcomes
        outcomes = (
            await db.execute(
                select(MLGroundTruthOutcome).where(
                    MLGroundTruthOutcome.organization_id == organization_id,
                    MLGroundTruthOutcome.target_endpoint == ver.target_endpoint,
                    MLGroundTruthOutcome.adjudication_status == "ACTIVE_VALID",
                    MLGroundTruthOutcome.outcome_state.in_(["EVENT_OBSERVED", "NO_EVENT_FULL_FOLLOWUP"]),
                )
            )
        ).scalars().all()

        # Fetch candidate prediction logs across the maturation lookback so 30d outcomes match cleanly
        maturation_logs = (
            await db.execute(
                select(MLPredictionLog)
                .where(
                    MLPredictionLog.organization_id == organization_id,
                    MLPredictionLog.model_version_id == model_version_id,
                    MLPredictionLog.inference_timestamp >= outcome_pred_lookback,
                    MLPredictionLog.calibrated_probability.is_not(None),
                    MLPredictionLog.status.in_(["SUCCESS", "DEGRADED_FALLBACK"]),
                    or_(
                        MLPredictionLog.deployment_role == "CHAMPION",
                        MLPredictionLog.deployment_role.is_(None),
                    ),
                )
                .order_by(desc(MLPredictionLog.inference_timestamp))
            )
        ).scalars().all()

        log_by_id: Dict[str, MLPredictionLog] = {log.id: log for log in maturation_logs}
        log_by_enc: Dict[str, MLPredictionLog] = {}
        for log in maturation_logs:
            log_by_enc.setdefault(log.encounter_id, log)

        matched_entries: List[Tuple[int, float, str, Optional[datetime]]] = []
        y_true: List[int] = []
        y_prob: List[float] = []
        for out in outcomes:
            matched_log: Optional[MLPredictionLog] = None
            if out.prediction_id and out.prediction_id in log_by_id:
                matched_log = log_by_id[out.prediction_id]
            elif out.index_encounter_id in log_by_enc:
                matched_log = log_by_enc[out.index_encounter_id]
            if matched_log is None or matched_log.calibrated_probability is None:
                continue
            yt_val = 1 if out.outcome_state == "EVENT_OBSERVED" else 0
            yp_val = float(matched_log.calibrated_probability)
            y_true.append(yt_val)
            y_prob.append(yp_val)
            matched_entries.append((yt_val, yp_val, matched_log.patient_id, matched_log.prediction_index_timestamp))

        ece: Optional[float] = None
        brier: Optional[float] = None
        oe_ratio: Optional[float] = None
        calibration_bins: List[Dict[str, Any]] = []
        if len(y_true) >= 5:
            ece, calibration_bins = compute_ece_and_bins(y_true, y_prob, n_bins=10)
            brier = round(float(brier_score_loss(y_true, y_prob)), 4)
            expected_sum = float(sum(y_prob))
            oe_ratio = round(float(sum(y_true)) / expected_sum, 4) if expected_sum > 0 else None

        subgroup_fairness_metrics: Dict[str, Any]
        if matched_entries:
            pat_ids = sorted({entry[2] for entry in matched_entries})
            pat_rows = (
                await db.execute(
                    select(Patient).where(
                        Patient.organization_id == organization_id,
                        Patient.id.in_(pat_ids),
                    )
                )
            ).scalars().all()
            pat_map = {p.id: p for p in pat_rows}
            fairness_input = [
                (yt_val, yp_val, pat_map.get(pid), ref_ts)
                for yt_val, yp_val, pid, ref_ts in matched_entries
            ]
            fairness_records = build_fairness_records_from_patients(fairness_input)
            subgroup_fairness_metrics = evaluate_subgroup_fairness(
                fairness_records,
                threshold=operating_threshold,
            )
        else:
            subgroup_fairness_metrics = evaluate_subgroup_fairness([], threshold=operating_threshold)

        overall_psi = max(pred_psi, max_feature_psi)
        trigger_reasons: List[str] = []
        critical_triggers: List[str] = []

        if overall_psi >= 0.25:
            critical_triggers.append(f"psi_critical:{overall_psi}")
        elif overall_psi >= 0.10:
            trigger_reasons.append(f"psi_warning:{overall_psi}")

        if decryption_error_count > 0:
            critical_triggers.append(f"decryption_errors:{decryption_error_count}")

        if decrypted_total > 0 and max_missingness_delta >= 0.20:
            critical_triggers.append(f"missingness_critical_delta:{max_missingness_delta}")
        elif decrypted_total > 0 and max_missingness_delta >= 0.10:
            trigger_reasons.append(f"missingness_warning_delta:{max_missingness_delta}")

        if len(y_true) >= 5:
            if ece is not None and ece >= 0.12:
                critical_triggers.append(f"ece_critical:{ece}")
            elif ece is not None and ece >= 0.08:
                trigger_reasons.append(f"ece_warning:{ece}")

            if oe_ratio is not None:
                if oe_ratio < 0.65 or oe_ratio > 1.50:
                    critical_triggers.append(f"oe_ratio_critical:{oe_ratio}")
                elif oe_ratio < 0.80 or oe_ratio > 1.25:
                    trigger_reasons.append(f"oe_ratio_warning:{oe_ratio}")

        if subgroup_fairness_metrics.get("disparity_detected"):
            trigger_reasons.append("subgroup_fairness_disparity")

        if critical_triggers:
            alert_level = "CRITICAL_DRIFT_RETRAIN"
        elif trigger_reasons:
            alert_level = "WARNING_MODERATE_DRIFT"
        else:
            alert_level = "NORMAL"

        all_reasons = critical_triggers + trigger_reasons
        drift_id = str(uuid.uuid4())
        alert_dispatched = False

        drift_row = MLDriftMetric(
            id=drift_id,
            organization_id=organization_id,
            model_version_id=model_version_id,
            drift_type="COMPREHENSIVE_MONITORING",
            metric_definition="PSI_CALIBRATION_FAIRNESS_SUITE_V2",
            psi_warning_threshold=0.10,
            psi_critical_threshold=0.25,
            window_start=window_start,
            window_end=now_ts,
            population_stability_index=pred_psi,
            max_feature_psi=max_feature_psi,
            feature_drift_details=feature_drift_details,
            expected_calibration_error=ece,
            brier_score=brier,
            observed_to_expected_ratio=oe_ratio,
            missingness_rates=missingness_rates,
            decryption_error_count=decryption_error_count,
            calibration_bins=calibration_bins,
            subgroup_fairness_metrics=subgroup_fairness_metrics,
            missingness_drift_details=missingness_drift_details,
            alert_dispatched=False,
            drift_alert_level=alert_level,
            review_status="PENDING_REVIEW",
        )
        db.add(drift_row)

        if alert_level != "NORMAL":
            severity = "CRITICAL" if alert_level == "CRITICAL_DRIFT_RETRAIN" else "WARNING"
            anchor_patient_id: Optional[str] = None
            if matched_entries:
                anchor_patient_id = matched_entries[0][2]
            elif logs:
                anchor_patient_id = logs[0].patient_id
            else:
                anchor_patient_id = (
                    await db.execute(
                        select(Patient.id).where(Patient.organization_id == organization_id).limit(1)
                    )
                ).scalars().first()

            alert_payload = {
                "drift_metric_id": drift_id,
                "model_version_id": model_version_id,
                "target_endpoint": ver.target_endpoint,
                "alert_level": alert_level,
                "overall_psi": overall_psi,
                "ece": ece,
                "brier_score": brier,
                "oe_ratio": oe_ratio,
                "max_missingness_delta": round(max_missingness_delta, 4),
                "decryption_error_count": decryption_error_count,
                "trigger_reasons": all_reasons,
                "advisory_only": True,
                "evidence_scope": "SYNTHETIC_WORKFLOW_VALIDATION_ONLY",
            }

            if anchor_patient_id is not None:
                safety_alert = SafetySurveillanceAlert(
                    id=str(uuid.uuid4()),
                    organization_id=organization_id,
                    patient_id=anchor_patient_id,
                    alert_category="ML_MODEL_DRIFT_DEGRADATION",
                    risk_score=float(overall_psi),
                    severity=severity,
                    trigger_features=alert_payload,
                    status="ACTIVE",
                    created_at=now_ts,
                )
                db.add(safety_alert)
                alert_dispatched = True
            else:
                logger.warning(
                    "No patient record in org=%s to anchor SafetySurveillanceAlert; emitting AlertNotification only.",
                    organization_id,
                )

            notif = AlertNotification(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                patient_id=anchor_patient_id,
                alert_type="ML_MODEL_DRIFT_DEGRADATION",
                severity=severity,
                message=(
                    f"[MLOps Drift Alert] {ver.target_endpoint} ({ver.version}) escalated to "
                    f"{alert_level}: {', '.join(all_reasons)}"
                )[:500],
                is_read=False,
            )
            db.add(notif)
            record_audit_log(
                db,
                organization_id=organization_id,
                user_id=None,
                action="ML_DRIFT_ALERT_DISPATCHED",
                resource_type="ml_drift_metrics",
                resource_id=drift_id,
                details=alert_payload,
            )
            drift_row.alert_dispatched = alert_dispatched

        await db.commit()
        await db.refresh(drift_row)
        return drift_row

    @staticmethod
    async def list_drift_metrics(
        db: AsyncSession,
        organization_id: str,
        model_version_id: Optional[str] = None,
        limit: int = 30,
    ) -> List[MLDriftMetric]:
        stmt = select(MLDriftMetric).where(MLDriftMetric.organization_id == organization_id)
        if model_version_id:
            stmt = stmt.where(MLDriftMetric.model_version_id == model_version_id)
        stmt = stmt.order_by(desc(MLDriftMetric.computed_at)).limit(limit)
        res = await db.execute(stmt)
        return list(res.scalars().all())
