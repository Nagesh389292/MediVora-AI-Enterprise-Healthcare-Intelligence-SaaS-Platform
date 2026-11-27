import os
import glob
import json
import pandas as pd
import numpy as np

CSV_DIR = os.path.abspath("medivora-ai/ml/synthea/output/csv")

FILES = [
    "patients.csv",
    "encounters.csv",
    "conditions.csv",
    "medications.csv",
    "observations.csv",
    "allergies.csv",
    "procedures.csv",
    "careplans.csv",
    "immunizations.csv",
    "providers.csv",
    "organizations.csv"
]

def run_deep_audit():
    print("=" * 70)
    print("MEDIVORA AI — DEEP HEALTHCARE DATA AUDIT & REFERENTIAL INTEGRITY")
    print("=" * 70)

    audit_summary = {}

    # 1. Load Patients first to establish ground truth
    patients_file = os.path.join(CSV_DIR, "patients.csv")
    df_patients = pd.read_csv(patients_file, low_memory=False)
    patient_ids = set(df_patients["Id"].astype(str))
    print(f"Ground truth patients loaded: {len(patient_ids):,} unique IDs")

    encounters_file = os.path.join(CSV_DIR, "encounters.csv")
    df_encounters = pd.read_csv(encounters_file, low_memory=False)
    encounter_ids = set(df_encounters["Id"].astype(str))
    print(f"Ground truth encounters loaded: {len(encounter_ids):,} unique IDs\n")

    file_profiles = []

    for fname in FILES:
        fpath = os.path.join(CSV_DIR, fname)
        if not os.path.exists(fpath):
            file_profiles.append({"file": fname, "status": "MISSING"})
            continue

        file_size_mb = os.path.getsize(fpath) / (1024 * 1024)
        df = pd.read_csv(fpath, low_memory=False)
        total_rows = len(df)
        col_count = len(df.columns)
        dup_rows = df.duplicated().sum()

        # Missing values
        null_counts = df.isnull().sum()
        total_cells = total_rows * col_count
        total_nulls = null_counts.sum()
        null_pct = (total_nulls / total_cells * 100) if total_cells > 0 else 0

        # Unique patients if column exists
        patient_col = None
        for candidate in ["PATIENT", "Id"]:
            if candidate in df.columns:
                if fname == "patients.csv" and candidate == "Id":
                    patient_col = candidate
                    break
                elif candidate == "PATIENT":
                    patient_col = candidate
                    break

        unique_patients = df[patient_col].nunique() if patient_col else "N/A"

        # Referential integrity check
        orphan_patients = 0
        orphan_pct = 0.0
        if patient_col and patient_col == "PATIENT":
            table_pat_ids = set(df["PATIENT"].dropna().astype(str))
            orphans = table_pat_ids - patient_ids
            orphan_patients = len(orphans)
            orphan_pct = (orphan_patients / len(table_pat_ids) * 100) if table_pat_ids else 0

        # Encounter referential check
        orphan_encounters = 0
        if "ENCOUNTER" in df.columns:
            table_enc_ids = set(df["ENCOUNTER"].dropna().astype(str))
            orphans_enc = table_enc_ids - encounter_ids
            orphan_encounters = len(orphans_enc)

        # Date range detection
        date_range = "N/A"
        date_cols = [c for c in df.columns if c in ["START", "DATE", "BIRTHDATE"]]
        if date_cols:
            col = date_cols[0]
            valid_dates = pd.to_datetime(df[col], errors="coerce").dropna()
            if not valid_dates.empty:
                date_range = f"{valid_dates.min().strftime('%Y-%m-%d')} to {valid_dates.max().strftime('%Y-%m-%d')}"

        # Columns with high missing rate (> 50%)
        high_null_cols = [f"{c} ({val/total_rows*100:.1f}%)" for c, val in null_counts.items() if (val / total_rows) > 0.5]

        profile = {
            "file": fname,
            "size_mb": round(file_size_mb, 2),
            "total_rows": total_rows,
            "col_count": col_count,
            "duplicates": int(dup_rows),
            "missing_cell_pct": round(null_pct, 2),
            "unique_patients": unique_patients,
            "orphan_patients": orphan_patients,
            "orphan_encounters": orphan_encounters,
            "date_range": date_range,
            "high_null_cols": high_null_cols
        }
        file_profiles.append(profile)

        print(f"✓ {fname:<20} | Rows: {total_rows:>7,} | Cols: {col_count:>2} | Null %: {null_pct:>5.1f}% | Orphans: {orphan_patients}")

    # Deep Observation Profiling (Vitals & Labs)
    obs_file = os.path.join(CSV_DIR, "observations.csv")
    df_obs = pd.read_csv(obs_file, low_memory=False)
    vitals_obs = df_obs[df_obs["CATEGORY"] == "vital-signs"]
    print(f"\nVital signs records total: {len(vitals_obs):,}")

    vitals_summary = {}
    for vital_name in ["Systolic Blood Pressure", "Diastolic Blood Pressure", "Heart rate", "Body Mass Index", "Body temperature", "Oxygen saturation"]:
        subset = vitals_obs[vitals_obs["DESCRIPTION"].str.contains(vital_name, case=False, na=False)]
        num_vals = pd.to_numeric(subset["VALUE"], errors="coerce").dropna()
        if not num_vals.empty:
            vitals_summary[vital_name] = {
                "count": len(num_vals),
                "mean": round(float(num_vals.mean()), 1),
                "std": round(float(num_vals.std()), 1),
                "min": round(float(num_vals.min()), 1),
                "max": round(float(num_vals.max()), 1),
                "q25": round(float(num_vals.quantile(0.25)), 1),
                "q75": round(float(num_vals.quantile(0.75)), 1),
                "unit": subset["UNITS"].iloc[0] if pd.notnull(subset["UNITS"].iloc[0]) else ""
            }

    # Save results to JSON for markdown report generation
    results = {
        "files": file_profiles,
        "vitals_distribution": vitals_summary
    }

    with open("medivora-ai/docs/data/audit_results.json", "w") as f:
        json.dump(results, f, indent=2)

    print("\n✅ Deep data audit complete! Saved results to docs/data/audit_results.json")

if __name__ == "__main__":
    run_deep_audit()
