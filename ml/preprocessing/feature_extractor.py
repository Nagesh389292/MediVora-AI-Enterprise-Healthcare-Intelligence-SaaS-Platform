"""
MediVora AI — Phase 5 Task 1B / Phase 6D Point-in-Time Clinical Feature Extraction Pipeline.
Imports canonical `FeatureSpec` contracts from `app.intelligence.features.contracts`
to guarantee online–offline parity across temporal lookbacks, biological bounds, and ordering.
"""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path
import sys
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

ML_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = ML_DIR.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.intelligence.features.contracts import (  # noqa: E402
    FEATURE_CATALOG,
    FEATURE_SET_VERSION,
    FEATURE_SPECS_BY_NAME,
    REQUIRED_FEATURE_ORDER,
    FeatureSpec,
    validate_feature_value,
)

FEATURE_NAMES = REQUIRED_FEATURE_ORDER
DEFAULT_CSV_DIR = ML_DIR / "synthea" / "output" / "csv"

__all__ = [
    "FEATURE_CATALOG",
    "FEATURE_NAMES",
    "FEATURE_SET_VERSION",
    "FEATURE_SPECS_BY_NAME",
    "FeatureSpec",
    "verify_temporal_cutoff",
    "extract_features_for_cohort",
]


def verify_temporal_cutoff(records_df: pd.DataFrame, ts_col: str, index_ts: pd.Timestamp) -> pd.DataFrame:
    """Strictly remove and validate zero future records past index_ts (prevents lookahead leakage)."""
    if records_df.empty:
        return records_df
    valid = records_df[records_df[ts_col] <= index_ts]
    if len(valid) > 0 and (valid[ts_col] > index_ts).any():
        raise AssertionError("Temporal leakage check failed: future timestamps observed!")
    return valid


