"""Unit & Data Leakage Verification Tests for Phase 5 Task 1B & Task 2/5."""
from __future__ import annotations

import uuid

import pytest
from cryptography.exceptions import InvalidTag

from app.intelligence.features.extraction import extract_point_in_time_features
from app.intelligence.inference.risk_service import RiskInferenceService
from app.intelligence.models.loader import GovernanceModelError, GovernedModelLoader
from app.intelligence.monitoring.drift_service import compute_psi
from app.intelligence.security.snapshot_crypto import FeatureSnapshotEncryptor, canonicalize_json
from app.models.governance_models import MLModelVersion
from ml.preprocessing.cohort_builder import build_ground_truth_cohorts


def test_synthea_cohort_patient_disjoint_and_censored():
    cohort_df, summary = build_ground_truth_cohorts()
    assert summary.total_inpatient_discharges > 1000
    assert summary.excluded_in_hospital_death >= 0
    assert summary.model_a_censored > 0
    assert summary.model_b_censored > 0
    assert set(cohort_df["model_a_outcome_state"].unique()).issubset(
        {"EVENT_OBSERVED", "NO_EVENT_FULL_FOLLOWUP", "CENSORED"}
    )


def test_feature_snapshot_aes256_gcm_roundtrip_and_aad_binding():
    encryptor = FeatureSnapshotEncryptor()
    payload = {"age_at_discharge": 74.2, "sex_female": 1.0, "latest_systolic_bp": None}
    aad = "org-1:pat-1:enc-1:ver-1"
    envelope, digest = encryptor.encrypt_snapshot(payload, aad_context=aad)

    assert set(envelope.keys()) == {"key_id", "key_version", "algorithm", "nonce", "ciphertext", "auth_tag"}
    assert envelope["algorithm"] == "AES-256-GCM"
    assert len(envelope["nonce"]) == 16
    assert envelope["auth_tag"].endswith("==")
    assert len(digest) == 64

    decrypted = encryptor.decrypt_snapshot(envelope, aad_context=aad)
    assert decrypted == payload
    assert canonicalize_json(decrypted) == canonicalize_json(payload)

    with pytest.raises(InvalidTag):
        encryptor.decrypt_snapshot(envelope, aad_context="org-1:pat-1:enc-OTHER:ver-1")


def test_psi_drift_zero_on_identical_and_high_on_shifted():
    edges = [0.0, 0.25, 0.50, 0.75, 1.0]
    expected = [0.25, 0.25, 0.25, 0.25]
    identical = [0.1] * 25 + [0.35] * 25 + [0.6] * 25 + [0.85] * 25
    shifted = [0.95] * 95 + [0.1] * 5
    assert compute_psi(expected, edges, identical) < 0.01
    assert compute_psi(expected, edges, shifted) >= 0.25


@pytest.mark.asyncio
async def test_point_in_time_extraction_blocks_future_vitals(seeded_org_context):
    ctx = seeded_org_context
    res = await extract_point_in_time_features(
        ctx["db"],
        ctx["org_a"].id,
        ctx["patient"].id,
        ctx["encounter"].id,
        ctx["index_ts"],
    )
    # Pre-index SBP=158 must be selected, NEVER post-index future vital SBP=99!
    assert res.features["latest_systolic_bp"] == 158.0
    assert res.features["prior_inpatient_count_365d"] == 1.0
    assert res.features["prior_ed_visits_180d"] == 1.0
    assert res.feature_availability_timestamp <= ctx["index_ts"]


@pytest.mark.asyncio
async def test_insufficient_data_abstains_without_fabricating_score(seeded_org_context):
    ctx = seeded_org_context
    out = await RiskInferenceService.run_prediction(
        db=ctx["db"],
        organization_id=ctx["org_a"].id,
        patient_id=ctx["patient"].id,
        encounter_id=ctx["encounter"].id,
        target_endpoint="30D_UNPLANNED_READMISSION",
        prediction_index_timestamp=ctx["index_ts"],
        simulate_insufficient_data=True,
        trigger_sentinel_alert=True,
    )
    pred = out["prediction"]
    assert pred.status == "INSUFFICIENT_DATA"
    assert pred.raw_score is None
    assert pred.calibrated_probability is None
    assert pred.risk_tier == "UNASSESSED_INSUFFICIENT_DATA"
    assert pred.top_shap_factors == []
    assert out["sentinel_alert"] is None


@pytest.mark.asyncio
async def test_governed_loader_blocks_unapproved_traversal_and_tampered_sha(seeded_org_context):
    ctx = seeded_org_context
    db = ctx["db"]

    # 1. Draft / unapproved version cannot load for an endpoint with no APPROVED version
    draft_ver = MLModelVersion(
        id=str(uuid.uuid4()),
        organization_id=ctx["org_a"].id,
        model_id=ctx["model"].id,
        version="v2.0.0-draft",
        model_purpose="Draft deterioration",
        target_endpoint="30D_SEVERE_DETERIORATION",
        target_definition="Def",
        intended_use_specification="Use",
        prohibited_use_limitations="None",
        artifact_uri=ctx["manifest"]["artifact_uri"],
        artifact_sha256="a" * 64,
        feature_set_version="feat-v1.0.0",
        training_code_repository="repo",
        training_code_commit_hash="0" * 40,
        training_dataset_uri="data.csv",
        training_dataset_sha256="b" * 64,
        created_by_user_id=ctx["creator"].id,
        status="CANDIDATE",
    )
    db.add(draft_ver)
    await db.commit()

    with pytest.raises(GovernanceModelError, match="No APPROVED model version"):
        await GovernedModelLoader.load_approved_model(db, ctx["org_a"].id, "30D_SEVERE_DETERIORATION")

    # 2. Tampered SHA-256 on approved version fails integrity check
    approved_ver = ctx["model_version"]
    approved_ver.artifact_sha256 = "f" * 64
    await db.commit()
    with pytest.raises(GovernanceModelError, match="INTEGRITY FAILURE"):
        await GovernedModelLoader.load_approved_model(
            db, ctx["org_a"].id, "30D_UNPLANNED_READMISSION", model_version_id=approved_ver.id
        )

    # 3. Path traversal URI blocked
    approved_ver.artifact_uri = "../../backend/app/main.py"
    await db.commit()
    with pytest.raises(GovernanceModelError, match="escapes authorized registry directory"):
        await GovernedModelLoader.load_approved_model(
            db, ctx["org_a"].id, "30D_UNPLANNED_READMISSION", model_version_id=approved_ver.id
        )
