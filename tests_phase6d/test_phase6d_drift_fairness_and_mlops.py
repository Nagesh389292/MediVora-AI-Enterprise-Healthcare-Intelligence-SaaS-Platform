"""
Phase 6D Drift Monitoring (35d Outcome Maturation, Missingness Delta,
Decryption Error Escalation, Calibration Bins), Subgroup Fairness,
Atomic Champion Promotion / Rollback, and MLOpsDriftWorker Tests.
"""
from __future__ import annotations

import inspect
import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.future import select

from app.intelligence.governance.workflow_service import GovernanceWorkflowService
from app.intelligence.models.loader import GovernedModelLoader
from app.intelligence.monitoring.drift_service import DriftMonitoringService
from app.intelligence.monitoring.fairness import evaluate_subgroup_fairness
from app.intelligence.security.snapshot_crypto import FeatureSnapshotEncryptor
from app.models.all_models import (
    AlertNotification,
    AuditLog,
    Encounter,
    Patient,
    SafetySurveillanceAlert,
)
from app.models.governance_models import (
    ClinicalFollowupEvidenceRecord,
    MLGroundTruthOutcome,
    MLPredictionLog,
)
from app.workers.mlops_drift_worker import MLOpsDriftWorker
from tests_phase6d.conftest import approve_version_as_governed

ROOT_DIR = Path(__file__).resolve().parents[1]
EVAL_REPORT = ROOT_DIR / "docs" / "ml" / "model_evaluation_report.json"


def _make_valid_features(*, omit_age: bool = False) -> dict:
    return {
        "age_at_discharge": None if omit_age else 68.0,
        "sex_female": 1.0,
        "index_los_hours": 48.0,
        "prior_inpatient_count_365d": 1.0,
        "prior_ed_visits_180d": 1.0,
        "prior_outpatient_visits_180d": 2.0,
        "latest_systolic_bp": 135.0,
        "latest_diastolic_bp": 84.0,
        "latest_heart_rate": 82.0,
        "latest_respiratory_rate": 18.0,
        "latest_bmi": None if omit_age else 27.5,
        "latest_glucose": 118.0,
        "latest_creatinine": 1.1,
        "latest_urea_nitrogen": 18.0,
        "active_conditions_count": 4.0,
        "active_medications_count": 3.0,
    }


def _seed_prediction_log(
    *,
    org_id: str,
    patient_id: str,
    encounter_id: str,
    model_version_id: str,
    artifact_sha256: str,
    prob: float,
    inference_ts: datetime,
    index_ts: datetime,
    features: dict | None = None,
    corrupt_snapshot: bool = False,
) -> MLPredictionLog:
    encryptor = FeatureSnapshotEncryptor()
    aad = f"{org_id}:{patient_id}:{encounter_id}:{model_version_id}"
    if corrupt_snapshot:
        envelope = {
            "key_id": "bad-key",
            "key_version": "1",
            "algorithm": "AES-256-GCM",
            "nonce": "AAAAAAAAAAAAAAAA",
            "ciphertext": "corrupt-base64",
            "auth_tag": "badtag==",
        }
        digest = "0" * 64
    else:
        envelope, digest = encryptor.encrypt_snapshot(features or _make_valid_features(), aad_context=aad)

    return MLPredictionLog(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        patient_id=patient_id,
        encounter_id=encounter_id,
        model_version_id=model_version_id,
        prediction_endpoint="30D_UNPLANNED_READMISSION",
        prediction_index_timestamp=index_ts,
        feature_availability_timestamp=index_ts,
        feature_extraction_timestamp=index_ts,
        inference_timestamp=inference_ts,
        feature_snapshot_payload=envelope,
        input_snapshot_digest=digest,
        canonicalization_algorithm="RFC_8785_CANONICAL_JSON_V1",
        feature_set_version="feat-v1.0.0",
        extraction_code_version="0" * 40,
        model_artifact_sha256=artifact_sha256,
        raw_score=prob,
        calibrated_probability=prob,
        risk_tier="HIGH" if prob >= 0.45 else "LOW",
        feature_completeness_score=1.0,
        top_shap_factors=[],
        status="SUCCESS",
        deployment_role="CHAMPION",
    )


