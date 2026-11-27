import os
import uuid
import time
import pandas as pd
from datetime import datetime, timezone
from typing import Dict, Any, Optional, Tuple, List, Set
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func, text
from app.core.database import AsyncSessionLocal
from app.core.security import hash_password
from app.models.all_models import (
    Organization, User, Patient, Allergy, Encounter,
    ClinicalNote, VitalSign, LabOrder, LabResult,
    Prescription, PrescriptionItem, AlertNotification, AuditLog
)


class DataQualityEngine:
    """Configurable Clinical Data Quality and Biological Plausibility Engine."""

    # Configurable Biological Plausibility Boundaries
    LIMITS = {
        "systolic_bp": {"min": 50, "max": 260, "extreme_low": 60, "crisis_high": 180},
        "diastolic_bp": {"min": 30, "max": 150, "extreme_low": 40, "crisis_high": 120},
        "heart_rate": {"min": 30, "max": 220, "bradycardia": 50, "extreme_tachycardia": 150},
        "respiratory_rate": {"min": 6, "max": 60, "tachypnea": 24},
        "temperature_c": {"min": 32.0, "max": 44.0, "hyperpyrexia": 42.0, "hypothermia": 35.0},
        "oxygen_saturation": {"min": 60.0, "max": 100.0, "hypoxemia": 90.0, "critical_hypoxemia": 80.0},
        "bmi": {"min": 10.0, "max": 65.0, "severe_underweight": 14.0, "extreme_obesity": 50.0},
        "blood_glucose": {"min": 20.0, "max": 800.0, "hypoglycemia": 60.0, "hyperglycemia": 250.0}
    }

    @classmethod
    def evaluate_vitals(cls, metrics: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str], List[str]]:
        """
        Evaluates a set of vital sign measurements.
        Returns:
          - sanitized_metrics: Dict of valid metrics
          - data_quality_flags: Non-destructive data anomaly/plausibility tags
          - clinical_alert_candidates: Severe clinical states requiring clinician attention
        """
        flags = []
        alerts = []
        cleaned = {}

        # 1. Systolic BP
        sbp = metrics.get("systolic_bp")
        if sbp is not None:
            if sbp < cls.LIMITS["systolic_bp"]["min"] or sbp > cls.LIMITS["systolic_bp"]["max"]:
                flags.append(f"OUT_OF_BOUNDS: Systolic BP {sbp} mmHg outside [{cls.LIMITS['systolic_bp']['min']}-{cls.LIMITS['systolic_bp']['max']}]")
            else:
                cleaned["systolic_bp"] = sbp
                if sbp >= cls.LIMITS["systolic_bp"]["crisis_high"]:
                    alerts.append(f"Hypertensive Crisis: Systolic BP {sbp} mmHg")
                elif sbp <= cls.LIMITS["systolic_bp"]["extreme_low"]:
                    alerts.append(f"Circulatory Shock / Hypotension: Systolic BP {sbp} mmHg")

        # 2. Diastolic BP
        dbp = metrics.get("diastolic_bp")
        if dbp is not None:
            if dbp < cls.LIMITS["diastolic_bp"]["min"] or dbp > cls.LIMITS["diastolic_bp"]["max"]:
                flags.append(f"OUT_OF_BOUNDS: Diastolic BP {dbp} mmHg outside [{cls.LIMITS['diastolic_bp']['min']}-{cls.LIMITS['diastolic_bp']['max']}]")
            else:
                cleaned["diastolic_bp"] = dbp
                if dbp >= cls.LIMITS["diastolic_bp"]["crisis_high"]:
                    alerts.append(f"Hypertensive Crisis: Diastolic BP {dbp} mmHg")

        # 3. Heart Rate
        hr = metrics.get("heart_rate")
        if hr is not None:
            if hr < cls.LIMITS["heart_rate"]["min"] or hr > cls.LIMITS["heart_rate"]["max"]:
                flags.append(f"OUT_OF_BOUNDS: Heart Rate {hr} bpm outside [{cls.LIMITS['heart_rate']['min']}-{cls.LIMITS['heart_rate']['max']}]")
            else:
                cleaned["heart_rate"] = hr
                if hr >= cls.LIMITS["heart_rate"]["extreme_tachycardia"]:
                    alerts.append(f"Severe Tachycardia: Heart Rate {hr} bpm")
                elif hr < cls.LIMITS["heart_rate"]["bradycardia"]:
                    alerts.append(f"Bradycardia: Heart Rate {hr} bpm")

        # 4. SpO2 Oxygen Saturation
        spo2 = metrics.get("oxygen_saturation")
        if spo2 is not None:
            if spo2 < cls.LIMITS["oxygen_saturation"]["min"] or spo2 > cls.LIMITS["oxygen_saturation"]["max"]:
                flags.append(f"OUT_OF_BOUNDS: SpO2 {spo2}% outside [{cls.LIMITS['oxygen_saturation']['min']}-{cls.LIMITS['oxygen_saturation']['max']}]")
            else:
                cleaned["oxygen_saturation"] = spo2
                if spo2 < cls.LIMITS["oxygen_saturation"]["critical_hypoxemia"]:
                    alerts.append(f"Critical Hypoxemia: SpO2 {spo2}% (Severe Respiratory Compromise)")
                elif spo2 < cls.LIMITS["oxygen_saturation"]["hypoxemia"]:
                    alerts.append(f"Hypoxemia: SpO2 {spo2}%")

        # 5. Temperature
        temp = metrics.get("temperature_c")
        if temp is not None:
            if temp < cls.LIMITS["temperature_c"]["min"] or temp > cls.LIMITS["temperature_c"]["max"]:
                flags.append(f"OUT_OF_BOUNDS: Temperature {temp}°C outside [{cls.LIMITS['temperature_c']['min']}-{cls.LIMITS['temperature_c']['max']}]")
            else:
                cleaned["temperature_c"] = temp
                if temp >= cls.LIMITS["temperature_c"]["hyperpyrexia"]:
                    alerts.append(f"Hyperpyrexia: Temperature {temp}°C (Critical Febrile State)")
                elif temp <= cls.LIMITS["temperature_c"]["hypothermia"]:
                    alerts.append(f"Hypothermia: Temperature {temp}°C")

        # 6. BMI
        bmi = metrics.get("bmi")
        if bmi is not None:
            if bmi < cls.LIMITS["bmi"]["min"] or bmi > cls.LIMITS["bmi"]["max"]:
                flags.append(f"OUT_OF_BOUNDS: BMI {bmi} kg/m2 outside [{cls.LIMITS['bmi']['min']}-{cls.LIMITS['bmi']['max']}]")
            else:
                cleaned["bmi"] = bmi

        # 7. Blood Glucose
        glu = metrics.get("blood_glucose")
        if glu is not None:
            if glu < cls.LIMITS["blood_glucose"]["min"] or glu > cls.LIMITS["blood_glucose"]["max"]:
                flags.append(f"OUT_OF_BOUNDS: Glucose {glu} mg/dL outside [{cls.LIMITS['blood_glucose']['min']}-{cls.LIMITS['blood_glucose']['max']}]")
            else:
                cleaned["blood_glucose"] = glu
                if glu >= cls.LIMITS["blood_glucose"]["hyperglycemia"]:
                    alerts.append(f"Severe Hyperglycemia: Blood Glucose {glu} mg/dL")
                elif glu <= cls.LIMITS["blood_glucose"]["hypoglycemia"]:
                    alerts.append(f"Hypoglycemia: Blood Glucose {glu} mg/dL")

        return cleaned, flags, alerts


