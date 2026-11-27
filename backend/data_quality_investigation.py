import os
import json
import pandas as pd
import numpy as np

CSV_DIR = os.path.abspath("medivora-ai/ml/synthea/output/csv")
print(f"Inspecting CSVs in: {CSV_DIR}")

# 1. Investigate Patients
df_patients = pd.read_csv(os.path.join(CSV_DIR, "patients.csv"))
total_patients = len(df_patients)
unique_patient_ids = df_patients["Id"].nunique()
deceased_patients = df_patients["DEATHDATE"].notna().sum()
living_patients = df_patients["DEATHDATE"].isna().sum()

print("\n--- POPULATION COUNTS ---")
print(f"Total Patient Lifecycles: {total_patients}")
print(f"Unique Patient IDs: {unique_patient_ids}")
print(f"Living Patients (DEATHDATE is NULL): {living_patients}")
print(f"Deceased Patients (DEATHDATE is NOT NULL): {deceased_patients}")
print(f"Duplicate IDs: {total_patients - unique_patient_ids}")
print(f"Duplicate SSNs: {df_patients['SSN'].duplicated().sum()}")

# 2. Investigate Allergies
df_allergies = pd.read_csv(os.path.join(CSV_DIR, "allergies.csv"))
print("\n--- ALLERGIES AUDIT ---")
print(f"Total Allergy Records: {len(df_allergies)}")
unique_patients_with_allergies = df_allergies["PATIENT"].nunique()
print(f"Patients with at least one recorded allergy: {unique_patients_with_allergies}")
print(f"Patients without any allergy record: {total_patients - unique_patients_with_allergies}")
print(f"Stop date null percentage: {df_allergies['STOP'].isna().mean() * 100:.2f}%")
print("Top allergen categories/descriptions:")
print(df_allergies["DESCRIPTION"].value_counts().head(5))

# 3. Investigate Observations & Duplicates
df_obs = pd.read_csv(os.path.join(CSV_DIR, "observations.csv"), low_memory=False)
total_obs = len(df_obs)
print("\n--- OBSERVATIONS AUDIT ---")
print(f"Total Observations: {total_obs}")

# Exact duplicate rows across all columns
exact_duplicates = df_obs.duplicated()
exact_dup_count = exact_duplicates.sum()
print(f"Exact Duplicate Rows across ALL columns: {exact_dup_count}")

# Duplicate rows excluding ID if there is an ID column
print("Columns in observations:", df_obs.columns.tolist())
key_cols = ["DATE", "PATIENT", "ENCOUNTER", "CODE", "VALUE", "UNITS"]
key_duplicates = df_obs.duplicated(subset=key_cols)
print(f"Duplicates based on (DATE, PATIENT, ENCOUNTER, CODE, VALUE, UNITS): {key_duplicates.sum()}")

dup_df = df_obs[df_obs.duplicated(subset=key_cols, keep=False)].sort_values(by=["PATIENT", "DATE", "CODE"])
print(f"Total rows involved in key duplicates: {len(dup_df)}")
print("\nSample duplicate observations:")
print(dup_df[["DATE", "PATIENT", "ENCOUNTER", "CODE", "DESCRIPTION", "VALUE", "UNITS"]].head(10))

# 4. Investigate Clinical Ranges & Plausibility
print("\n--- CLINICAL PLAUSIBILITY AUDIT ---")
# BMI (LOINC 39156-5)
bmi_obs = df_obs[df_obs["CODE"] == "39156-5"].copy()
bmi_obs["num_val"] = pd.to_numeric(bmi_obs["VALUE"], errors="coerce")
print(f"Total BMI observations: {len(bmi_obs)}")
print(f"BMI < 10: {(bmi_obs['num_val'] < 10).sum()}")
print(f"BMI > 60: {(bmi_obs['num_val'] > 60).sum()}")
low_bmi = bmi_obs[bmi_obs["num_val"] < 10].merge(df_patients[["Id", "BIRTHDATE"]], left_on="PATIENT", right_on="Id")
print("Low BMI sample with patient birthdate and observation date:")
print(low_bmi[["DATE", "BIRTHDATE", "VALUE", "UNITS", "DESCRIPTION"]].head(10))

# Oxygen Saturation (LOINC 59408-5 or 2708-6)
spo2_obs = df_obs[df_obs["DESCRIPTION"].str.contains("Oxygen saturation", case=False, na=False)].copy()
spo2_obs["num_val"] = pd.to_numeric(spo2_obs["VALUE"], errors="coerce")
print(f"\nTotal SpO2 observations: {len(spo2_obs)}")
print(f"SpO2 < 90%: {(spo2_obs['num_val'] < 90).sum()}")
print(f"SpO2 min: {spo2_obs['num_val'].min()}, max: {spo2_obs['num_val'].max()}, mean: {spo2_obs['num_val'].mean():.2f}")
print("Low SpO2 sample:")
print(spo2_obs[spo2_obs["num_val"] < 90][["DATE", "PATIENT", "ENCOUNTER", "VALUE", "UNITS"]].head(10))

# Systolic BP (LOINC 8480-6)
sbp_obs = df_obs[df_obs["CODE"] == "8480-6"].copy()
sbp_obs["num_val"] = pd.to_numeric(sbp_obs["VALUE"], errors="coerce")
print(f"\nTotal Systolic BP observations: {len(sbp_obs)}")
print(f"Systolic BP < 60: {(sbp_obs['num_val'] < 60).sum()}")
print(f"Systolic BP >= 180 (Hypertensive crisis threshold): {(sbp_obs['num_val'] >= 180).sum()}")
print(f"Systolic BP > 220: {(sbp_obs['num_val'] > 220).sum()}")

# Heart Rate (LOINC 8867-4)
hr_obs = df_obs[df_obs["CODE"] == "8867-4"].copy()
hr_obs["num_val"] = pd.to_numeric(hr_obs["VALUE"], errors="coerce")
print(f"\nTotal Heart Rate observations: {len(hr_obs)}")
print(f"Heart Rate < 40 (Severe bradycardia): {(hr_obs['num_val'] < 40).sum()}")
print(f"Heart Rate > 150 (Severe tachycardia): {(hr_obs['num_val'] > 150).sum()}")
print(f"Heart Rate min: {hr_obs['num_val'].min()}, max: {hr_obs['num_val'].max()}")

# Temperature (LOINC 8310-5)
temp_obs = df_obs[df_obs["CODE"] == "8310-5"].copy()
temp_obs["num_val"] = pd.to_numeric(temp_obs["VALUE"], errors="coerce")
print(f"\nTotal Temperature observations: {len(temp_obs)}")
print(f"Temp > 42C (Hyperpyrexia): {(temp_obs['num_val'] > 42).sum()}")
print(f"Temp < 35C (Hypothermia): {(temp_obs['num_val'] < 35).sum()}")
print(f"Temp min: {temp_obs['num_val'].min()}, max: {temp_obs['num_val'].max()}")