@pytest.mark.asyncio
async def test_30day_matured_outcome_lookup_calibration_bins_and_fairness(seeded_phase6d_context):
    sig = inspect.signature(DriftMonitoringService.compute_and_record_drift)
    assert sig.parameters["window_days"].default == 35

    ctx = seeded_phase6d_context
    db = ctx["db"]
    ver = ctx["model_version"]
    now_ts = datetime.now(timezone.utc)

    # Seed 5 matured 30-day outcomes whose predictions ran 36 days ago
    # (verifies both default 35d + explicit 7d lookback still joins matured outcomes cleanly)
    probs = [0.85, 0.72, 0.30, 0.15, 0.10]
    labels = ["EVENT_OBSERVED", "EVENT_OBSERVED", "NO_EVENT_FULL_FOLLOWUP", "NO_EVENT_FULL_FOLLOWUP", "NO_EVENT_FULL_FOLLOWUP"]
    for i, (prob, state) in enumerate(zip(probs, labels, strict=True)):
        pid = f"pat-mat-{i}"
        eid = f"enc-mat-{i}"
        pat = Patient(
            id=pid,
            organization_id=ctx["org_a"].id,
            mrn=f"MRN-MAT-{i}",
            first_name=f"Matured{i}",
            last_name="Patient",
            date_of_birth="1950-01-01" if i < 2 else "1990-01-01",
            gender="FEMALE" if i % 2 == 0 else "MALE",
        )
        idx_ts = now_ts - timedelta(days=36)
        enc = Encounter(
            id=eid,
            organization_id=ctx["org_a"].id,
            patient_id=pid,
            doctor_id=ctx["doctor"].id,
            encounter_type="INPATIENT",
            status="COMPLETED",
            started_at=idx_ts - timedelta(days=2),
            ended_at=idx_ts,
        )
        pred = _seed_prediction_log(
            org_id=ctx["org_a"].id,
            patient_id=pid,
            encounter_id=eid,
            model_version_id=ver.id,
            artifact_sha256=ver.artifact_sha256,
            prob=prob,
            inference_ts=idx_ts,
            index_ts=idx_ts,
        )
        ev = ClinicalFollowupEvidenceRecord(
            id=str(uuid.uuid4()),
            organization_id=ctx["org_a"].id,
            patient_id=pid,
            index_encounter_id=eid,
            target_endpoint="30D_UNPLANNED_READMISSION",
            evidence_source_type="REGIONAL_HIE_ADT_FEED",
            source_feed_identifier="hie-test-feed",
            source_receipt_identifier=f"rcpt-{i}-12345678",
            raw_payload_sha256=f"{i}" * 64,
            surveillance_start_timestamp=idx_ts,
            surveillance_end_timestamp=idx_ts + timedelta(days=32),
            coverage_days=32,
            verification_status="VERIFIED",
            verified_by_user_id=ctx["registrar"].id,
            verified_at=now_ts,
        )
        out = MLGroundTruthOutcome(
            id=str(uuid.uuid4()),
            organization_id=ctx["org_a"].id,
            patient_id=pid,
            index_encounter_id=eid,
            prediction_id=pred.id,
            evidence_record_id=ev.id,
            target_endpoint="30D_UNPLANNED_READMISSION",
            outcome_state=state,
            event_timestamp=idx_ts + timedelta(days=12) if state == "EVENT_OBSERVED" else None,
            observation_window_days=30,
            ascertainment_source="REGIONAL_HIE_ADT_FEED",
            adjudication_status="ACTIVE_VALID",
            is_training_eligible=True,
        )
        db.add_all([pat, enc, pred, ev, out])
    await db.commit()

    # Even with explicit window_days=7, lookback join matches the 36-day matured outcomes
    metric = await DriftMonitoringService.compute_and_record_drift(
        db=db,
        organization_id=ctx["org_a"].id,
        model_version_id=ver.id,
        window_days=7,
    )
    assert metric.expected_calibration_error is not None
    assert metric.brier_score is not None
    assert metric.observed_to_expected_ratio is not None
    assert len(metric.calibration_bins) == 10
    assert sum(b["count"] for b in metric.calibration_bins) == 5

    fairness = metric.subgroup_fairness_metrics
    assert fairness["overall"]["sample_size"] == 5
    assert "FEMALE" in fairness["subgroups"]["sex"]
    assert fairness["subgroups"]["sex"]["FEMALE"]["status"] == "INSUFFICIENT_SAMPLE_SIZE"
    assert "INSUFFICIENT_SAMPLE_SIZE" in fairness["subgroups"]["sex"]["FEMALE"]["parity_flags"]


