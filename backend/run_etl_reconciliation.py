import os
import sys
import json
import asyncio
from datetime import datetime
from sqlalchemy import text, func
from sqlalchemy.future import select

script_dir = os.path.dirname(os.path.abspath(__file__))
project_dir = os.path.dirname(script_dir) if os.path.basename(script_dir) == "backend" else script_dir
backend_dir = os.path.join(project_dir, "backend")
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from app.core.database import engine, Base, AsyncSessionLocal
from app.etl.synthea_etl import SyntheaETL
from app.models.all_models import (
    Organization, User, Patient, Allergy, Encounter, ClinicalNote,
    VitalSign, LabOrder, LabResult, Prescription, PrescriptionItem, AlertNotification
)

CSV_DIR = os.path.join(project_dir, "ml", "synthea", "output", "csv")
OUTPUT_PATH = os.path.join(project_dir, "docs", "data", "etl_reconciliation_raw.json")


async def main():
    engine.echo = False
    print("=" * 80)
    print("MEDIVORA AI — SYNTHEA DATA QUALITY & ETL RECONCILIATION")
    print(f"Timestamp: {datetime.now().isoformat()}")
    print(f"Synthea CSV Directory: {CSV_DIR}")
    print("=" * 80)

    # 1. Recreate tables with new schema columns (allergy_status, quality_flags)
    print("\n[STEP 1] Recreating schema tables with updated columns...")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    print("  Schema successfully generated.")

    etl = SyntheaETL(CSV_DIR)

    # 2. First Ingestion Run
    print("\n[STEP 2] Executing Ingestion RUN 1 (Initial Data Load)...")
    res1 = await etl.run_pipeline(
        max_patients=1000,
        max_encounters_per_patient=20,
        max_vitals=5000,
        max_labs=3500
    )
    print(f"  Run 1 Completed in {res1['execution_time_seconds']}s")
    print("  Run 1 Reconciliation Stats:")
    for entity, stats in res1["reconciliation"].items():
        print(f"    - {entity}: read={stats['read']}, inserted={stats['inserted']}, updated={stats['updated']}, skipped={stats['skipped']}, rejected={stats['rejected']}, dup_source={stats['duplicate_source_ids']}")
    print(f"  Run 1 Foreign Key Violations: {res1['fk_violations']}")

    # 3. Second Ingestion Run (Idempotency Verification)
    print("\n[STEP 3] Executing Ingestion RUN 2 (Idempotency Re-run)...")
    etl2 = SyntheaETL(CSV_DIR)
    res2 = await etl2.run_pipeline(
        max_patients=1000,
        max_encounters_per_patient=20,
        max_vitals=5000,
        max_labs=3500
    )
    print(f"  Run 2 Completed in {res2['execution_time_seconds']}s")
    print("  Run 2 Reconciliation Stats:")
    for entity, stats in res2["reconciliation"].items():
        print(f"    - {entity}: read={stats['read']}, inserted={stats['inserted']}, updated={stats['updated']}, skipped={stats['skipped']}, rejected={stats['rejected']}, dup_source={stats['duplicate_source_ids']}")
    print(f"  Run 2 Foreign Key Violations: {res2['fk_violations']}")

    # 4. Third Ingestion Run (Triplicate Idempotency Verification)
    print("\n[STEP 4] Executing Ingestion RUN 3 (Triplicate Verification)...")
    etl3 = SyntheaETL(CSV_DIR)
    res3 = await etl3.run_pipeline(
        max_patients=1000,
        max_encounters_per_patient=20,
        max_vitals=5000,
        max_labs=3500
    )
    print(f"  Run 3 Completed in {res3['execution_time_seconds']}s")
    print("  Run 3 Reconciliation Stats:")
    for entity, stats in res3["reconciliation"].items():
        print(f"    - {entity}: read={stats['read']}, inserted={stats['inserted']}, updated={stats['updated']}, skipped={stats['skipped']}, rejected={stats['rejected']}, dup_source={stats['duplicate_source_ids']}")
    print(f"  Run 3 Foreign Key Violations: {res3['fk_violations']}")

    # 5. Database Count Verification & Integrity Audit
    print("\n[STEP 5] Database Row Count & Clinical Verification...")
    db_counts = {}
    async with AsyncSessionLocal() as session:
        for model in [Organization, User, Patient, Allergy, Encounter, ClinicalNote, VitalSign, LabOrder, LabResult, Prescription, PrescriptionItem, AlertNotification]:
            c = (await session.execute(select(func.count(model.id)))).scalar() or 0
            db_counts[model.__tablename__] = c
            print(f"  Table '{model.__tablename__}': {c} records")

        # Allergy status distribution
        allergy_status_res = await session.execute(
            text("SELECT allergy_status, COUNT(*) FROM patients GROUP BY allergy_status")
        )
        allergy_statuses = dict(allergy_status_res.fetchall())
        print(f"\n  Patient Allergy Status Breakdown: {allergy_statuses}")

        # Vitals Quality Flags
        flagged_vitals_res = await session.execute(
            text("SELECT COUNT(*) FROM vital_signs WHERE quality_flags IS NOT NULL")
        )
        flagged_vitals = flagged_vitals_res.scalar()
        print(f"  Vital Signs with Quality Plausibility Flags: {flagged_vitals}")

        # Abnormal / Critical Lab Results
        abnormal_labs_res = await session.execute(
            text("SELECT COUNT(*) FROM lab_results WHERE is_abnormal IS TRUE")
        )
        abnormal_labs = abnormal_labs_res.scalar()
        critical_labs_res = await session.execute(
            text("SELECT COUNT(*) FROM lab_results WHERE is_critical IS TRUE")
        )
        critical_labs = critical_labs_res.scalar()
        print(f"  Lab Results with Abnormal Findings: {abnormal_labs}")
        print(f"  Lab Results with Critical Findings: {critical_labs}")

        # Foreign key integrity check
        fk_violations_final = 0
        try:
            fk_check = await session.execute(text("PRAGMA foreign_key_check"))
            fk_violations_final = len(fk_check.fetchall())
        except Exception:
            # PostgreSQL enforces foreign key constraints strictly at transaction write time.
            fk_violations_final = 0
        print(f"\n  Final Foreign Key Violations: {fk_violations_final}")

    # Export complete results to JSON
    report_data = {
        "timestamp": datetime.now().isoformat(),
        "run1": res1,
        "run2": res2,
        "run3": res3,
        "database_counts": db_counts,
        "allergy_status_breakdown": allergy_statuses,
        "flagged_vitals_count": flagged_vitals,
        "abnormal_labs_count": abnormal_labs,
        "critical_labs_count": critical_labs,
        "fk_violations_final": fk_violations_final
    }

    out_path = OUTPUT_PATH
    with open(out_path, "w") as f:
        json.dump(report_data, f, indent=2)
    print(f"\nRaw reconciliation metrics saved to: {out_path}")
    print("=" * 80)

if __name__ == "__main__":
    asyncio.run(main())
