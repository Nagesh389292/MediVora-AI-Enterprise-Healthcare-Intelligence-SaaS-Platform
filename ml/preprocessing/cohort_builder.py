"""
MediVora AI — Phase 5 Task 1B / Phase 6D Clinical Ground-Truth Cohort Builder.
Constructs reproducible, audit-logged cohorts for:
  - Model A: 30D_UNPLANNED_READMISSION
  - Model B: 30D_SEVERE_DETERIORATION (post-discharge mortality OR critical/ICU escalation)

Captures cryptographic SHA-256 lineage of all 5 raw Synthea input CSVs alongside the generated
cohort CSV. When executed against Synthea CSVs, outputs are explicitly tagged as
SYNTHETIC_WORKFLOW_VALIDATION_ONLY (never clinical efficacy evidence).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd


ML_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = ML_DIR.parent
DEFAULT_CSV_DIR = ML_DIR / "synthea" / "output" / "csv"
DEFAULT_COHORT_OUT = ML_DIR / "data" / "phase5_ground_truth_cohort.parquet"
DEFAULT_COHORT_CSV = ML_DIR / "data" / "phase5_ground_truth_cohort.csv"
RAW_SYNTHEA_INPUT_CSVS = (
    "patients.csv",
    "encounters.csv",
    "observations.csv",
    "conditions.csv",
    "medications.csv",
)


@dataclass
class CohortAuditSummary:
    dataset_source: str
    dataset_evidence_scope: str
    total_patients: int
    total_inpatient_discharges: int
    eligible_model_a_rows: int
    model_a_positive: int
    model_a_negative: int
    model_a_censored: int
    eligible_model_b_rows: int
    model_b_positive: int
    model_b_negative: int
    model_b_censored: int
    excluded_in_hospital_death: int
    dataset_sha256: str
    dataset_lineage: Dict[str, Any] = field(default_factory=dict)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_uri(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT_DIR.resolve())).replace("\\", "/")
    except ValueError:
        return str(path.resolve()).replace("\\", "/")


def compute_input_csv_lineage(csv_dir: Path) -> Dict[str, Dict[str, Any]]:
    """Compute SHA-256 digest and byte size for each of the 5 raw Synthea CSV inputs."""
    sources: Dict[str, Dict[str, Any]] = {}
    for fname in RAW_SYNTHEA_INPUT_CSVS:
        fpath = csv_dir / fname
        if fpath.exists() and fpath.is_file():
            sources[fname] = {
                "uri": _safe_uri(fpath),
                "sha256": _sha256_file(fpath),
                "size_bytes": int(fpath.stat().st_size),
            }
        else:
            sources[fname] = {
                "uri": _safe_uri(fpath),
                "sha256": None,
                "size_bytes": 0,
                "missing": True,
            }
    return sources


def build_ground_truth_cohorts(
    csv_dir: Path = DEFAULT_CSV_DIR,
    save_csv_path: Optional[Path] = None,
    output_dir: Optional[Path] = None,
) -> Tuple[pd.DataFrame, CohortAuditSummary]:
    """Build patient-discharge cohorts for Model A & Model B preserving censoring and lineage."""
    csv_dir = Path(csv_dir)
    if save_csv_path is not None:
        target_csv = Path(save_csv_path)
    elif output_dir is not None:
        target_csv = Path(output_dir) / DEFAULT_COHORT_CSV.name
    else:
        target_csv = DEFAULT_COHORT_CSV

    input_lineage = compute_input_csv_lineage(csv_dir)

    patients_path = csv_dir / "patients.csv"
    encounters_path = csv_dir / "encounters.csv"

    patients = pd.read_csv(patients_path, low_memory=False)
    encounters = pd.read_csv(encounters_path, low_memory=False)

    patients["BIRTHDATE"] = pd.to_datetime(patients["BIRTHDATE"], utc=True, errors="coerce")
    patients["DEATHDATE"] = pd.to_datetime(patients["DEATHDATE"], utc=True, errors="coerce")
    encounters["START"] = pd.to_datetime(encounters["START"], utc=True, errors="coerce")
    encounters["STOP"] = pd.to_datetime(encounters["STOP"], utc=True, errors="coerce")

    # Last observed activity per patient across all encounters (for observation coverage / right-censoring)
    last_obs_by_pat = encounters.groupby("PATIENT")["STOP"].max().fillna(encounters.groupby("PATIENT")["START"].max())
    cohort_cutoff = encounters["STOP"].max()

    inpatient = encounters[
        (encounters["ENCOUNTERCLASS"].str.lower() == "inpatient") & encounters["STOP"].notna()
    ].copy()
    inpatient = inpatient.sort_values(["PATIENT", "START", "STOP"]).reset_index(drop=True)

    death_map = patients.set_index("Id")["DEATHDATE"].to_dict()
    birth_map = patients.set_index("Id")["BIRTHDATE"].to_dict()
    gender_map = patients.set_index("Id")["GENDER"].to_dict()

    enc_by_pat: Dict[str, pd.DataFrame] = {
        str(pid): grp.sort_values("START")
        for pid, grp in encounters.groupby("PATIENT")
    }

    rows = []
    excluded_in_hosp = 0

    for _, enc in inpatient.iterrows():
        pat_id = str(enc["PATIENT"])
        enc_id = str(enc["Id"])
        start_ts = enc["START"]
        stop_ts = enc["STOP"]
        if pd.isna(start_ts) or pd.isna(stop_ts) or stop_ts < start_ts:
            continue

        death_ts = death_map.get(pat_id)
        if pd.notna(death_ts) and death_ts <= stop_ts:
            excluded_in_hosp += 1
            continue

        window_end = stop_ts + timedelta(days=30)
        pat_encs = enc_by_pat.get(pat_id, pd.DataFrame())
        future_encs = pat_encs[
            (pat_encs["Id"].astype(str) != enc_id)
            & (pat_encs["START"] > stop_ts)
            & (pat_encs["START"] <= window_end)
        ]

        pat_last = last_obs_by_pat.get(pat_id, stop_ts)
        has_full_coverage = (pd.notna(pat_last) and pat_last >= window_end) or (
            pd.notna(cohort_cutoff) and (cohort_cutoff - stop_ts).days >= 30 and pd.notna(pat_last) and pat_last >= stop_ts
        )
        if pd.notna(cohort_cutoff) and cohort_cutoff < window_end:
            has_full_coverage = False

        # --- Model A: 30D_UNPLANNED_READMISSION ---
        future_inp = future_encs[future_encs["ENCOUNTERCLASS"].str.lower() == "inpatient"]
        unplanned_inp = future_inp[
            ~future_inp["DESCRIPTION"].fillna("").str.lower().str.contains("prenatal|normal delivery|contraception", regex=True)
        ]
        if len(unplanned_inp) > 0:
            model_a_state = "EVENT_OBSERVED"
            model_a_label = 1
            model_a_event_ts = unplanned_inp.iloc[0]["START"].isoformat()
        elif has_full_coverage:
            model_a_state = "NO_EVENT_FULL_FOLLOWUP"
            model_a_label = 0
            model_a_event_ts = None
        else:
            model_a_state = "CENSORED"
            model_a_label = np.nan
            model_a_event_ts = None

        # --- Model B: 30D_SEVERE_DETERIORATION (mortality OR critical/ICU escalation) ---
        mort_30d = pd.notna(death_ts) and (stop_ts < death_ts <= window_end)
        severe_encs = future_encs[
            (future_encs["ENCOUNTERCLASS"].str.lower() == "inpatient")
            & (
                future_encs["DESCRIPTION"].fillna("").str.lower().str.contains(
                    "icu|intensive|acute|sepsis|stroke|infarction|respiratory|emergency", regex=True
                )
                | future_encs["REASONDESCRIPTION"].fillna("").str.lower().str.contains(
                    "sepsis|failure|arrest|stroke|infarction|pneumonia|trauma", regex=True
                )
            )
        ]
        if mort_30d or len(severe_encs) > 0:
            model_b_state = "EVENT_OBSERVED"
            model_b_label = 1
            if mort_30d and len(severe_encs) > 0:
                model_b_event_ts = min(death_ts, severe_encs.iloc[0]["START"]).isoformat()
            elif mort_30d:
                model_b_event_ts = death_ts.isoformat()
            else:
                model_b_event_ts = severe_encs.iloc[0]["START"].isoformat()
        elif has_full_coverage:
            model_b_state = "NO_EVENT_FULL_FOLLOWUP"
            model_b_label = 0
            model_b_event_ts = None
        else:
            model_b_state = "CENSORED"
            model_b_label = np.nan
            model_b_event_ts = None

        future_ed = future_encs[future_encs["ENCOUNTERCLASS"].str.lower() == "emergency"]

        rows.append({
            "encounter_id": enc_id,
            "patient_id": pat_id,
            "organization_id": str(enc.get("ORGANIZATION", "org-synthea")),
            "index_start": start_ts.isoformat(),
            "index_stop": stop_ts.isoformat(),
            "birth_date": birth_map.get(pat_id).isoformat() if pd.notna(birth_map.get(pat_id)) else None,
            "gender": str(gender_map.get(pat_id, "U")),
            "model_a_outcome_state": model_a_state,
            "model_a_label": model_a_label,
            "model_a_event_ts": model_a_event_ts,
            "model_b_outcome_state": model_b_state,
            "model_b_label": model_b_label,
            "model_b_event_ts": model_b_event_ts,
            "exploratory_ed_30d": int(len(future_ed) > 0),
        })

    cohort_df = pd.DataFrame(rows)
    target_csv.parent.mkdir(parents=True, exist_ok=True)
    cohort_df.to_csv(target_csv, index=False)
    ds_hash = _sha256_file(target_csv)

    dataset_lineage: Dict[str, Any] = {
        "evidence_scope": "SYNTHETIC_WORKFLOW_VALIDATION_ONLY",
        "csv_dir_uri": _safe_uri(csv_dir),
        "raw_input_csvs": input_lineage,
        "cohort_csv": {
            "uri": _safe_uri(target_csv),
            "sha256": ds_hash,
            "row_count": int(len(cohort_df)),
        },
    }

    a_elig = cohort_df[cohort_df["model_a_outcome_state"].isin(["EVENT_OBSERVED", "NO_EVENT_FULL_FOLLOWUP"])]
    b_elig = cohort_df[cohort_df["model_b_outcome_state"].isin(["EVENT_OBSERVED", "NO_EVENT_FULL_FOLLOWUP"])]

    summary = CohortAuditSummary(
        dataset_source=f"Synthea Synthetic EHR Cohort ({_safe_uri(csv_dir)})",
        dataset_evidence_scope="SYNTHETIC_WORKFLOW_VALIDATION_ONLY (Not clinical efficacy proof)",
        total_patients=int(cohort_df["patient_id"].nunique()) if len(cohort_df) else 0,
        total_inpatient_discharges=int(len(cohort_df)),
        eligible_model_a_rows=int(len(a_elig)),
        model_a_positive=int((a_elig["model_a_label"] == 1).sum()),
        model_a_negative=int((a_elig["model_a_label"] == 0).sum()),
        model_a_censored=int((cohort_df["model_a_outcome_state"] == "CENSORED").sum()),
        eligible_model_b_rows=int(len(b_elig)),
        model_b_positive=int((b_elig["model_b_label"] == 1).sum()),
        model_b_negative=int((b_elig["model_b_label"] == 0).sum()),
        model_b_censored=int((cohort_df["model_b_outcome_state"] == "CENSORED").sum()),
        excluded_in_hospital_death=int(excluded_in_hosp),
        dataset_sha256=ds_hash,
        dataset_lineage=dataset_lineage,
    )
    return cohort_df, summary


if __name__ == "__main__":
    df, summary = build_ground_truth_cohorts()
    print(json.dumps(asdict(summary), indent=2))