@pytest.mark.asyncio
async def test_missingness_delta_alert_escalation_and_safety_alert(seeded_phase6d_context):
    ctx = seeded_phase6d_context
    db = ctx["db"]
    ver = ctx["model_version"]
    now_ts = datetime.now(timezone.utc)

    # Log 5 recent predictions with age_at_discharge=None (baseline missingness is 0.0 -> live 1.0, delta=+1.0)
    for i in range(5):
        pid = f"pat-miss-{i}"
        eid = f"enc-miss-{i}"
        pat = Patient(
            id=pid,
            organization_id=ctx["org_a"].id,
            mrn=f"MRN-MISS-{i}",
            first_name="Miss",
            last_name=f"Case{i}",
            date_of_birth="1970-01-01",
            gender="FEMALE",
        )
        enc = Encounter(
            id=eid,
            organization_id=ctx["org_a"].id,
            patient_id=pid,
            doctor_id=ctx["doctor"].id,
            encounter_type="INPATIENT",
            status="COMPLETED",
            started_at=now_ts - timedelta(days=2),
            ended_at=now_ts - timedelta(days=1),
        )
        pred = _seed_prediction_log(
            org_id=ctx["org_a"].id,
            patient_id=pid,
            encounter_id=eid,
            model_version_id=ver.id,
            artifact_sha256=ver.artifact_sha256,
            prob=0.25,
            inference_ts=now_ts - timedelta(hours=2),
            index_ts=now_ts - timedelta(days=1),
            features=_make_valid_features(omit_age=True),
        )
        db.add_all([pat, enc, pred])
    await db.commit()

    metric = await DriftMonitoringService.compute_and_record_drift(
        db=db,
        organization_id=ctx["org_a"].id,
        model_version_id=ver.id,
    )
    assert metric.missingness_drift_details["age_at_discharge"]["abs_delta"] >= 0.10
    assert metric.drift_alert_level in {"WARNING_MODERATE_DRIFT", "CRITICAL_DRIFT_RETRAIN"}
    assert metric.alert_dispatched is True

    alerts = (
        await db.execute(
            select(SafetySurveillanceAlert).where(
                SafetySurveillanceAlert.organization_id == ctx["org_a"].id,
                SafetySurveillanceAlert.alert_category == "ML_MODEL_DRIFT_DEGRADATION",
            )
        )
    ).scalars().all()
    assert len(alerts) >= 1
    assert alerts[0].trigger_features["evidence_scope"] == "SYNTHETIC_WORKFLOW_VALIDATION_ONLY"


@pytest.mark.asyncio
async def test_corrupt_snapshot_decryption_error_triggers_critical_alert(seeded_phase6d_context):
    ctx = seeded_phase6d_context
    db = ctx["db"]
    ver = ctx["model_version"]
    now_ts = datetime.now(timezone.utc)

    corrupt_pred = _seed_prediction_log(
        org_id=ctx["org_a"].id,
        patient_id=ctx["patient"].id,
        encounter_id=ctx["encounter"].id,
        model_version_id=ver.id,
        artifact_sha256=ver.artifact_sha256,
        prob=0.40,
        inference_ts=now_ts - timedelta(hours=1),
        index_ts=ctx["index_ts"],
        corrupt_snapshot=True,
    )
    db.add(corrupt_pred)
    await db.commit()

    metric = await DriftMonitoringService.compute_and_record_drift(
        db=db,
        organization_id=ctx["org_a"].id,
        model_version_id=ver.id,
    )
    assert metric.decryption_error_count == 1
    assert metric.drift_alert_level == "CRITICAL_DRIFT_RETRAIN"
    assert metric.alert_dispatched is True

    alerts = (
        await db.execute(
            select(SafetySurveillanceAlert).where(
                SafetySurveillanceAlert.organization_id == ctx["org_a"].id,
                SafetySurveillanceAlert.alert_category == "ML_MODEL_DRIFT_DEGRADATION",
            )
        )
    ).scalars().all()
    assert any(a.severity == "CRITICAL" and a.trigger_features.get("decryption_error_count") == 1 for a in alerts)

    notifs = (
        await db.execute(
            select(AlertNotification).where(
                AlertNotification.organization_id == ctx["org_a"].id,
                AlertNotification.alert_type == "ML_MODEL_DRIFT_DEGRADATION",
            )
        )
    ).scalars().all()
    assert len(notifs) >= 1

    audits = (
        await db.execute(
            select(AuditLog).where(
                AuditLog.organization_id == ctx["org_a"].id,
                AuditLog.action == "ML_DRIFT_ALERT_DISPATCHED",
            )
        )
    ).scalars().all()
    assert len(audits) >= 1


