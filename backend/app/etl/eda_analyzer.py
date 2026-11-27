import os
import glob
import pandas as pd
from typing import Dict, Any, List


class SyntheaEDA:
    """Exploratory Data Analysis and data dictionary builder for Synthea output."""

    EXPECTED_TABLES = [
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

    def __init__(self, data_dir: str):
        self.data_dir = data_dir

    def inspect_tables(self) -> Dict[str, Any]:
        """Inspect all available CSV tables, row counts, columns, null rates, and sample values."""
        results = {}
        for filename in self.EXPECTED_TABLES:
            path = os.path.join(self.data_dir, filename)
            if not os.path.exists(path):
                results[filename] = {"status": "MISSING"}
                continue

            # Load sample and stats
            df = pd.read_csv(path, nrows=50000, low_memory=False)
            total_rows = sum(1 for _ in open(path, "r", encoding="utf-8")) - 1
            
            null_counts = df.isnull().sum().to_dict()
            col_types = {col: str(dtype) for col, dtype in df.dtypes.items()}
            
            results[filename] = {
                "status": "AVAILABLE",
                "total_rows": total_rows,
                "columns": list(df.columns),
                "dtypes": col_types,
                "null_counts": null_counts,
                "sample_preview": df.head(3).to_dict(orient="records")
            }
        return results

    def validate_referential_integrity(self) -> Dict[str, Any]:
        """Check primary key / foreign key relationship validity across tables."""
        integrity_report = {}
        patients_path = os.path.join(self.data_dir, "patients.csv")
        encounters_path = os.path.join(self.data_dir, "encounters.csv")

        if not os.path.exists(patients_path) or not os.path.exists(encounters_path):
            return {"status": "INCOMPLETE_DATA"}

        df_patients = pd.read_csv(patients_path, usecols=["Id"])
        patient_ids = set(df_patients["Id"].dropna())

        df_encounters = pd.read_csv(encounters_path, usecols=["Id", "PATIENT"])
        encounter_patient_ids = set(df_encounters["PATIENT"].dropna())
        orphan_encounters = encounter_patient_ids - patient_ids

        integrity_report["patients_count"] = len(patient_ids)
        integrity_report["encounters_count"] = len(df_encounters)
        integrity_report["orphan_encounters"] = len(orphan_encounters)
        integrity_report["patients_with_encounters"] = len(encounter_patient_ids & patient_ids)

        # Check conditions
        conditions_path = os.path.join(self.data_dir, "conditions.csv")
        if os.path.exists(conditions_path):
            df_cond = pd.read_csv(conditions_path, usecols=["PATIENT", "ENCOUNTER", "DESCRIPTION"])
            orphan_cond_patients = set(df_cond["PATIENT"].dropna()) - patient_ids
            integrity_report["conditions_count"] = len(df_cond)
            integrity_report["orphan_condition_patients"] = len(orphan_cond_patients)
            integrity_report["top_conditions"] = df_cond["DESCRIPTION"].value_counts().head(10).to_dict()

        # Check observations (vitals and labs)
        observations_path = os.path.join(self.data_dir, "observations.csv")
        if os.path.exists(observations_path):
            df_obs = pd.read_csv(observations_path, usecols=["PATIENT", "CATEGORY", "DESCRIPTION", "VALUE", "UNITS"], low_memory=False)
            integrity_report["observations_count"] = len(df_obs)
            integrity_report["observation_categories"] = df_obs["CATEGORY"].value_counts().to_dict()

        return integrity_report

