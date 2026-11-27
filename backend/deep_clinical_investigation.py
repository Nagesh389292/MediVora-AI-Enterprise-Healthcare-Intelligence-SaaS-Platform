import os
import pandas as pd

CSV_DIR = os.path.abspath("medivora-ai/ml/synthea/output/csv")
df_obs = pd.read_csv(os.path.join(CSV_DIR, "observations.csv"), low_memory=False)
df_enc = pd.read_csv(os.path.join(CSV_DIR, "encounters.csv"))
df_cond = pd.read_csv(os.path.join(CSV_DIR, "conditions.csv"))

# A. Investigate exact duplicate rows
exact_dups = df_obs[df_obs.duplicated(keep=False)].sort_values(by=["PATIENT", "DATE", "CODE"])
print(f"Total duplicate rows: {len(exact_dups)} (meaning {len(exact_dups)//2} redundant copies)")
print("Duplicate breakdown by category:")
print(exact_dups["CATEGORY"].value_counts())
print("\nDuplicate breakdown by DESCRIPTION (top 10):")
print(exact_dups["DESCRIPTION"].value_counts().head(10))

# Sample duplicate pair
sample_patient = exact_dups["PATIENT"].iloc[0]
sample_date = exact_dups["DATE"].iloc[0]
sample_code = exact_dups["CODE"].iloc[0]
print(f"\nInspection of single duplicate pair for patient {sample_patient}, code {sample_code}:")
print(exact_dups[(exact_dups["PATIENT"] == sample_patient) & (exact_dups["CODE"] == sample_code) & (exact_dups["DATE"] == sample_date)])

# B. Investigate BMI variations
print("\n--- BMI SEARCH IN OBSERVATIONS ---")
bmi_matches = df_obs[df_obs["DESCRIPTION"].str.contains("Body Mass Index", case=False, na=False)]
print("Unique BMI descriptions and codes:")
print(bmi_matches[["CODE", "DESCRIPTION", "UNITS"]].drop_duplicates())
for desc in bmi_matches["DESCRIPTION"].unique():
    subset = bmi_matches[bmi_matches["DESCRIPTION"] == desc]["VALUE"]
    num_subset = pd.to_numeric(subset, errors="coerce")
    print(f"Desc: '{desc}' | Code: {bmi_matches[bmi_matches['DESCRIPTION']==desc]['CODE'].iloc[0]} | Units: {bmi_matches[bmi_matches['DESCRIPTION']==desc]['UNITS'].iloc[0]}")
    print(f"  Count: {len(num_subset)}, Min: {num_subset.min()}, Max: {num_subset.max()}, Mean: {num_subset.mean():.2f}")

# C. Investigate SpO2 context
print("\n--- SpO2 CLINICAL CONTEXT ---")
spo2_matches = df_obs[df_obs["DESCRIPTION"].str.contains("Oxygen saturation", case=False, na=False)]
spo2_enc_ids = spo2_matches["ENCOUNTER"].unique()
spo2_encounters = df_enc[df_enc["Id"].isin(spo2_enc_ids)]
print("Encounter classes for SpO2 measurements:")
print(spo2_encounters["ENCOUNTERCLASS"].value_counts())
print("\nEncounter descriptions / reasons for SpO2 measurements:")
print(spo2_encounters["REASONDESCRIPTION"].value_counts().head(10))

# D. Investigate High Temperature (> 42C)
print("\n--- HIGH TEMPERATURE CONTEXT (> 42C) ---")
temp_obs = df_obs[df_obs["CODE"] == "8310-5"].copy()
temp_obs["num_val"] = pd.to_numeric(temp_obs["VALUE"], errors="coerce")
high_temps = temp_obs[temp_obs["num_val"] > 42]
high_temp_encs = df_enc[df_enc["Id"].isin(high_temps["ENCOUNTER"].unique())]
print(f"Number of observations with Temp > 42C: {len(high_temps)}")
print("Values:", high_temps["num_val"].tolist())
print("Units:", high_temps["UNITS"].unique().tolist())
print("Encounter reasons for high temp:")
print(high_temp_encs[["ENCOUNTERCLASS", "REASONDESCRIPTION"]].drop_duplicates())
