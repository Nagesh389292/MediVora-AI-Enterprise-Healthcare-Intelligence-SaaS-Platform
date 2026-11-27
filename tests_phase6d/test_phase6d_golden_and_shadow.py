"""
Phase 6D Golden Regression Suite, Signed Manifest / LRU Cache Verification,
and Isolated SHADOW Candidate Dual-Scoring Tests.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy.future import select

from app.intelligence.inference.risk_service import RiskInferenceService, _score_and_explain_sync
from app.intelligence.models.artifact_store import (
    compute_manifest_signature,
    verify_manifest_signature,
)
from app.intelligence.models.loader import GovernanceModelError, GovernedModelLoader
from app.intelligence.sentinel.sentinel_bridge import SentinelBridge
from app.models.all_models import (
    AlertNotification,
    Encounter,
    Patient,
    SafetySurveillanceAlert,
    VitalSign,
)
from app.models.governance_models import MLPredictionLog
from tests_phase6d.conftest import approve_version_as_governed

ROOT_DIR = Path(__file__).resolve().parents[1]
EVAL_REPORT = ROOT_DIR / "docs" / "ml" / "model_evaluation_report.json"


def test_golden_regression_deterministic_scoring_vectors():
    """Verify deterministic raw/calibrated probabilities, risk tiers & SHAP ordering on pinned vectors."""
    import joblib

    report = json.loads(EVAL_REPORT.read_text(encoding="utf-8"))
    manifest = report["models"]["30D_UNPLANNED_READMISSION"]
    bundle = joblib.load(ROOT_DIR / manifest["artifact_uri"])
    fnames = bundle["feature_names"]

    low_risk_vec = {
        "age_at_discharge": 32.0,
        "sex_female": 1.0,
        "index_los_hours": 18.0,
        "prior_inpatient_count_365d": 0.0,
        "prior_ed_visits_180d": 0.0,
        "prior_outpatient_visits_180d": 1.0,
        "latest_systolic_bp": 118.0,
        "latest_diastolic_bp": 76.0,
        "latest_heart_rate": 70.0,
        "latest_respiratory_rate": 16.0,
        "latest_bmi": 22.5,
        "latest_glucose": 90.0,
        "latest_creatinine": 0.8,
        "latest_urea_nitrogen": 12.0,
        "active_conditions_count": 1.0,
        "active_medications_count": 0.0,
    }
    high_risk_vec = {
        "age_at_discharge": 79.0,
        "sex_female": 0.0,
        "index_los_hours": 120.0,
        "prior_inpatient_count_365d": 6.0,
        "prior_ed_visits_180d": 4.0,
        "prior_outpatient_visits_180d": 5.0,
        "latest_systolic_bp": 164.0,
        "latest_diastolic_bp": 96.0,
        "latest_heart_rate": 112.0,
        "latest_respiratory_rate": 24.0,
        "latest_bmi": 33.5,
        "latest_glucose": 220.0,
        "latest_creatinine": 2.4,
        "latest_urea_nitrogen": 42.0,
        "active_conditions_count": 14.0,
        "active_medications_count": 9.0,
    }

    raw_lo, cal_lo, tier_lo, shap_lo = _score_and_explain_sync(bundle, low_risk_vec, fnames)
    raw_hi, cal_hi, tier_hi, shap_hi = _score_and_explain_sync(bundle, high_risk_vec, fnames)

    # Repeatability check (bit-for-bit identical on pinned vectors)
    raw_hi_2, cal_hi_2, tier_hi_2, shap_hi_2 = _score_and_explain_sync(bundle, high_risk_vec, fnames)
    assert (raw_hi, cal_hi, tier_hi, shap_hi) == (raw_hi_2, cal_hi_2, tier_hi_2, shap_hi_2)

    assert 0.0 <= cal_lo < cal_hi <= 1.0
    assert 0.0 <= raw_lo < raw_hi <= 1.0
    assert tier_lo in {"LOW", "MODERATE"}
    assert tier_hi in {"HIGH", "CRITICAL"}
    assert len(shap_hi) == 5
    assert shap_hi[0]["feature_name"] in fnames


@pytest.mark.asyncio
async def test_golden_end_to_end_normal_high_risk_clamped_degraded_and_abstention(seeded_phase6d_context):
    ctx = seeded_phase6d_context
    db = ctx["db"]

    # 1. High-risk seeded patient -> SUCCESS + clinical advisory notice with synthetic disclaimer
    hi_out = await RiskInferenceService.run_prediction(
        db=db,
        organization_id=ctx["org_a"].id,
        patient_id=ctx["patient"].id,
        encounter_id=ctx["encounter"].id,
        target_endpoint="30D_UNPLANNED_READMISSION",
        prediction_index_timestamp=ctx["index_ts"],
    )
    hi_pred = hi_out["prediction"]
    assert hi_pred.status in {"SUCCESS", "DEGRADED_FALLBACK"}
    assert hi_pred.calibrated_probability is not None
    assert "SYNTHETIC_WORKFLOW_VALIDATION_ONLY" in hi_out["clinical_advisory_notice"]

    # 2. Normal low-risk patient with out-of-range vital clamped cleanly
    idx_ts = datetime.now(timezone.utc) - timedelta(days=10)
    pat_norm = Patient(
        id="pat-p6d-norm",
        organization_id=ctx["org_a"].id,
        mrn="MRN-P6D-NORM",
        first_name="Neha",
        last_name="Rao",
        date_of_birth="1995-05-01",
        gender="FEMALE",
    )
    enc_norm = Encounter(
        id="enc-p6d-norm",
        organization_id=ctx["org_a"].id,
        patient_id=pat_norm.id,
        doctor_id=ctx["doctor"].id,
        encounter_type="INPATIENT",
        status="COMPLETED",
        started_at=idx_ts - timedelta(hours=12),
        ended_at=idx_ts,
    )
    # Out-of-range SBP=999 must be clamped to None, reducing completeness cleanly without crashing
    vit_norm = VitalSign(
        id="vit-p6d-norm",
        patient_id=pat_norm.id,
        encounter_id=enc_norm.id,
        systolic_bp=999,
        diastolic_bp=76,
        heart_rate=72,
        respiratory_rate=16,
        bmi=22.0,
        recorded_at=idx_ts - timedelta(hours=1),
    )
    db.add_all([pat_norm, enc_norm, vit_norm])
    await db.commit()

    norm_out = await RiskInferenceService.run_prediction(
        db=db,
        organization_id=ctx["org_a"].id,
        patient_id=pat_norm.id,
        encounter_id=enc_norm.id,
        target_endpoint="30D_UNPLANNED_READMISSION",
        prediction_index_timestamp=idx_ts,
    )
    assert norm_out["prediction"].status == "SUCCESS"
    assert norm_out["prediction"].calibrated_probability < hi_pred.calibrated_probability

    # 3. Degraded completeness (0.50 <= completeness < 0.70): patient with NO vitals and NO labs (8/16 = 0.50)
    pat_deg = Patient(
        id="pat-p6d-deg",
        organization_id=ctx["org_a"].id,
        mrn="MRN-P6D-DEG",
        first_name="Degraded",
        last_name="Case",
        date_of_birth="1980-01-01",
        gender="MALE",
    )
    enc_deg = Encounter(
        id="enc-p6d-deg",
        organization_id=ctx["org_a"].id,
        patient_id=pat_deg.id,
        doctor_id=ctx["doctor"].id,
        encounter_type="INPATIENT",
        status="COMPLETED",
        started_at=idx_ts - timedelta(hours=8),
        ended_at=idx_ts,
    )
    db.add_all([pat_deg, enc_deg])
    await db.commit()

    deg_out = await RiskInferenceService.run_prediction(
        db=db,
        organization_id=ctx["org_a"].id,
        patient_id=pat_deg.id,
        encounter_id=enc_deg.id,
        target_endpoint="30D_UNPLANNED_READMISSION",
        prediction_index_timestamp=idx_ts,
    )
    assert deg_out["prediction"].feature_completeness_score == pytest.approx(0.50, abs=1e-4)
    assert deg_out["prediction"].status == "DEGRADED_FALLBACK"

    # 4. Completeness < 0.50 abstention (simulate_insufficient_data=True -> 2/16 = 0.125)
    abs_out = await RiskInferenceService.run_prediction(
        db=db,
        organization_id=ctx["org_a"].id,
        patient_id=pat_deg.id,
        encounter_id=enc_deg.id,
        target_endpoint="30D_UNPLANNED_READMISSION",
        prediction_index_timestamp=idx_ts,
        simulate_insufficient_data=True,
    )
    abs_pred = abs_out["prediction"]
    assert abs_pred.status == "INSUFFICIENT_DATA"
    assert abs_pred.raw_score is None
    assert abs_pred.calibrated_probability is None
    assert abs_pred.risk_tier == "UNASSESSED_INSUFFICIENT_DATA"
    assert abs_pred.top_shap_factors == []
    assert abs_out["sentinel_alert"] is None


@pytest.mark.asyncio
async def test_manifest_signature_verification_and_lru_cache_hits(seeded_phase6d_context):
    ctx = seeded_phase6d_context
    db = ctx["db"]
    ver = ctx["model_version"]

    sig = compute_manifest_signature(
        target_endpoint=ver.target_endpoint,
        version=ver.version,
        artifact_sha256=ver.artifact_sha256,
    )
    assert verify_manifest_signature(
        target_endpoint=ver.target_endpoint,
        version=ver.version,
        artifact_sha256=ver.artifact_sha256,
        signature=sig,
        require_signature=True,
    )
    assert not verify_manifest_signature(
        target_endpoint=ver.target_endpoint,
        version=ver.version,
        artifact_sha256=ver.artifact_sha256,
        signature=None,
        require_signature=True,
    )

    # First load is cache miss; second load is cache hit
    ver.manifest_signature = sig
    await db.commit()
    _, _, hit_1 = await GovernedModelLoader.load_approved_model_with_meta(
        db, ctx["org_a"].id, "30D_UNPLANNED_READMISSION", model_version_id=ver.id
    )
    _, _, hit_2 = await GovernedModelLoader.load_approved_model_with_meta(
        db, ctx["org_a"].id, "30D_UNPLANNED_READMISSION", model_version_id=ver.id
    )
    assert hit_1 is False
    assert hit_2 is True

    # Invalid signature must fail closed
    GovernedModelLoader.clear_model_cache()
    ver.manifest_signature = "0" * 64
    await db.commit()
    with pytest.raises(GovernanceModelError, match="MANIFEST SIGNATURE FAILURE"):
        await GovernedModelLoader.load_approved_model_with_meta(
            db, ctx["org_a"].id, "30D_UNPLANNED_READMISSION", model_version_id=ver.id
        )


@pytest.mark.asyncio
async def test_shadow_candidate_dual_scoring_emits_zero_clinical_alerts(seeded_phase6d_context):
    ctx = seeded_phase6d_context
    db = ctx["db"]

    # Stage an APPROVED SHADOW candidate version
    shadow_ver = await approve_version_as_governed(
        db,
        ctx["org_a"].id,
        ctx["model"].id,
        ctx["creator"].id,
        ctx["admin"].id,
        ctx["doctor"].id,
        version="v1.1.0-shadow",
        target_endpoint="30D_UNPLANNED_READMISSION",
        artifact_uri=ctx["manifest"]["artifact_uri"],
        artifact_sha256=ctx["manifest"]["artifact_sha256"],
        feature_set_version=ctx["manifest"]["feature_set_version"],
        deployment_stage="SHADOW",
    )

    # Use a low-risk patient so Champion emits NO alert; verify Shadow emits ZERO alerts/notifications
    idx_ts = datetime.now(timezone.utc) - timedelta(days=5)
    pat_low = Patient(
        id="pat-p6d-sh",
        organization_id=ctx["org_a"].id,
        mrn="MRN-P6D-SH",
        first_name="Low",
        last_name="Shadow",
        date_of_birth="1998-01-01",
        gender="FEMALE",
    )
    enc_low = Encounter(
        id="enc-p6d-sh",
        organization_id=ctx["org_a"].id,
        patient_id=pat_low.id,
        doctor_id=ctx["doctor"].id,
        encounter_type="INPATIENT",
        status="COMPLETED",
        started_at=idx_ts - timedelta(hours=10),
        ended_at=idx_ts,
    )
    db.add_all([pat_low, enc_low])
    await db.commit()

    out = await RiskInferenceService.run_prediction(
        db=db,
        organization_id=ctx["org_a"].id,
        patient_id=pat_low.id,
        encounter_id=enc_low.id,
        target_endpoint="30D_UNPLANNED_READMISSION",
        prediction_index_timestamp=idx_ts,
        trigger_sentinel_alert=True,
    )
    assert out["deployment_role"] == "CHAMPION"
    assert out["shadow_count"] == 1
    assert out["sentinel_alert"] is None

    logs = (
        await db.execute(
            select(MLPredictionLog).where(
                MLPredictionLog.organization_id == ctx["org_a"].id,
                MLPredictionLog.encounter_id == enc_low.id,
            )
        )
    ).scalars().all()
    assert len(logs) == 2
    roles = {log_item.deployment_role: log_item for log_item in logs}
    assert "CHAMPION" in roles and "SHADOW" in roles
    assert roles["SHADOW"].model_version_id == shadow_ver.id
    assert roles["SHADOW"].shadow_parent_prediction_id == roles["CHAMPION"].id

    # Assert ZERO alerts/notifications for this patient or referencing the shadow prediction
    alerts = (
        await db.execute(
            select(SafetySurveillanceAlert).where(
                SafetySurveillanceAlert.organization_id == ctx["org_a"].id,
                SafetySurveillanceAlert.patient_id == pat_low.id,
            )
        )
    ).scalars().all()
    notifs = (
        await db.execute(
            select(AlertNotification).where(
                AlertNotification.organization_id == ctx["org_a"].id,
                AlertNotification.patient_id == pat_low.id,
            )
        )
    ).scalars().all()
    assert len(alerts) == 0
    assert len(notifs) == 0

    overview = await SentinelBridge.get_sentinel_overview(db, ctx["org_a"].id)
    assert overview["autonomous_actions_executed"] == 0
