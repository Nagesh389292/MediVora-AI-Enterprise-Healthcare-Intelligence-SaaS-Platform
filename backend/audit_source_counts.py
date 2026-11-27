import os
import pandas as pd

CSV_DIR = os.path.abspath("medivora-ai/ml/synthea/output/csv")

print("=" * 80)
print("SOURCE RECONCILIATION AUDIT")
print("=" * 80)

# 1. Patients
df_patients = pd.read_csv(os.path.join(CSV_DIR, "patients.csv"))
living_patients = df_patients[df_patients["DEATHDATE"].isna()]
deceased_patients = df_patients[df_patients["DEATHDATE"].notna()]
living_ids = set(living_patients["Id"].astype(str))
deceased_ids = set(deceased_patients["Id"].astype(str))

print(f"Total Patients: {len(df_patients)}")
print(f"  Living Patients (DEATHDATE is NULL): {len(living_patients)}")
print(f"  Deceased Patients (DEATHDATE is NOT NULL): {len(deceased_patients)}")

# 2. Encounters
df_encounters = pd.read_csv(os.path.join(CSV_DIR, "encounters.csv"))
enc_living = df_encounters[df_encounters["PATIENT"].astype(str).isin(living_ids)]
enc_deceased = df_encounters[df_encounters["PATIENT"].astype(str).isin(deceased_ids)]

print(f"\nTotal Encounters: {len(df_encounters)}")
print(f"  Encounters for Living Patients: {len(enc_living)}")
print(f"  Encounters for Deceased Patients: {len(enc_deceased)}")

# Encounters within 20 recent per living patient
recent_20 = enc_living.groupby("PATIENT").tail(20)
print(f"  Encounters within recent 20 window for living patients: {len(recent_20)}")
print(f"  Historical encounters beyond 20 window for living patients: {len(enc_living) - len(recent_20)}")

# 3. Allergies
df_allergies = pd.read_csv(os.path.join(CSV_DIR, "allergies.csv"))
allergies_living = df_allergies[df_allergies["PATIENT"].astype(str).isin(living_ids)]
allergies_deceased = df_allergies[df_allergies["PATIENT"].astype(str).isin(deceased_ids)]

print(f"\nTotal Allergies: {len(df_allergies)}")
print(f"  Allergies for Living Patients: {len(allergies_living)}")
print(f"  Allergies for Deceased Patients: {len(allergies_deceased)}")
print(f"  Sum check: {len(allergies_living)} + {len(allergies_deceased)} = {len(allergies_living) + len(allergies_deceased)}")

# 4. Observations
df_obs = pd.read_csv(os.path.join(CSV_DIR, "observations.csv"), low_memory=False)
obs_living = df_obs[df_obs["PATIENT"].astype(str).isin(living_ids)]
obs_deceased = df_obs[df_obs["PATIENT"].astype(str).isin(deceased_ids)]

print(f"\nTotal Observations: {len(df_obs)}")
print(f"  Observations for Living Patients: {len(obs_living)}")
print(f"  Observations for Deceased Patients: {len(obs_deceased)}")
print("  Categories for living patients:")
print(obs_living["CATEGORY"].value_counts())

# 5. Medications
df_meds = pd.read_csv(os.path.join(CSV_DIR, "medications.csv"), low_memory=False)
meds_living = df_meds[df_meds["PATIENT"].astype(str).isin(living_ids)]
meds_deceased = df_meds[df_meds["PATIENT"].astype(str).isin(deceased_ids)]

print(f"\nTotal Medications: {len(df_meds)}")
print(f"  Medications for Living Patients: {len(meds_living)}")
print(f"  Medications for Deceased Patients: {len(meds_deceased)}")

recent_enc_ids = set(recent_20["Id"].astype(str))
meds_in_recent_encs = meds_living[meds_living["ENCOUNTER"].astype(str).isin(recent_enc_ids)]
print(f"  Medications linked to the recent 20 encounters: {len(meds_in_recent_encs)}")
print(f"  Medications in head(2500) matching recent 20 encounters: {len(meds_living.head(2500)[meds_living.head(2500)['ENCOUNTER'].astype(str).isin(recent_enc_ids)])}")