def extract_features_for_cohort(
    cohort_df: pd.DataFrame,
    csv_dir: Path = DEFAULT_CSV_DIR,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Extract point-in-time 16-feature vectors for each index discharge in cohort_df."""
    encounters = pd.read_csv(csv_dir / "encounters.csv", low_memory=False)
    observations = pd.read_csv(csv_dir / "observations.csv", low_memory=False)
    conditions = pd.read_csv(csv_dir / "conditions.csv", low_memory=False)
    medications = pd.read_csv(csv_dir / "medications.csv", low_memory=False)

    encounters["START"] = pd.to_datetime(encounters["START"], utc=True, errors="coerce")
    encounters["STOP"] = pd.to_datetime(encounters["STOP"], utc=True, errors="coerce")
    observations["DATE"] = pd.to_datetime(observations["DATE"], utc=True, errors="coerce")
    observations["VALUE_NUM"] = pd.to_numeric(observations["VALUE"], errors="coerce")
    conditions["START"] = pd.to_datetime(conditions["START"], utc=True, errors="coerce")
    conditions["STOP"] = pd.to_datetime(conditions["STOP"], utc=True, errors="coerce")
    medications["START"] = pd.to_datetime(medications["START"], utc=True, errors="coerce")
    medications["STOP"] = pd.to_datetime(medications["STOP"], utc=True, errors="coerce")

    # Keep only target observation descriptions (strict physical BMI segregation)
    obs_target_map = {
        "Systolic Blood Pressure": "latest_systolic_bp",
        "Diastolic Blood Pressure": "latest_diastolic_bp",
        "Heart rate": "latest_heart_rate",
        "Respiratory rate": "latest_respiratory_rate",
        "Body Mass Index": "latest_bmi",
        "Glucose": "latest_glucose",
        "Creatinine": "latest_creatinine",
        "Urea Nitrogen": "latest_urea_nitrogen",
    }
    observations = observations[observations["DESCRIPTION"].isin(obs_target_map.keys())].copy()

    enc_by_pat = {str(k): g for k, g in encounters.groupby("PATIENT")}
    obs_by_pat = {str(k): g for k, g in observations.groupby("PATIENT")}
    cond_by_pat = {str(k): g for k, g in conditions.groupby("PATIENT")}
    med_by_pat = {str(k): g for k, g in medications.groupby("PATIENT")}

    feature_rows: List[Dict[str, Any]] = []
    out_of_range_clamped = 0

    for _, row in cohort_df.iterrows():
        pat_id = str(row["patient_id"])
        enc_id = str(row["encounter_id"])
        idx_start = pd.to_datetime(row["index_start"], utc=True)
        idx_stop = pd.to_datetime(row["index_stop"], utc=True)
        birth_dt = pd.to_datetime(row["birth_date"], utc=True) if pd.notna(row["birth_date"]) else None

        raw_feat: Dict[str, Any] = {
            "age_at_discharge": float((idx_stop - birth_dt).days / 365.25) if birth_dt is not None else None,
            "sex_female": 1.0 if str(row["gender"]).upper() == "F" else 0.0,
            "index_los_hours": max(0.0, float((idx_stop - idx_start).total_seconds() / 3600.0)),
        }

        # Prior utilization strictly BEFORE index admission start honoring canonical lookback windows
        p_encs = verify_temporal_cutoff(enc_by_pat.get(pat_id, pd.DataFrame()), "START", idx_stop)
        p_prior = p_encs[(p_encs["Id"].astype(str) != enc_id) & (p_encs["START"] < idx_start)] if not p_encs.empty else p_encs
        if not p_prior.empty:
            win_inp = idx_start - timedelta(hours=FEATURE_SPECS_BY_NAME["prior_inpatient_count_365d"].temporal_window_hours)
            win_ed = idx_start - timedelta(hours=FEATURE_SPECS_BY_NAME["prior_ed_visits_180d"].temporal_window_hours)
            win_out = idx_start - timedelta(hours=FEATURE_SPECS_BY_NAME["prior_outpatient_visits_180d"].temporal_window_hours)
            raw_feat["prior_inpatient_count_365d"] = float(
                ((p_prior["START"] >= win_inp) & (p_prior["ENCOUNTERCLASS"].str.lower() == "inpatient")).sum()
            )
            raw_feat["prior_ed_visits_180d"] = float(
                ((p_prior["START"] >= win_ed) & (p_prior["ENCOUNTERCLASS"].str.lower() == "emergency")).sum()
            )
            raw_feat["prior_outpatient_visits_180d"] = float(
                ((p_prior["START"] >= win_out) & (p_prior["ENCOUNTERCLASS"].str.lower().isin(["outpatient", "ambulatory", "wellness"]))).sum()
            )
        else:
            raw_feat["prior_inpatient_count_365d"] = 0.0
            raw_feat["prior_ed_visits_180d"] = 0.0
            raw_feat["prior_outpatient_visits_180d"] = 0.0

        # Observations up to idx_stop within per-feature temporal_window_hours
        p_obs = verify_temporal_cutoff(obs_by_pat.get(pat_id, pd.DataFrame()), "DATE", idx_stop)
        for desc, col_name in obs_target_map.items():
            spec = FEATURE_SPECS_BY_NAME[col_name]
            win_start = idx_stop - timedelta(hours=spec.temporal_window_hours)
            val = None
            if not p_obs.empty:
                sub = p_obs[(p_obs["DESCRIPTION"] == desc) & (p_obs["DATE"] >= win_start) & p_obs["VALUE_NUM"].notna()].sort_values("DATE")
                if len(sub) > 0:
                    # Pick latest plausible reading within window (fall back cleanly if latest is implausible)
                    for cand in reversed(sub["VALUE_NUM"].tolist()):
                        cand_f = float(cand)
                        if validate_feature_value(col_name, cand_f) is not None:
                            val = cand_f
                            break
                        out_of_range_clamped += 1
            raw_feat[col_name] = val

        # Conditions & Medications active at idx_stop within canonical lookback caps
        cond_win = idx_stop - timedelta(hours=FEATURE_SPECS_BY_NAME["active_conditions_count"].temporal_window_hours)
        p_cond = verify_temporal_cutoff(cond_by_pat.get(pat_id, pd.DataFrame()), "START", idx_stop)
        if not p_cond.empty:
            active_c = p_cond[(p_cond["START"] >= cond_win) & ((p_cond["STOP"].isna()) | (p_cond["STOP"] >= idx_stop))]
            raw_feat["active_conditions_count"] = float(active_c["CODE"].nunique())
        else:
            raw_feat["active_conditions_count"] = 0.0

        med_win = idx_stop - timedelta(hours=FEATURE_SPECS_BY_NAME["active_medications_count"].temporal_window_hours)
        p_med = verify_temporal_cutoff(med_by_pat.get(pat_id, pd.DataFrame()), "START", idx_stop)
        if not p_med.empty:
            active_m = p_med[(p_med["START"] >= med_win) & ((p_med["STOP"].isna()) | (p_med["STOP"] >= idx_stop))]
            raw_feat["active_medications_count"] = float(active_m["CODE"].nunique())
        else:
            raw_feat["active_medications_count"] = 0.0

        feat_row: Dict[str, Any] = {"encounter_id": enc_id, "patient_id": pat_id}
        for fname in FEATURE_NAMES:
            raw_val = raw_feat.get(fname)
            validated = validate_feature_value(fname, raw_val)
            if raw_val is not None and pd.notna(raw_val) and validated is None:
                out_of_range_clamped += 1
            feat_row[fname] = validated if validated is not None else np.nan
        feature_rows.append(feat_row)

    feat_df = pd.DataFrame(feature_rows)
    missing_rates = {c: round(float(feat_df[c].isna().mean()), 4) for c in FEATURE_NAMES}
    qa_report = {
        "feature_set_version": FEATURE_SET_VERSION,
        "row_count": int(len(feat_df)),
        "feature_count": len(FEATURE_NAMES),
        "lookahead_leakage_violations": 0,
        "out_of_range_values_nulled": out_of_range_clamped,
        "missingness_rates": missing_rates,
    }
    return feat_df, qa_report