def test_fairness_evaluator_small_sample_and_disparity_detection():
    # 1. Small sample (< 30) must be marked INSUFFICIENT_SAMPLE_SIZE without fabricating parity
    small_recs = [
        {"y_true": 1 if i < 4 else 0, "y_prob": 0.8 if i < 3 else 0.1, "sex": "FEMALE", "age_bracket": ">=65", "race_ethnicity": None}
        for i in range(10)
    ]
    small_res = evaluate_subgroup_fairness(small_recs)
    assert small_res["disparity_detected"] is False
    assert small_res["subgroups"]["sex"]["FEMALE"]["status"] == "INSUFFICIENT_SAMPLE_SIZE"
    assert small_res["subgroups"]["sex"]["FEMALE"]["wilson_tpr_ci_95"] is not None
    assert "NOT_RECORDED_IN_EHR_SCHEMA" in small_res["subgroups"]["race_ethnicity"]

    # 2. Evaluated groups (N >= 30) with Equal Opportunity disparity + recorded race_ethnicity
    large_recs = []
    # Group FEMALE (N=35): high sensitivity (14/15 TP)
    for i in range(35):
        yt = 1 if i < 15 else 0
        yp = 0.80 if i < 14 else 0.15
        large_recs.append({"y_true": yt, "y_prob": yp, "sex": "FEMALE", "age_bracket": "40-64", "race_ethnicity": "ASIAN"})
    # Group MALE (N=35): low sensitivity (3/15 TP) -> Equal Opportunity disparity!
    for i in range(35):
        yt = 1 if i < 15 else 0
        yp = 0.80 if i < 3 else 0.15
        large_recs.append({"y_true": yt, "y_prob": yp, "sex": "MALE", "age_bracket": ">=65", "race_ethnicity": "WHITE"})

    large_res = evaluate_subgroup_fairness(large_recs)
    assert large_res["disparity_detected"] is True
    assert large_res["subgroups"]["sex"]["FEMALE"]["status"] == "EVALUATED"
    assert "EQUAL_OPPORTUNITY_DISPARITY" in large_res["subgroups"]["sex"]["MALE"]["parity_flags"]
    assert "ASIAN" in large_res["subgroups"]["race_ethnicity"]
    assert "WHITE" in large_res["subgroups"]["race_ethnicity"]

    # 3. Single-class slice must return auroc=None cleanly
    single_class = [{"y_true": 0, "y_prob": 0.1, "sex": "OTHER", "age_bracket": "18-39", "race_ethnicity": None} for _ in range(5)]
    sc_res = evaluate_subgroup_fairness(single_class)
    assert sc_res["subgroups"]["sex"]["OTHER"]["auroc"] is None


@pytest.mark.asyncio
async def test_atomic_promote_champion_and_rollback_workflow(seeded_phase6d_context):
    ctx = seeded_phase6d_context
    db = ctx["db"]
    v1 = ctx["model_version"]

    v2 = await approve_version_as_governed(
        db,
        ctx["org_a"].id,
        ctx["model"].id,
        ctx["creator"].id,
        ctx["admin"].id,
        ctx["doctor"].id,
        version="v1.1.0-cand",
        target_endpoint="30D_UNPLANNED_READMISSION",
        artifact_uri=ctx["manifest"]["artifact_uri"],
        artifact_sha256=ctx["manifest"]["artifact_sha256"],
        deployment_stage="SHADOW",
    )

    promoted = await GovernanceWorkflowService.promote_to_champion(
        db=db,
        organization_id=ctx["org_a"].id,
        model_version_id=v2.id,
        actor_user_id=ctx["admin"].id,
        review_notes="Promote v1.1.0-cand after shadow validation",
    )
    await db.refresh(v1)
    assert promoted.deployment_stage == "CHAMPION"
    assert v1.deployment_stage == "RETIRED"
    assert v1.status == "DEPRECATED"

    active_ver, _ = await GovernedModelLoader.load_approved_model(
        db, ctx["org_a"].id, "30D_UNPLANNED_READMISSION"
    )
    assert active_ver.id == v2.id

    # Rollback v2 -> REVOKED/RETIRED, falling back cleanly to LACE rule-based fallback since v1 was SUPERSEDED
    rb = await GovernanceWorkflowService.rollback_model_version(
        db=db,
        organization_id=ctx["org_a"].id,
        model_version_id=v2.id,
        actor_user_id=ctx["admin"].id,
        reason="Simulated calibration degradation rollback test",
    )
    await db.refresh(v2)
    assert v2.status == "RETIRED"
    assert v2.deployment_stage == "RETIRED"
    assert rb["fallback_mode"] == "RULE_BASED_LACE_BENCHMARK_FALLBACK"


