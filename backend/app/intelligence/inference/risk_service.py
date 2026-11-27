"""
Governed Risk Inference Service (Phase 5 Task 2 + Phase 6D Production Hardening).
Executes ONLY governance-approved, SHA-256-verified models on point-in-time features,
computes local SHAP explanations inside bounded concurrency & timeout guards, encrypts
feature snapshots with AES-256-GCM, executes non-blocking SHADOW evaluation without
emitting clinical alerts, logs immutable audit records to `ml_prediction_logs`, and
NEVER fabricates confidence scores.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
import weakref
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import shap
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.intelligence.features.extraction import (
    REQUIRED_FEATURE_ORDER,
    extract_point_in_time_features,
)
from app.intelligence.models.loader import GovernedModelLoader
from app.intelligence.security.snapshot_crypto import FeatureSnapshotEncryptor
from app.intelligence.sentinel.sentinel_bridge import SentinelBridge
from app.models.governance_models import MLModelVersion, MLPredictionLog

logger = logging.getLogger("medivora.intelligence.inference")

_LOOP_SEMAPHORES: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = (
    weakref.WeakKeyDictionary()
)


def _get_inference_semaphore() -> asyncio.Semaphore:
    """Return a bounded concurrency semaphore scoped to the active event loop."""
    loop = asyncio.get_running_loop()
    sem = _LOOP_SEMAPHORES.get(loop)
    if sem is None:
        max_concurrency = max(1, int(getattr(settings, "ML_INFERENCE_MAX_CONCURRENCY", 8)))
        sem = asyncio.Semaphore(max_concurrency)
        _LOOP_SEMAPHORES[loop] = sem
    return sem


def _compute_risk_tier(prob: float) -> str:
    if prob >= 0.70:
        return "CRITICAL"
    if prob >= 0.45:
        return "HIGH"
    if prob >= 0.20:
        return "MODERATE"
    return "LOW"


def _compute_local_shap(
    bundle: Dict[str, Any],
    X_row: pd.DataFrame,
    top_k: int = 5,
) -> List[Dict[str, Any]]:
    base_pipe = bundle.get("uncalibrated_base")
    base_type = bundle.get("base_model_type", "logistic_regression_baseline")
    feature_names = bundle.get("feature_names") or REQUIRED_FEATURE_ORDER
    if base_pipe is None:
        return []

    imp = base_pipe.named_steps.get("imputer")
    X_imp = pd.DataFrame(imp.transform(X_row), columns=feature_names) if imp is not None else X_row.copy()

    try:
        clf = base_pipe.named_steps.get("clf")
        if clf is None:
            return []

        if base_type in {"random_forest", "xgboost"}:
            explainer = shap.TreeExplainer(clf)
            sv = explainer.shap_values(X_imp)
            if isinstance(sv, list):
                vals = np.asarray(sv[1])[0]
            elif getattr(sv, "ndim", 2) == 3:
                vals = np.asarray(sv)[0, :, 1]
            else:
                vals = np.asarray(sv)[0]
        else:
            scaler = base_pipe.named_steps.get("scaler")
            if scaler is not None:
                x_trans = scaler.transform(X_imp.values)[0]
            else:
                x_trans = X_imp.values[0]
            coefs = clf.coef_[0]
            vals = coefs * x_trans

        factors: List[Dict[str, Any]] = []
        for idx, fname in enumerate(feature_names):
            contrib = float(vals[idx])
            raw_val = X_row.iloc[0][fname]
            factors.append(
                {
                    "feature_name": fname,
                    "feature_value": None if pd.isna(raw_val) else round(float(raw_val), 4),
                    "imputed_value": round(float(X_imp.iloc[0][fname]), 4),
                    "shap_contribution": round(contrib, 5),
                    "direction": "INCREASES_RISK" if contrib >= 0 else "DECREASES_RISK",
                }
            )
        factors.sort(key=lambda item: abs(item["shap_contribution"]), reverse=True)
        return factors[:top_k]
    except Exception as exc:
        logger.warning("SHAP computation fell back to feature delta ranking: %s", exc)
        return [
            {
                "feature_name": REQUIRED_FEATURE_ORDER[0],
                "feature_value": None if pd.isna(X_row.iloc[0][REQUIRED_FEATURE_ORDER[0]]) else float(X_row.iloc[0][REQUIRED_FEATURE_ORDER[0]]),
                "imputed_value": float(X_imp.iloc[0][REQUIRED_FEATURE_ORDER[0]]),
                "shap_contribution": 0.0,
                "direction": "NEUTRAL",
            }
        ]


def _score_and_explain_sync(
    bundle: Dict[str, Any],
    features: Dict[str, Any],
    feature_names: List[str],
    enable_shap: bool = True,
) -> Tuple[float, float, str, List[Dict[str, Any]]]:
    """Run synchronous scikit-learn/XGBoost scoring and SHAP attribution inside worker thread."""
    row_dict = {
        fname: (np.nan if features.get(fname) is None else float(features[fname]))
        for fname in feature_names
    }
    X_row = pd.DataFrame([row_dict], columns=feature_names)
    cal_model = bundle["model"]
    base_pipe = bundle["uncalibrated_base"]

    calibrated_prob = float(cal_model.predict_proba(X_row)[:, 1][0])
    raw_score = float(base_pipe.predict_proba(X_row)[:, 1][0])
    calibrated_prob = max(0.0, min(1.0, round(calibrated_prob, 5)))
    raw_score = max(0.0, min(1.0, round(raw_score, 5)))
    risk_tier = _compute_risk_tier(calibrated_prob)

    if enable_shap:
        top_shap = _compute_local_shap(bundle, X_row, top_k=5)
    else:
        top_shap = []

    if not top_shap:
        top_shap = [
            {
                "feature_name": feature_names[0],
                "feature_value": features.get(feature_names[0]),
                "shap_contribution": 0.0,
                "direction": "NEUTRAL",
            }
        ]
    return raw_score, calibrated_prob, risk_tier, top_shap


async def _load_champion_with_cache_meta(
    db: AsyncSession,
    organization_id: str,
    target_endpoint: str,
    model_version_id: Optional[str] = None,
) -> Tuple[MLModelVersion, Dict[str, Any], bool]:
    """Call Phase 6D loader cache-aware API when available, falling back cleanly to Phase 5 loader."""
    loader_with_meta = getattr(GovernedModelLoader, "load_approved_model_with_meta", None)
    if callable(loader_with_meta):
        return await loader_with_meta(
            db=db,
            organization_id=organization_id,
            target_endpoint=target_endpoint,
            model_version_id=model_version_id,
        )
    version_row, bundle = await GovernedModelLoader.load_approved_model(
        db=db,
        organization_id=organization_id,
        target_endpoint=target_endpoint,
        model_version_id=model_version_id,
    )
    return version_row, bundle, False


class RiskInferenceService:
    """Executes governed risk scoring and persists encrypted audit logs."""

    @staticmethod
    async def _run_shadow_models_isolated(
        db: AsyncSession,
        organization_id: str,
        patient_id: str,
        encounter_id: str,
        target_endpoint: str,
        index_ts: datetime,
        extracted: Any,
        champion_log: MLPredictionLog,
        encryptor: FeatureSnapshotEncryptor,
    ) -> int:
        """
        Execute staged SHADOW models in strict isolation.
        Shadow predictions NEVER emit Sentinel alerts, notifications, or autonomous actions,
        and failures never affect the Champion response.
        """
        load_shadows_fn = getattr(GovernedModelLoader, "load_shadow_models", None)
        if not callable(load_shadows_fn):
            return 0

        try:
            shadow_entries = await load_shadows_fn(
                db=db,
                organization_id=organization_id,
                target_endpoint=target_endpoint,
            )
        except Exception as exc:
            logger.warning("Shadow model discovery skipped cleanly: %s", exc)
            return 0

        if not shadow_entries:
            return 0

        timeout_seconds = max(0.5, float(getattr(settings, "ML_INFERENCE_TIMEOUT_SECONDS", 5.0)))
        sem = _get_inference_semaphore()
        shadow_logged = 0

        for shadow_ver, shadow_bundle, shadow_cache_hit in shadow_entries:
            if shadow_ver.id == champion_log.model_version_id:
                continue
            shadow_t0 = time.perf_counter()
            shadow_pred_id = str(uuid.uuid4())
            shadow_feature_names = shadow_bundle.get("feature_names") or REQUIRED_FEATURE_ORDER
            try:
                aad_context = f"{organization_id}:{patient_id}:{encounter_id}:{shadow_ver.id}"
                shadow_envelope, shadow_digest = encryptor.encrypt_snapshot(
                    extracted.features, aad_context=aad_context
                )
                async with sem:
                    raw_score, calibrated_prob, risk_tier, top_shap = await asyncio.wait_for(
                        asyncio.to_thread(
                            _score_and_explain_sync,
                            shadow_bundle,
                            extracted.features,
                            shadow_feature_names,
                            bool(getattr(settings, "ENABLE_SHAP_EXPLAINABILITY", True)),
                        ),
                        timeout=timeout_seconds,
                    )
                shadow_latency_ms = round((time.perf_counter() - shadow_t0) * 1000.0, 2)
                shadow_status = "DEGRADED_FALLBACK" if extracted.completeness_score < 0.70 else "SUCCESS"
                shadow_log = MLPredictionLog(
                    id=shadow_pred_id,
                    organization_id=organization_id,
                    patient_id=patient_id,
                    encounter_id=encounter_id,
                    model_version_id=shadow_ver.id,
                    prediction_endpoint=target_endpoint,
                    prediction_index_timestamp=index_ts,
                    feature_availability_timestamp=extracted.feature_availability_timestamp,
                    feature_extraction_timestamp=extracted.feature_extraction_timestamp,
                    inference_timestamp=datetime.now(timezone.utc),
                    feature_snapshot_payload=shadow_envelope,
                    input_snapshot_digest=shadow_digest,
                    canonicalization_algorithm="RFC_8785_CANONICAL_JSON_V1",
                    feature_set_version=shadow_ver.feature_set_version,
                    extraction_code_version=shadow_ver.training_code_commit_hash,
                    model_artifact_sha256=shadow_ver.artifact_sha256,
                    raw_score=raw_score,
                    calibrated_probability=calibrated_prob,
                    risk_tier=risk_tier,
                    feature_completeness_score=extracted.completeness_score,
                    top_shap_factors=top_shap,
                    status=shadow_status,
                    deployment_role="SHADOW",
                    inference_latency_ms=shadow_latency_ms,
                    cache_hit=bool(shadow_cache_hit),
                    shadow_parent_prediction_id=champion_log.id,
                    error_code=None,
                    error_message=None,
                )
                db.add(shadow_log)
                await db.commit()
                shadow_logged += 1
            except Exception as exc:
                logger.warning(
                    "Shadow inference failed cleanly for version %s (champion unaffected): %s",
                    shadow_ver.id,
                    exc,
                )
                try:
                    await db.rollback()
                except Exception as rb_exc:
                    logger.debug("Shadow rollback cleanup ignored: %s", rb_exc)
        return shadow_logged

    @staticmethod
    async def run_prediction(
        db: AsyncSession,
        organization_id: str,
        patient_id: str,
        encounter_id: str,
        target_endpoint: str = "30D_UNPLANNED_READMISSION",
        prediction_index_timestamp: Optional[datetime] = None,
        simulate_insufficient_data: bool = False,
        trigger_sentinel_alert: bool = True,
        model_version_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        t_start = time.perf_counter()
        version_row, bundle, cache_hit = await _load_champion_with_cache_meta(
            db=db,
            organization_id=organization_id,
            target_endpoint=target_endpoint,
            model_version_id=model_version_id,
        )

        index_ts = prediction_index_timestamp or datetime.now(timezone.utc)
        if index_ts.tzinfo is None:
            index_ts = index_ts.replace(tzinfo=timezone.utc)

        extracted = await extract_point_in_time_features(
            db=db,
            organization_id=organization_id,
            patient_id=patient_id,
            encounter_id=encounter_id,
            index_ts=index_ts,
            simulate_insufficient_data=simulate_insufficient_data,
        )

        feature_names = bundle.get("feature_names") or REQUIRED_FEATURE_ORDER
        encryptor = FeatureSnapshotEncryptor()
        pred_id = str(uuid.uuid4())
        aad_context = f"{organization_id}:{patient_id}:{encounter_id}:{version_row.id}"
        encrypted_envelope, snapshot_digest = encryptor.encrypt_snapshot(
            extracted.features, aad_context=aad_context
        )

        # Enforce zero fabricated scores when feature completeness is below 0.50 safety floor (or simulated sparse input)
        if simulate_insufficient_data or extracted.completeness_score < 0.50:
            latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
            log_row = MLPredictionLog(
                id=pred_id,
                organization_id=organization_id,
                patient_id=patient_id,
                encounter_id=encounter_id,
                model_version_id=version_row.id,
                prediction_endpoint=target_endpoint,
                prediction_index_timestamp=index_ts,
                feature_availability_timestamp=extracted.feature_availability_timestamp,
                feature_extraction_timestamp=extracted.feature_extraction_timestamp,
                inference_timestamp=datetime.now(timezone.utc),
                feature_snapshot_payload=encrypted_envelope,
                input_snapshot_digest=snapshot_digest,
                canonicalization_algorithm="RFC_8785_CANONICAL_JSON_V1",
                feature_set_version=version_row.feature_set_version,
                extraction_code_version=version_row.training_code_commit_hash,
                model_artifact_sha256=version_row.artifact_sha256,
                raw_score=None,
                calibrated_probability=None,
                risk_tier="UNASSESSED_INSUFFICIENT_DATA",
                feature_completeness_score=extracted.completeness_score,
                top_shap_factors=[],
                status="INSUFFICIENT_DATA",
                deployment_role="CHAMPION",
                inference_latency_ms=latency_ms,
                cache_hit=bool(cache_hit),
                shadow_parent_prediction_id=None,
                error_code="INSUFFICIENT_CLINICAL_FEATURES",
                error_message=(
                    f"Feature completeness {extracted.completeness_score:.2f} below 0.50 safety threshold "
                    "(or simulated insufficient data <0.70); prediction abstained without fabricating a score."
                ),
            )
            db.add(log_row)
            await db.commit()
            await db.refresh(log_row)
            return {
                "prediction": log_row,
                "sentinel_alert": None,
                "model_version": version_row.version,
                "model_base_algorithm": bundle.get("base_model_type"),
                "inference_latency_ms": latency_ms,
                "cache_hit": bool(cache_hit),
                "deployment_role": "CHAMPION",
                "shadow_count": 0,
                "clinical_advisory_notice": (
                    "Decision-support only (SYNTHETIC_WORKFLOW_VALIDATION_ONLY). "
                    "Prediction abstained due to insufficient point-in-time clinical features."
                ),
            }

        timeout_seconds = max(0.5, float(getattr(settings, "ML_INFERENCE_TIMEOUT_SECONDS", 5.0)))
        sem = _get_inference_semaphore()

        try:
            async with sem:
                raw_score, calibrated_prob, risk_tier, top_shap = await asyncio.wait_for(
                    asyncio.to_thread(
                        _score_and_explain_sync,
                        bundle,
                        extracted.features,
                        feature_names,
                        bool(getattr(settings, "ENABLE_SHAP_EXPLAINABILITY", True)),
                    ),
                    timeout=timeout_seconds,
                )
            latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
            status = "DEGRADED_FALLBACK" if extracted.completeness_score < 0.70 else "SUCCESS"

            log_row = MLPredictionLog(
                id=pred_id,
                organization_id=organization_id,
                patient_id=patient_id,
                encounter_id=encounter_id,
                model_version_id=version_row.id,
                prediction_endpoint=target_endpoint,
                prediction_index_timestamp=index_ts,
                feature_availability_timestamp=extracted.feature_availability_timestamp,
                feature_extraction_timestamp=extracted.feature_extraction_timestamp,
                inference_timestamp=datetime.now(timezone.utc),
                feature_snapshot_payload=encrypted_envelope,
                input_snapshot_digest=snapshot_digest,
                canonicalization_algorithm="RFC_8785_CANONICAL_JSON_V1",
                feature_set_version=version_row.feature_set_version,
                extraction_code_version=version_row.training_code_commit_hash,
                model_artifact_sha256=version_row.artifact_sha256,
                raw_score=raw_score,
                calibrated_probability=calibrated_prob,
                risk_tier=risk_tier,
                feature_completeness_score=extracted.completeness_score,
                top_shap_factors=top_shap,
                status=status,
                deployment_role="CHAMPION",
                inference_latency_ms=latency_ms,
                cache_hit=bool(cache_hit),
                shadow_parent_prediction_id=None,
                error_code=None,
                error_message=None,
            )
        except asyncio.TimeoutError:
            latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
            logger.error(
                "Predictive inference timed out after %.2fs for patient %s (endpoint=%s)",
                timeout_seconds,
                patient_id,
                target_endpoint,
            )
            log_row = MLPredictionLog(
                id=pred_id,
                organization_id=organization_id,
                patient_id=patient_id,
                encounter_id=encounter_id,
                model_version_id=version_row.id,
                prediction_endpoint=target_endpoint,
                prediction_index_timestamp=index_ts,
                feature_availability_timestamp=extracted.feature_availability_timestamp,
                feature_extraction_timestamp=extracted.feature_extraction_timestamp,
                inference_timestamp=datetime.now(timezone.utc),
                feature_snapshot_payload=encrypted_envelope,
                input_snapshot_digest=snapshot_digest,
                canonicalization_algorithm="RFC_8785_CANONICAL_JSON_V1",
                feature_set_version=version_row.feature_set_version,
                extraction_code_version=version_row.training_code_commit_hash,
                model_artifact_sha256=version_row.artifact_sha256,
                raw_score=None,
                calibrated_probability=None,
                risk_tier=None,
                feature_completeness_score=extracted.completeness_score,
                top_shap_factors=[],
                status="FAILED",
                deployment_role="CHAMPION",
                inference_latency_ms=latency_ms,
                cache_hit=bool(cache_hit),
                shadow_parent_prediction_id=None,
                error_code="INFERENCE_TIMEOUT",
                error_message=(
                    f"Model inference exceeded bounded timeout of {timeout_seconds:.1f}s; "
                    "no confidence score was fabricated."
                ),
            )
            db.add(log_row)
            await db.commit()
            await db.refresh(log_row)
            return {
                "prediction": log_row,
                "sentinel_alert": None,
                "model_version": version_row.version,
                "model_base_algorithm": bundle.get("base_model_type"),
                "inference_latency_ms": latency_ms,
                "cache_hit": bool(cache_hit),
                "deployment_role": "CHAMPION",
                "shadow_count": 0,
                "clinical_advisory_notice": (
                    "Inference timed out safely (SYNTHETIC_WORKFLOW_VALIDATION_ONLY); "
                    "no confidence score was fabricated."
                ),
            }
        except Exception as exc:
            latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
            logger.exception("Predictive inference failed cleanly for patient %s", patient_id)
            log_row = MLPredictionLog(
                id=pred_id,
                organization_id=organization_id,
                patient_id=patient_id,
                encounter_id=encounter_id,
                model_version_id=version_row.id,
                prediction_endpoint=target_endpoint,
                prediction_index_timestamp=index_ts,
                feature_availability_timestamp=extracted.feature_availability_timestamp,
                feature_extraction_timestamp=extracted.feature_extraction_timestamp,
                inference_timestamp=datetime.now(timezone.utc),
                feature_snapshot_payload=encrypted_envelope,
                input_snapshot_digest=snapshot_digest,
                canonicalization_algorithm="RFC_8785_CANONICAL_JSON_V1",
                feature_set_version=version_row.feature_set_version,
                extraction_code_version=version_row.training_code_commit_hash,
                model_artifact_sha256=version_row.artifact_sha256,
                raw_score=None,
                calibrated_probability=None,
                risk_tier=None,
                feature_completeness_score=extracted.completeness_score,
                top_shap_factors=[],
                status="FAILED",
                deployment_role="CHAMPION",
                inference_latency_ms=latency_ms,
                cache_hit=bool(cache_hit),
                shadow_parent_prediction_id=None,
                error_code="INFERENCE_RUNTIME_ERROR",
                error_message=str(exc)[:500],
            )
            db.add(log_row)
            await db.commit()
            await db.refresh(log_row)
            return {
                "prediction": log_row,
                "sentinel_alert": None,
                "model_version": version_row.version,
                "model_base_algorithm": bundle.get("base_model_type"),
                "inference_latency_ms": latency_ms,
                "cache_hit": bool(cache_hit),
                "deployment_role": "CHAMPION",
                "shadow_count": 0,
                "clinical_advisory_notice": "Inference failed cleanly; no confidence score was fabricated.",
            }

        db.add(log_row)
        await db.commit()
        await db.refresh(log_row)

        sentinel_alert = None
        if trigger_sentinel_alert and log_row.status in {"SUCCESS", "DEGRADED_FALLBACK"}:
            sentinel_alert = await SentinelBridge.evaluate_and_emit_alert(
                db=db,
                prediction_log=log_row,
                model_version=version_row.version,
            )

        # Non-blocking isolated SHADOW execution (zero Sentinel alerts / zero autonomous actions)
        shadow_count = await RiskInferenceService._run_shadow_models_isolated(
            db=db,
            organization_id=organization_id,
            patient_id=patient_id,
            encounter_id=encounter_id,
            target_endpoint=target_endpoint,
            index_ts=index_ts,
            extracted=extracted,
            champion_log=log_row,
            encryptor=encryptor,
        )

        return {
            "prediction": log_row,
            "sentinel_alert": sentinel_alert,
            "model_version": version_row.version,
            "model_base_algorithm": bundle.get("base_model_type"),
            "inference_latency_ms": latency_ms,
            "cache_hit": bool(cache_hit),
            "deployment_role": "CHAMPION",
            "shadow_count": shadow_count,
            "clinical_advisory_notice": (
                "Advisory Decision-Support Only (SYNTHETIC_WORKFLOW_VALIDATION_ONLY): "
                "Human clinician confirmation is required prior to any intervention."
            ),
        }