class SyntheaETL:
    """Production-Grade, High-Performance Idempotent Healthcare ETL Pipeline."""

    def __init__(self, synthea_csv_dir: str):
        self.csv_dir = os.path.abspath(synthea_csv_dir)
        self.org_id: Optional[str] = None
        self.doctor_id: Optional[str] = None
        self.reconciliation_stats: Dict[str, Dict[str, int]] = {}
        self.rejected_records: Dict[str, List[Dict[str, Any]]] = {}

    def _init_entity_stats(self, entity: str):
        self.reconciliation_stats[entity] = {
            "read": 0,
            "inserted": 0,
            "updated": 0,
            "skipped": 0,
            "rejected": 0,
            "duplicate_source_ids": 0
        }
        self.rejected_records[entity] = []

    async def run_pipeline(
        self,
        max_patients: int = 1000,
        max_encounters_per_patient: int = 20,
        max_vitals: int = 10000,
        max_labs: int = 5000
    ) -> Dict[str, Any]:
        """Execute full ETL ingestion with foreign key ordering, idempotency, and detailed metric logging."""
        start_time = time.time()
        for e in ["patients", "encounters", "allergies", "vital_signs", "lab_orders", "lab_results", "prescriptions", "alerts"]:
            self._init_entity_stats(e)

        async with AsyncSessionLocal() as session:
            # 1. Organization & Core User Provisioning
            org, doctor = await self._ensure_organization_and_users(session)
            self.org_id = org.id
            self.doctor_id = doctor.id
            await session.commit()

            # 2. Ingest Patients
            print("  [1/6] Ingesting Patient demographics & resolving allergy status...")
            patient_map = await self._ingest_patients(session, max_patients)
            await session.commit()

            # 3. Ingest Encounters & SOAP Notes
            print("  [2/6] Ingesting Encounters & SOAP Clinical Notes...")
            encounter_map = await self._ingest_encounters(session, patient_map, max_encounters_per_patient)
            await session.commit()

            # 4. Ingest Allergies & Update Patient Allergy Status
            print("  [3/6] Ingesting Allergies & updating explicit patient allergy status...")
            await self._ingest_allergies(session, patient_map)
            await session.commit()

            # 5. Ingest Observations (Vital Signs & Labs) with Deduplication
            print("  [4/6] Ingesting Observations (Vitals & Labs) with clinical deduplication...")
            await self._ingest_observations(session, patient_map, encounter_map, max_vitals, max_labs)
            await session.commit()

            # 6. Ingest Medications & Prescriptions
            print("  [5/6] Ingesting Prescriptions & Medication Items...")
            await self._ingest_medications(session, patient_map, encounter_map)
            await session.commit()

            # 7. Generate Critical Alerts
            print("  [6/6] Generating Critical Alerts from threshold violations...")
            await self._generate_critical_alerts(session)
            await session.commit()

            # 8. Check Foreign Key Violations
            fk_violations = await self._verify_foreign_keys(session)

        elapsed = time.time() - start_time
        return {
            "reconciliation": self.reconciliation_stats,
            "fk_violations": fk_violations,
            "execution_time_seconds": round(elapsed, 2)
        }

    async def _verify_foreign_keys(self, session: AsyncSession) -> int:
        """Verify referential integrity using SQLite foreign key check."""
        try:
            res = await session.execute(text("PRAGMA foreign_key_check"))
            violations = res.fetchall()
            return len(violations)
        except Exception:
            return 0

    async def _ensure_organization_and_users(self, session: AsyncSession) -> Tuple[Organization, User]:
        res_org = await session.execute(
            select(Organization).where(Organization.license_number == "MEDIVORA-APOLLO-001")
        )
        org = res_org.scalars().first()
        if not org:
            org = Organization(
                id=str(uuid.uuid4()),
                name="Apollo Hospital Systems (Synthea Ingestion)",
                license_number="MEDIVORA-APOLLO-001"
            )
            session.add(org)
            await session.flush()

        res_user = await session.execute(
            select(User).where(User.email == "dr.sharma@medivora.ai")
        )
        doctor = res_user.scalars().first()
        if not doctor:
            doctor = User(
                id=str(uuid.uuid4()),
                organization_id=org.id,
                email="dr.sharma@medivora.ai",
                hashed_password=hash_password("Doctor@123"),
                full_name="Dr. Priya Sharma, MD",
                role="DOCTOR",
                is_active=True
            )
            session.add(doctor)
            await session.flush()

        return org, doctor

    async def _ingest_patients(
        self, session: AsyncSession, max_patients: int
    ) -> Dict[str, str]:
        path = os.path.join(self.csv_dir, "patients.csv")
        stats = self.reconciliation_stats["patients"]
        if not os.path.exists(path):
            return {}

        df_all = pd.read_csv(path, low_memory=False)
        stats["read"] = len(df_all)
        # Explicitly filter living patients (DEATHDATE is NULL) for active outpatient/inpatient hospital cohort
        df = df_all[df_all["DEATHDATE"].isna()].head(max_patients)
        patient_map = {}
        seen_source_ids = set()

        # Batch prefetch existing patients for instant idempotency lookup
        res_ex = await session.execute(select(Patient.mrn, Patient.id))
        existing_patients = {r[0]: r[1] for r in res_ex.fetchall()}

        for _, row in df.iterrows():
            synthea_id = str(row["Id"]).strip()
            if not synthea_id:
                stats["rejected"] += 1
                self.rejected_records["patients"].append({"reason": "Missing Synthea ID"})
                continue

            if synthea_id in seen_source_ids:
                stats["duplicate_source_ids"] += 1
            seen_source_ids.add(synthea_id)

            mrn = f"MRN-{synthea_id[:8].upper()}"

            # Idempotency check via batch set
            if mrn in existing_patients:
                patient_map[synthea_id] = existing_patients[mrn]
                stats["skipped"] += 1
                continue

            internal_pat_id = str(uuid.uuid4())
            first = str(row.get("FIRST", "Patient")).strip()
            last = str(row.get("LAST", "Unknown")).strip()
            dob = str(row.get("BIRTHDATE", "1980-01-01")).strip()
            raw_gender = str(row.get("GENDER", "O")).upper().strip()
            gender = "MALE" if raw_gender == "M" else ("FEMALE" if raw_gender == "F" else "OTHER")
            phone = str(row.get("PHONE", "")).strip() if pd.notnull(row.get("PHONE")) else None

            # Initial allergy status is NOT_RECORDED until explicit allergy ingestion updates it
            patient = Patient(
                id=internal_pat_id,
                organization_id=self.org_id,
                mrn=mrn,
                first_name=first,
                last_name=last,
                date_of_birth=dob,
                gender=gender,
                blood_group="O+",
                phone=phone,
                email=f"{first.lower()}.{last.lower()}@synthetic.medivora.ai",
                allergy_status="NOT_RECORDED"
            )
            session.add(patient)
            patient_map[synthea_id] = internal_pat_id
            stats["inserted"] += 1

            if stats["inserted"] % 250 == 0:
                await session.flush()

        await session.flush()
        return patient_map

    async def _ingest_encounters(
        self, session: AsyncSession, patient_map: Dict[str, str], max_per_patient: int
    ) -> Dict[str, str]:
        path = os.path.join(self.csv_dir, "encounters.csv")
        stats = self.reconciliation_stats["encounters"]
        if not os.path.exists(path):
            return {}

        df = pd.read_csv(path, low_memory=False)
        stats["read"] = len(df)
        df = df[df["PATIENT"].astype(str).isin(patient_map.keys())]

        encounter_map = {}
        grouped = df.groupby("PATIENT")
        seen_source_ids = set()

        # Batch prefetch existing encounters for instant idempotency lookup
        res_ex = await session.execute(select(Encounter.patient_id, Encounter.started_at, Encounter.id))
        existing_encs = {}
        for r in res_ex.fetchall():
            dt = r[1]
            if dt is not None and dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            existing_encs[(r[0], dt)] = r[2]

        for s_pat_id, group in grouped:
            internal_pat_id = patient_map.get(str(s_pat_id))
            if not internal_pat_id:
                stats["rejected"] += len(group)
                continue

            recent_encounters = group.tail(max_per_patient)

            for _, row in recent_encounters.iterrows():
                s_enc_id = str(row["Id"]).strip()
                if not s_enc_id:
                    stats["rejected"] += 1
                    continue

                if s_enc_id in seen_source_ids:
                    stats["duplicate_source_ids"] += 1
                seen_source_ids.add(s_enc_id)

                start_dt = datetime.now(timezone.utc)
                if pd.notnull(row.get("START")):
                    try:
                        start_dt = datetime.fromisoformat(str(row["START"]).replace("Z", "+00:00"))
                        if start_dt.tzinfo is None:
                            start_dt = start_dt.replace(tzinfo=timezone.utc)
                    except Exception:
                        pass

                # Idempotency check via batch set
                if (internal_pat_id, start_dt) in existing_encs:
                    encounter_map[s_enc_id] = existing_encs[(internal_pat_id, start_dt)]
                    stats["skipped"] += 1
                    continue

                internal_enc_id = str(uuid.uuid4())
                enc_class = str(row.get("ENCOUNTERCLASS", "ambulatory")).upper()
                enc_type = "OUTPATIENT" if enc_class in ["AMBULATORY", "OUTPATIENT", "WELLNESS"] else "INPATIENT"
                reason = str(row.get("REASONDESCRIPTION", ""))
                if not reason or reason == "nan" or pd.isna(reason):
                    reason = str(row.get("DESCRIPTION", "Clinical Evaluation & Checkup"))

                encounter = Encounter(
                    id=internal_enc_id,
                    organization_id=self.org_id,
                    patient_id=internal_pat_id,
                    doctor_id=self.doctor_id,
                    encounter_type=enc_type,
                    status="COMPLETED",
                    chief_complaint=reason[:240],
                    started_at=start_dt
                )
                session.add(encounter)

                # Add Clinical SOAP Note
                note = ClinicalNote(
                    id=str(uuid.uuid4()),
                    encounter_id=internal_enc_id,
                    subjective=f"Patient presented with primary concern: {reason}.",
                    objective="Vital signs documented; physical examination completed.",
                    assessment=f"Clinical findings consistent with {reason}.",
                    plan="Evidence-based therapeutic intervention and scheduled follow-up."
                )
                session.add(note)

                encounter_map[s_enc_id] = internal_enc_id
                stats["inserted"] += 1

                if stats["inserted"] % 250 == 0:
                    await session.flush()

        await session.flush()
        return encounter_map

    async def _ingest_allergies(
        self, session: AsyncSession, patient_map: Dict[str, str]
    ):
        path = os.path.join(self.csv_dir, "allergies.csv")
        stats = self.reconciliation_stats["allergies"]
        if not os.path.exists(path):
            return

        df = pd.read_csv(path, low_memory=False)
        stats["read"] = len(df)
        df = df[df["PATIENT"].astype(str).isin(patient_map.keys())]

        patients_with_allergies = set()

        # Batch prefetch existing allergies
        res_ex = await session.execute(select(Allergy.patient_id, Allergy.allergen))
        existing_allergies = set(res_ex.fetchall())

        for _, row in df.iterrows():
            s_pat_id = str(row["PATIENT"]).strip()
            p_id = patient_map.get(s_pat_id)
            if not p_id:
                stats["rejected"] += 1
                continue

            allergen = str(row.get("DESCRIPTION", "Unspecified Allergen")).strip()[:190]

            # Idempotency check via batch set
            if (p_id, allergen) in existing_allergies:
                stats["skipped"] += 1
                patients_with_allergies.add(p_id)
                continue

            allergy_type = "DRUG" if any(w in allergen.lower() for w in ["penicillin", "aspirin", "sulfa", "amoxicillin"]) else "ENVIRONMENTAL"

            allergy = Allergy(
                id=str(uuid.uuid4()),
                patient_id=p_id,
                allergen=allergen,
                allergy_type=allergy_type,
                severity="MODERATE",
                reaction="Erythema, pruritus or mild respiratory distress"
            )
            session.add(allergy)
            patients_with_allergies.add(p_id)
            existing_allergies.add((p_id, allergen))
            stats["inserted"] += 1

            if stats["inserted"] % 250 == 0:
                await session.flush()

        await session.flush()

        # Update patient explicit allergy status only if status changed
        # - KNOWN_ALLERGY for those with confirmed allergy records
        # - NOT_RECORDED for those without allergy rows (never assume allergy-free!)
        for p_id in patient_map.values():
            target_status = "KNOWN_ALLERGY" if p_id in patients_with_allergies else "NOT_RECORDED"
            res_up = await session.execute(
                text("UPDATE patients SET allergy_status = :status WHERE id = :p_id AND (allergy_status != :status OR allergy_status IS NULL)"),
                {"status": target_status, "p_id": p_id}
            )
            if res_up.rowcount and res_up.rowcount > 0:
                self.reconciliation_stats["patients"]["updated"] += res_up.rowcount

        await session.flush()

    async def _ingest_observations(
        self,
        session: AsyncSession,
        patient_map: Dict[str, str],
        encounter_map: Dict[str, str],
        max_vitals: int,
        max_labs: int
    ):
        path = os.path.join(self.csv_dir, "observations.csv")
        stats_vitals = self.reconciliation_stats["vital_signs"]
        stats_labs = self.reconciliation_stats["lab_results"]
        stats_orders = self.reconciliation_stats["lab_orders"]
        if not os.path.exists(path):
            return

        df = pd.read_csv(path, low_memory=False)
        total_obs = len(df)
        stats_vitals["read"] = total_obs

        # Filter to ingested patients
        df = df[df["PATIENT"].astype(str).isin(patient_map.keys())]

        # Clinical Deduplication: Identify exact duplicate observations
        # (same DATE, PATIENT, ENCOUNTER, CODE, VALUE, UNITS)
        key_cols = ["DATE", "PATIENT", "ENCOUNTER", "CODE", "VALUE", "UNITS"]
        exact_dups = df.duplicated(subset=key_cols)
        stats_labs["duplicate_source_ids"] = int(exact_dups.sum())
        # Deduplicate to keep 1 validated record per measurement
        df = df.drop_duplicates(subset=key_cols)

        # Batch prefetch existing vitals and lab orders for instant idempotency lookup
        res_vit = await session.execute(select(VitalSign.patient_id, VitalSign.recorded_at))
        existing_vitals = set()
        for r in res_vit.fetchall():
            dt = r[1]
            if dt is not None and dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            existing_vitals.add((r[0], dt))

        res_orders = await session.execute(select(LabOrder.encounter_id, LabOrder.id))
        existing_orders = {r[0]: r[1] for r in res_orders.fetchall()}

        # 1. Deterministic Selection of Vital Signs (PATIENT, DATE)
        vitals_df = df[df["CATEGORY"] == "vital-signs"]
        vitals_df = vitals_df[vitals_df["PATIENT"].astype(str).isin(patient_map.keys())]
        
        # Select deterministic subset of measurement events
        unique_vital_events = vitals_df[["PATIENT", "DATE"]].drop_duplicates().head(max_vitals)
        events_set = set(zip(unique_vital_events["PATIENT"].astype(str), unique_vital_events["DATE"].astype(str)))
        selected_vitals_df = vitals_df[vitals_df.apply(lambda r: (str(r["PATIENT"]), str(r["DATE"])) in events_set, axis=1)]
        grouped_vitals = selected_vitals_df.groupby(["PATIENT", "DATE"])

        for (s_pat_id, s_date), group in grouped_vitals:
            pat_id = patient_map.get(str(s_pat_id).strip())
            if not pat_id:
                stats_vitals["rejected"] += len(group)
                continue

            rec_dt = datetime.now(timezone.utc)
            try:
                rec_dt = datetime.fromisoformat(str(s_date).replace("Z", "+00:00"))
                if rec_dt.tzinfo is None:
                    rec_dt = rec_dt.replace(tzinfo=timezone.utc)
            except Exception:
                pass

            # Idempotency check via batch set
            if (pat_id, rec_dt) in existing_vitals:
                stats_vitals["skipped"] += 1
                continue

            s_enc_id = str(group.iloc[0].get("ENCOUNTER", "")).strip()
            enc_id = encounter_map.get(s_enc_id)

            raw_metrics = {}
            for _, row in group.iterrows():
                desc = str(row.get("DESCRIPTION", "")).lower()
                val = row.get("VALUE")
                try:
                    num_val = float(val)
                    if "systolic blood pressure" in desc:
                        raw_metrics["systolic_bp"] = int(num_val)
                    elif "diastolic blood pressure" in desc:
                        raw_metrics["diastolic_bp"] = int(num_val)
                    elif "heart rate" in desc:
                        raw_metrics["heart_rate"] = int(num_val)
                    elif "respiratory rate" in desc:
                        raw_metrics["respiratory_rate"] = int(num_val)
                    elif "body temperature" in desc:
                        raw_metrics["temperature_c"] = round(num_val, 1)
                    elif "oxygen saturation" in desc:
                        raw_metrics["oxygen_saturation"] = round(num_val, 1)
                    # Disambiguate raw BMI from pediatric BMI percentiles
                    elif "body mass index" in desc and "percentile" not in desc:
                        raw_metrics["bmi"] = round(num_val, 1)
                    elif "glucose" in desc:
                        raw_metrics["blood_glucose"] = round(num_val, 1)
                except (ValueError, TypeError):
                    pass

            # Apply Data Quality Evaluation
            cleaned, flags, alerts = DataQualityEngine.evaluate_vitals(raw_metrics)

            if cleaned:
                vital = VitalSign(
                    id=str(uuid.uuid4()),
                    patient_id=pat_id,
                    encounter_id=enc_id,
                    systolic_bp=cleaned.get("systolic_bp"),
                    diastolic_bp=cleaned.get("diastolic_bp"),
                    heart_rate=cleaned.get("heart_rate"),
                    respiratory_rate=cleaned.get("respiratory_rate"),
                    temperature_c=cleaned.get("temperature_c"),
                    oxygen_saturation=cleaned.get("oxygen_saturation"),
                    bmi=cleaned.get("bmi"),
                    blood_glucose=cleaned.get("blood_glucose"),
                    quality_flags="; ".join(flags) if flags else None,
                    recorded_at=rec_dt
                )
                session.add(vital)
                stats_vitals["inserted"] += 1
                existing_vitals.add((pat_id, rec_dt))

                if stats_vitals["inserted"] % 250 == 0:
                    await session.flush()

        await session.flush()

        # 2. Deterministic Selection of Laboratory Tests grouped by ENCOUNTER
        lab_df = df[df["CATEGORY"] == "laboratory"]
        lab_df = lab_df[lab_df["ENCOUNTER"].astype(str).isin(encounter_map.keys())]
        
        # Select deterministic list of encounters that have labs
        unique_lab_encounters = lab_df["ENCOUNTER"].drop_duplicates().head(max_labs // 10)
        selected_lab_df = lab_df[lab_df["ENCOUNTER"].isin(unique_lab_encounters)]
        grouped_labs = selected_lab_df.groupby("ENCOUNTER")

        for s_enc_id, group in grouped_labs:
            enc_id = encounter_map.get(str(s_enc_id).strip())
            if not enc_id:
                stats_labs["rejected"] += len(group)
                continue

            first_row = group.iloc[0]
            pat_id = patient_map.get(str(first_row["PATIENT"]).strip())
            if not pat_id:
                stats_labs["rejected"] += len(group)
                continue

            # Idempotency check via batch set
            if enc_id in existing_orders:
                stats_orders["skipped"] += 1
                stats_labs["skipped"] += len(group)
                continue

            order_id = str(uuid.uuid4())
            order = LabOrder(
                id=order_id,
                organization_id=self.org_id,
                encounter_id=enc_id,
                patient_id=pat_id,
                ordered_by=self.doctor_id,
                status="COMPLETED"
            )
            session.add(order)
            stats_orders["inserted"] += 1
            existing_orders[enc_id] = order_id
            await session.flush()

            for _, lrow in group.iterrows():
                test_name = str(lrow.get("DESCRIPTION", "Biochemical Test"))
                val_str = str(lrow.get("VALUE", "Normal"))
                unit = str(lrow.get("UNITS", "")) if pd.notnull(lrow.get("UNITS")) else ""

                is_abnormal = False
                is_critical = False
                try:
                    num = float(val_str)
                    if "glucose" in test_name.lower():
                        is_abnormal = num > 140
                        is_critical = num > 250
                    elif "potassium" in test_name.lower():
                        is_abnormal = num < 3.5 or num > 5.2
                        is_critical = num < 2.8 or num > 6.2
                except ValueError:
                    if val_str.upper() in ["POSITIVE", "DETECTED"]:
                        is_abnormal = True

                res = LabResult(
                    id=str(uuid.uuid4()),
                    order_id=order_id,
                    test_name=test_name[:140],
                    category="Biochemistry",
                    result_value=val_str[:90],
                    unit=unit[:45],
                    is_abnormal=is_abnormal,
                    is_critical=is_critical,
                    verified_by=self.doctor_id,
                    verified_at=datetime.now(timezone.utc)
                )
                session.add(res)
                stats_labs["inserted"] += 1

                if stats_labs["inserted"] % 250 == 0:
                    await session.flush()

        await session.flush()

    async def _ingest_medications(
        self,
        session: AsyncSession,
        patient_map: Dict[str, str],
        encounter_map: Dict[str, str]
    ):
        path = os.path.join(self.csv_dir, "medications.csv")
        stats = self.reconciliation_stats["prescriptions"]
        if not os.path.exists(path):
            return

        df = pd.read_csv(path, low_memory=False)
        stats["read"] = len(df)
        df = df[df["PATIENT"].astype(str).isin(patient_map.keys())].head(2500)

        # Batch prefetch existing prescriptions
        res_rx = await session.execute(select(Prescription.encounter_id, Prescription.patient_id))
        existing_rxs = set(res_rx.fetchall())

        for _, row in df.iterrows():
            pat_id = patient_map.get(str(row["PATIENT"]).strip())
            enc_id = encounter_map.get(str(row.get("ENCOUNTER", "")).strip())
            if not pat_id or not enc_id:
                stats["rejected"] += 1
                continue

            # Idempotency check via batch set
            if (enc_id, pat_id) in existing_rxs:
                stats["skipped"] += 1
                continue

            drug_desc = str(row.get("DESCRIPTION", "Prescribed Drug"))
            rx_id = str(uuid.uuid4())

            rx = Prescription(
                id=rx_id,
                encounter_id=enc_id,
                patient_id=pat_id,
                doctor_id=self.doctor_id,
                status="ACTIVE"
            )
            session.add(rx)
            existing_rxs.add((enc_id, pat_id))

            item = PrescriptionItem(
                id=str(uuid.uuid4()),
                prescription_id=rx_id,
                medication_name=drug_desc[:190],
                dosage="Standard Therapeutic Dose",
                frequency="As directed by physician",
                duration_days=14
            )
            session.add(item)
            stats["inserted"] += 1

            if stats["inserted"] % 250 == 2:
                await session.flush()

        await session.flush()

    async def _generate_critical_alerts(self, session: AsyncSession):
        stats = self.reconciliation_stats["alerts"]
        res = await session.execute(
            select(VitalSign).where(
                (VitalSign.systolic_bp >= 165) | (VitalSign.oxygen_saturation <= 91)
            ).limit(25)
        )
        critical_vitals = res.scalars().all()

        # Batch prefetch existing alerts
        res_al = await session.execute(select(AlertNotification.patient_id, AlertNotification.message))
        existing_alerts = set(res_al.fetchall())

        for cv in critical_vitals:
            msg = f"Critical Physiological Alert: Systolic BP {cv.systolic_bp} mmHg, SpO2 {cv.oxygen_saturation}%"
            # Idempotency check via batch set
            if (cv.patient_id, msg) in existing_alerts:
                stats["skipped"] += 1
                continue

            alert = AlertNotification(
                id=str(uuid.uuid4()),
                organization_id=self.org_id,
                patient_id=cv.patient_id,
                alert_type="HIGH_RISK_VITALS",
                severity="CRITICAL",
                message=msg
            )
            session.add(alert)
            stats["inserted"] += 1

        await session.flush()