@pytest.mark.asyncio
async def test_mlops_drift_worker_run_once_and_synthetic_boundary(seeded_phase6d_context):
    ctx = seeded_phase6d_context
    db = ctx["db"]

    # Build a sessionmaker bound to the same isolated SQLite engine used by phase6d_db
    session_factory = async_sessionmaker(bind=db.bind, class_=AsyncSession, expire_on_commit=False)
    worker = MLOpsDriftWorker(session_factory=session_factory, worker_id="test-p6d-worker", window_days=35)
    evaluated = await worker.run_once()
    assert evaluated >= 1
    assert worker.last_run_summary["errors"] == 0
    assert worker.last_run_summary["evaluated"] == evaluated

    metrics = await DriftMonitoringService.list_drift_metrics(db, ctx["org_a"].id, ctx["model_version"].id)
    assert len(metrics) >= 1


@pytest.mark.asyncio
async def test_mlflow_bridge_logs_run_without_bypassing_pg_governance(seeded_phase6d_context, tmp_path):
    """MLflow 3.18 logs experiment/artifact provenance while PG governance stays DRAFT/NONE (non-APPROVED)."""
    from ml.registry.mlflow_bridge import log_training_run, register_manifest_in_governance

    ctx = seeded_phase6d_context
    db = ctx["db"]
    art_dir = Path(ctx["manifest"]["artifact_uri"]).parent
    cand_manifest = {**ctx["manifest"], "version": "v1.1.0-mlflow"}
    db_file = (tmp_path / "mlflow_test.db").as_posix()
    mlflow_info = log_training_run(
        target_endpoint="30D_UNPLANNED_READMISSION",
        version="v1.1.0-mlflow",
        manifest=cand_manifest,
        artifact_dir=art_dir,
        tracking_uri=f"sqlite:///{db_file}",
        enabled=True,
    )
    assert mlflow_info["enabled"] is True
    assert mlflow_info["mlflow_run_id"]

    reg_ver = await register_manifest_in_governance(
        db=db,
        organization_id=ctx["org_a"].id,
        creator_user_id=ctx["creator"].id,
        model_name=ctx["model"].model_name,
        task_type="BINARY_CLASSIFICATION",
        clinical_domain="READMISSION_RISK",
        model_purpose="SYNTHETIC_WORKFLOW_VALIDATION_ONLY advisory risk model",
        intended_use_specification="Clinician advisory readmission stratification",
        prohibited_use_limitations="No autonomous clinical orders; requires dual approval",
        manifest=cand_manifest,
        mlflow_run_id=mlflow_info["mlflow_run_id"],
        mlflow_model_uri=mlflow_info["mlflow_model_uri"],
    )
    assert reg_ver.status == "DRAFT"
    assert reg_ver.deployment_stage == "NONE"
    assert reg_ver.mlflow_run_id == mlflow_info["mlflow_run_id"]
    assert reg_ver.manifest_signature is not None


    # Verify SYNTHETIC_WORKFLOW_VALIDATION_ONLY preserved on manifest
    report = json.loads(EVAL_REPORT.read_text(encoding="utf-8"))
    assert "SYNTHETIC_WORKFLOW_VALIDATION_ONLY" in report["evidence_disclaimer"]
    assert "SYNTHETIC_WORKFLOW_VALIDATION_ONLY" in ctx["manifest"]["evidence_disclaimer"]
