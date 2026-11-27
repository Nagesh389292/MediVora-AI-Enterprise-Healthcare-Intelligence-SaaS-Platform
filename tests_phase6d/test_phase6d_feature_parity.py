"""
Phase 6D Feature Parity, Plausibility Clamping, Temporal Leakage,
Non-Degenerate PSI Binning, and Deterministic Reproducibility Tests.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.intelligence.features.contracts import (
    FEATURE_CATALOG,
    FEATURE_SET_VERSION,
    FEATURE_SPECS_BY_NAME,
    REQUIRED_FEATURE_ORDER,
    validate_feature_value,
)
from app.intelligence.features.extraction import extract_point_in_time_features
from app.models.all_models import (
    Condition,
    Encounter,
    LabOrder,
    LabResult,
    Organization,
    Patient,
    Prescription,
    User,
    VitalSign,
)
from ml.preprocessing.feature_extractor import extract_features_for_cohort
from ml.training.train_models import (
    DEFAULT_TRAINING_CONFIG,
    _build_psi_bins,
    _train_endpoint,
)

ROOT_DIR = Path(__file__).resolve().parents[1]
SYNTHEA_CSV_DIR = ROOT_DIR / "ml" / "synthea" / "output" / "csv"
COHORT_CSV = ROOT_DIR / "ml" / "data" / "phase5_ground_truth_cohort.csv"


def test_canonical_contracts_and_plausibility_clamping():
    assert FEATURE_SET_VERSION == "feat-v1.0.0"
    assert len(FEATURE_CATALOG) == 16
    assert len(REQUIRED_FEATURE_ORDER) == 16

    assert validate_feature_value("latest_systolic_bp", 122.5) == 122.5
    assert validate_feature_value("latest_systolic_bp", 999.0) is None
    assert validate_feature_value("latest_systolic_bp", 10.0) is None
    assert validate_feature_value("latest_creatinine", -0.5) is None
    assert validate_feature_value("latest_glucose", float("nan")) is None
    assert validate_feature_value("latest_glucose", float("inf")) is None
    assert validate_feature_value("sex_female", 2.0) is None
    with pytest.raises(KeyError):
        validate_feature_value("nonexistent_feature", 1.0)


@pytest.mark.asyncio
async def test_online_extraction_clamps_out_of_range_and_blocks_future_leakage(phase6d_db):
    org = Organization(id="org-clamp", name="Clamp Test Org")
    doc = User(
        id="doc-clamp",
        organization_id=org.id,
        email="clamp@p6d.org",
        hashed_password="x",
        full_name="Dr Clamp",
        role="DOCTOR",
        is_active=True,
    )
    pat = Patient(
        id="pat-clamp",
        organization_id=org.id,
        mrn="MRN-CLAMP",
        first_name="Test",
        last_name="Clamp",
        date_of_birth="1960-01-01",
        gender="MALE",
    )
    phase6d_db.add_all([org, doc, pat])

    idx_ts = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    enc = Encounter(
        id="enc-clamp",
        organization_id=org.id,
        patient_id=pat.id,
        doctor_id=doc.id,
        encounter_type="INPATIENT",
        status="COMPLETED",
        started_at=idx_ts - timedelta(hours=24),
        ended_at=idx_ts,
    )
    # Implausible latest vital (must be skipped in favor of earlier plausible vital or clamped to None)
    v_bad = VitalSign(
        id="vit-bad",
        patient_id=pat.id,
        encounter_id=enc.id,
        systolic_bp=999,
        diastolic_bp=5,
        heart_rate=110,
        respiratory_rate=18,
        bmi=27.5,
        recorded_at=idx_ts - timedelta(hours=1),
    )
    # Future vital (> idx_ts) must NEVER leak
    v_future = VitalSign(
        id="vit-fut",
        patient_id=pat.id,
        encounter_id=enc.id,
        systolic_bp=120,
        diastolic_bp=80,
        heart_rate=72,
        respiratory_rate=16,
        bmi=24.0,
        recorded_at=idx_ts + timedelta(hours=2),
    )
    lo = LabOrder(
        id="lo-clamp",
        organization_id=org.id,
        patient_id=pat.id,
        encounter_id=enc.id,
        ordered_by=doc.id,
        status="COMPLETED",
        order_date=idx_ts - timedelta(hours=2),
    )
    lr_bad = LabResult(
        id="lr-bad",
        order_id=lo.id,
        test_name="Glucose",
        category="Biochemistry",
        result_value="5000",  # > max_plausible (900)
        unit="mg/dL",
        verified_at=idx_ts - timedelta(hours=1),
    )
    phase6d_db.add_all([enc, v_bad, v_future, lo, lr_bad])
    await phase6d_db.commit()

    res = await extract_point_in_time_features(
        phase6d_db, org.id, pat.id, enc.id, idx_ts
    )
    assert res.features["latest_systolic_bp"] is None
    assert res.features["latest_diastolic_bp"] is None
    assert res.features["latest_glucose"] is None
    assert res.features["latest_heart_rate"] == 110.0
    assert res.feature_availability_timestamp <= idx_ts


@pytest.mark.asyncio
async def test_pinned_online_offline_feature_parity_strict_1e6(phase6d_db, tmp_path: Path):
    """Proves exact <= 1e-6 feature parity between offline CSV pipeline and online ORM extractor."""
    csv_dir = tmp_path / "synthea_csv"
    csv_dir.mkdir(parents=True, exist_ok=True)

    # Exact 40 * 365.25 = 14610 days so age_at_discharge == 40.00 exactly
    idx_stop = datetime(2020, 1, 2, 12, 0, tzinfo=timezone.utc)
    idx_start = idx_stop - timedelta(hours=36)
    birth_dt = datetime(1980, 1, 2, 0, 0, tzinfo=timezone.utc)
    # 1980-01-02 to 2020-01-02 is 14610 days = 40.0 * 365.25 exact!
    assert (idx_stop - birth_dt).days / 365.25 == 40.0

    pat_id = "pat-parity-1"
    enc_id = "enc-parity-idx"

    pd.DataFrame(
        [
            {"Id": enc_id, "START": idx_start.isoformat(), "STOP": idx_stop.isoformat(), "PATIENT": pat_id, "ENCOUNTERCLASS": "inpatient"},
            {"Id": "enc-p-in", "START": (idx_start - timedelta(days=30)).isoformat(), "STOP": (idx_start - timedelta(days=28)).isoformat(), "PATIENT": pat_id, "ENCOUNTERCLASS": "inpatient"},
            {"Id": "enc-p-ed", "START": (idx_start - timedelta(days=15)).isoformat(), "STOP": (idx_start - timedelta(days=15) + timedelta(hours=4)).isoformat(), "PATIENT": pat_id, "ENCOUNTERCLASS": "emergency"},
            {"Id": "enc-p-out", "START": (idx_start - timedelta(days=10)).isoformat(), "STOP": (idx_start - timedelta(days=10) + timedelta(hours=1)).isoformat(), "PATIENT": pat_id, "ENCOUNTERCLASS": "ambulatory"},
        ]
    ).to_csv(csv_dir / "encounters.csv", index=False)

    obs_ts = (idx_stop - timedelta(hours=2)).isoformat()
    pd.DataFrame(
        [
            {"DATE": obs_ts, "PATIENT": pat_id, "DESCRIPTION": "Systolic Blood Pressure", "VALUE": 134.0},
            {"DATE": obs_ts, "PATIENT": pat_id, "DESCRIPTION": "Diastolic Blood Pressure", "VALUE": 82.0},
            {"DATE": obs_ts, "PATIENT": pat_id, "DESCRIPTION": "Heart rate", "VALUE": 78.0},
            {"DATE": obs_ts, "PATIENT": pat_id, "DESCRIPTION": "Respiratory rate", "VALUE": 18.0},
            {"DATE": obs_ts, "PATIENT": pat_id, "DESCRIPTION": "Body Mass Index", "VALUE": 26.4},
            {"DATE": obs_ts, "PATIENT": pat_id, "DESCRIPTION": "Glucose", "VALUE": 112.0},
            {"DATE": obs_ts, "PATIENT": pat_id, "DESCRIPTION": "Creatinine", "VALUE": 1.1},
            {"DATE": obs_ts, "PATIENT": pat_id, "DESCRIPTION": "Urea Nitrogen", "VALUE": 16.0},
        ]
    ).to_csv(csv_dir / "observations.csv", index=False)

    pd.DataFrame(
        [
            {"START": (idx_stop - timedelta(days=20)).isoformat(), "STOP": "", "PATIENT": pat_id, "CODE": "I10"},
            {"START": (idx_stop - timedelta(days=5)).isoformat(), "STOP": "", "PATIENT": pat_id, "CODE": "E11"},
        ]
    ).to_csv(csv_dir / "conditions.csv", index=False)

    pd.DataFrame(
        [
            {"START": (idx_stop - timedelta(days=3)).isoformat(), "STOP": "", "PATIENT": pat_id, "CODE": "RX1"},
        ]
    ).to_csv(csv_dir / "medications.csv", index=False)

    cohort_df = pd.DataFrame(
        [
            {
                "encounter_id": enc_id,
                "patient_id": pat_id,
                "index_start": idx_start.isoformat(),
                "index_stop": idx_stop.isoformat(),
                "birth_date": birth_dt.isoformat(),
                "gender": "F",
            }
        ]
    )
    offline_df, qa = extract_features_for_cohort(cohort_df, csv_dir=csv_dir)
    assert qa["lookahead_leakage_violations"] == 0
    offline_row = offline_df.iloc[0].to_dict()

    # Mirror same patient & records into SQLite ORM
    org = Organization(id="org-parity", name="Parity Org")
    doc = User(
        id="doc-parity",
        organization_id=org.id,
        email="parity@p6d.org",
        hashed_password="x",
        full_name="Dr Parity",
        role="DOCTOR",
        is_active=True,
    )
    pat = Patient(
        id=pat_id,
        organization_id=org.id,
        mrn="MRN-PARITY",
        first_name="Parity",
        last_name="Patient",
        date_of_birth="1980-01-02",
        gender="FEMALE",
    )
    phase6d_db.add_all([org, doc, pat])

    enc_idx = Encounter(
        id=enc_id,
        organization_id=org.id,
        patient_id=pat_id,
        doctor_id=doc.id,
        encounter_type="INPATIENT",
        status="COMPLETED",
        started_at=idx_start,
        ended_at=idx_stop,
    )
    enc_p1 = Encounter(
        id="enc-p-in",
        organization_id=org.id,
        patient_id=pat_id,
        doctor_id=doc.id,
        encounter_type="INPATIENT",
        status="COMPLETED",
        started_at=idx_start - timedelta(days=30),
        ended_at=idx_start - timedelta(days=28),
    )
    enc_p2 = Encounter(
        id="enc-p-ed",
        organization_id=org.id,
        patient_id=pat_id,
        doctor_id=doc.id,
        encounter_type="EMERGENCY",
        status="COMPLETED",
        started_at=idx_start - timedelta(days=15),
        ended_at=idx_start - timedelta(days=15) + timedelta(hours=4),
    )
    enc_p3 = Encounter(
        id="enc-p-out",
        organization_id=org.id,
        patient_id=pat_id,
        doctor_id=doc.id,
        encounter_type="AMBULATORY",
        status="COMPLETED",
        started_at=idx_start - timedelta(days=10),
        ended_at=idx_start - timedelta(days=10) + timedelta(hours=1),
    )
    vit = VitalSign(
        id="vit-parity",
        patient_id=pat_id,
        encounter_id=enc_id,
        systolic_bp=134.0,
        diastolic_bp=82.0,
        heart_rate=78.0,
        respiratory_rate=18.0,
        bmi=26.4,
        recorded_at=idx_stop - timedelta(hours=2),
    )
    lo = LabOrder(
        id="lo-parity",
        organization_id=org.id,
        patient_id=pat_id,
        encounter_id=enc_id,
        ordered_by=doc.id,
        status="COMPLETED",
        order_date=idx_stop - timedelta(hours=3),
    )
    labs = [
        LabResult(id="lr-p1", order_id=lo.id, test_name="Glucose", category="Biochemistry", result_value="112.0", unit="mg/dL", verified_at=idx_stop - timedelta(hours=2)),
        LabResult(id="lr-p2", order_id=lo.id, test_name="Creatinine", category="Biochemistry", result_value="1.1", unit="mg/dL", verified_at=idx_stop - timedelta(hours=2)),
        LabResult(id="lr-p3", order_id=lo.id, test_name="Urea Nitrogen", category="Biochemistry", result_value="16.0", unit="mg/dL", verified_at=idx_stop - timedelta(hours=2)),
    ]
    conds = [
        Condition(id="c-p1", patient_id=pat_id, encounter_id=enc_id, description="I10", clinical_status="ACTIVE", recorded_at=idx_stop - timedelta(days=20)),
        Condition(id="c-p2", patient_id=pat_id, encounter_id=enc_id, description="E11", clinical_status="ACTIVE", recorded_at=idx_stop - timedelta(days=5)),
    ]
    rx = Prescription(id="rx-p1", encounter_id=enc_id, patient_id=pat_id, doctor_id=doc.id, status="ACTIVE", signed_at=idx_stop - timedelta(days=3))

    phase6d_db.add_all([enc_idx, enc_p1, enc_p2, enc_p3, vit, lo, *labs, *conds, rx])
    await phase6d_db.commit()

    online_res = await extract_point_in_time_features(phase6d_db, org.id, pat_id, enc_id, idx_stop)
    for fname in REQUIRED_FEATURE_ORDER:
        off_v = float(offline_row[fname])
        on_v = float(online_res.features[fname])
        assert abs(on_v - off_v) <= 1e-6, f"Parity mismatch on {fname}: online={on_v}, offline={off_v}"


@pytest.mark.asyncio
async def test_real_synthea_cohort_row_offline_extraction_sanity():
    """Verify real Synthea CSV cohort builds cleanly with 0 leakage & bounded features."""
    if not SYNTHEA_CSV_DIR.exists() or not COHORT_CSV.exists():
        pytest.skip("Synthea CSV assets not available in workspace.")
    cohort_df = pd.read_csv(COHORT_CSV).head(5)
    feat_df, qa = extract_features_for_cohort(cohort_df, csv_dir=SYNTHEA_CSV_DIR)
    assert qa["feature_count"] == 16
    assert qa["lookahead_leakage_violations"] == 0
    assert len(feat_df) == 5
    for fname in REQUIRED_FEATURE_ORDER:
        spec = FEATURE_SPECS_BY_NAME[fname]
        vals = feat_df[fname].dropna()
        assert ((vals >= spec.min_plausible) & (vals <= spec.max_plausible)).all()


def test_non_degenerate_baseline_psi_bins():
    # Binary {0, 1} must split cleanly into 2 bins [-0.5, 0.5, 1.5]
    sex_bins = _build_psi_bins(np.array([0.0, 1.0, 0.0, 1.0, 1.0]), n_bins=8)
    assert len(sex_bins["edges"]) == 3
    assert len(sex_bins["proportions"]) == 2
    assert math.isclose(sum(sex_bins["proportions"]), 1.0, rel_tol=1e-4)

    # Skewed continuous distribution (e.g. index_los_hours mostly 24.0 with tail) must not collapse to 1 bin
    skewed_los = np.array([24.0] * 80 + [48.0, 72.0, 96.0, 120.0, 168.0, 240.0])
    los_bins = _build_psi_bins(skewed_los, n_bins=8)
    assert len(los_bins["edges"]) >= 4
    assert len(los_bins["proportions"]) == len(los_bins["edges"]) - 1

    # Constant feature still creates >1 bin rather than [-1e9, 1e9]
    const_bins = _build_psi_bins(np.array([10.0, 10.0, 10.0]), n_bins=8)
    assert len(const_bins["edges"]) >= 3


def test_deterministic_training_reproducibility(tmp_path: Path):
    """Training twice with identical seed=42 produces identical CV selection, threshold, & holdout metrics."""
    from ml.preprocessing.cohort_builder import CohortAuditSummary

    rng = np.random.default_rng(42)
    n_rows = 120
    rows = []
    for i in range(n_rows):
        pat_idx = i // 2
        label = 1 if (pat_idx % 3 == 0) else 0
        rows.append(
            {
                "encounter_id": f"enc-rep-{i}",
                "patient_id": f"pat-rep-{pat_idx}",
                "index_stop": f"2025-01-{(i % 28) + 1:02d}T12:00:00+00:00",
                "birth_date": "1950-01-01" if label else "1985-01-01",
                "gender": "M" if pat_idx % 2 == 0 else "F",
                "model_a_label": float(label),
                "model_a_outcome_state": "EVENT_OBSERVED" if label else "NO_EVENT_FULL_FOLLOWUP",
                "age_at_discharge": float(75.0 if label else 40.0) + float(rng.normal(0, 3)),
                "sex_female": float(pat_idx % 2),
                "index_los_hours": float(72.0 if label else 24.0),
                "prior_inpatient_count_365d": float(3 if label else 0),
                "prior_ed_visits_180d": float(2 if label else 0),
                "prior_outpatient_visits_180d": 2.0,
                "latest_systolic_bp": float(150.0 if label else 120.0) + float(rng.normal(0, 5)),
                "latest_diastolic_bp": 80.0,
                "latest_heart_rate": float(102.0 if label else 72.0),
                "latest_respiratory_rate": 18.0,
                "latest_bmi": 27.0,
                "latest_glucose": float(180.0 if label else 95.0),
                "latest_creatinine": 1.1,
                "latest_urea_nitrogen": 18.0,
                "active_conditions_count": float(8 if label else 2),
                "active_medications_count": float(6 if label else 1),
            }
        )
    merged = pd.DataFrame(rows)
    summary = CohortAuditSummary(
        dataset_source="synthetic_reproducibility_fixture",
        dataset_evidence_scope="SYNTHETIC_WORKFLOW_VALIDATION_ONLY",
        total_patients=60,
        total_inpatient_discharges=n_rows,
        eligible_model_a_rows=n_rows,
        model_a_positive=int(merged["model_a_label"].sum()),
        model_a_negative=int(n_rows - merged["model_a_label"].sum()),
        model_a_censored=0,
        eligible_model_b_rows=0,
        model_b_positive=0,
        model_b_negative=0,
        model_b_censored=0,
        excluded_in_hospital_death=0,
        dataset_sha256="0" * 64,
    )

    cfg = json.loads(json.dumps(DEFAULT_TRAINING_CONFIG))
    cfg["version"] = "v1.1.0-repro"
    cfg["seed"] = 42
    cfg["cv_splits"] = 3
    cfg["candidate_grids"] = {"logistic_regression": {"C": [0.5, 1.0]}}

    m1 = _train_endpoint(
        merged,
        "30D_UNPLANNED_READMISSION",
        "medivora_readmission_30d",
        "model_a_label",
        "model_a_outcome_state",
        summary,
        "0" * 40,
        config=cfg,
        registry_dir=tmp_path / "reg1",
    )
    m2 = _train_endpoint(
        merged,
        "30D_UNPLANNED_READMISSION",
        "medivora_readmission_30d",
        "model_a_label",
        "model_a_outcome_state",
        summary,
        "0" * 40,
        config=cfg,
        registry_dir=tmp_path / "reg2",
    )
    assert m1["operating_threshold_selected"] == m2["operating_threshold_selected"]
    assert m1["calibrated_champion_holdout"] == m2["calibrated_champion_holdout"]
    assert m1["base_algorithm"] == m2["base_algorithm"]
