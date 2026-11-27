import asyncio
import os
import sys
import time
from sqlalchemy import text
from sqlalchemy.future import select

sys.path.append(os.path.abspath('medivora-ai/backend'))
from app.core.database import engine, Base, AsyncSessionLocal
from app.etl.synthea_etl import SyntheaETL
from app.models.all_models import (
    Organization, User, Patient, Allergy, Encounter,
    ClinicalNote, VitalSign, LabOrder, LabResult,
    Prescription, PrescriptionItem, AlertNotification
)


async def main():
    print("=" * 70)
    print("MEDIVORA AI — PRODUCTION SYNTHEA INGESTION PIPELINE")
    print("=" * 70)

    # 1. Initialize DB tables
    print("Step 1: Initializing database schema...")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("✓ Schema initialized successfully.")

    # 2. Run ETL Pipeline
    csv_dir = os.path.abspath('medivora-ai/ml/synthea/output/csv')
    print(f"Step 2: Commencing ingestion from {csv_dir}...")
    etl = SyntheaETL(csv_dir)
    stats = await etl.run_pipeline(
        max_patients=1000,
        max_encounters_per_patient=10,
        max_vitals=5000,
        max_labs=3000
    )

    print("\n" + "=" * 70)
    print("INGESTION PIPELINE EXECUTION SUMMARY")
    print("=" * 70)
    for entity, count in stats.items():
        if "rejected" in entity:
            print(f"  • {entity:<30}: {count:>8,} rejected/unlinked")
        elif "time" in entity:
            print(f"  • {entity:<30}: {count:>8.2f} seconds")
        else:
            print(f"  • {entity:<30}: {count:>8,} records ingested")

    # 3. Direct Database Verification
    print("\n" + "=" * 70)
    print("DIRECT DATABASE ROW COUNTS (PERSISTED STATE)")
    print("=" * 70)
    async with AsyncSessionLocal() as session:
        tables = [
            ("organizations", Organization),
            ("users", User),
            ("patients", Patient),
            ("allergies", Allergy),
            ("encounters", Encounter),
            ("clinical_notes", ClinicalNote),
            ("vital_signs", VitalSign),
            ("lab_orders", LabOrder),
            ("lab_results", LabResult),
            ("prescriptions", Prescription),
            ("prescription_items", PrescriptionItem),
            ("alert_notifications", AlertNotification)
        ]

        for tname, model in tables:
            cnt_res = await session.execute(text(f"SELECT count(*) FROM {tname}"))
            row_count = cnt_res.scalar() or 0
            print(f"  ✓ Table '{tname:<20}': {row_count:>7,} rows persisted")

        # Foreign key integrity check
        fk_check = await session.execute(text("PRAGMA foreign_key_check"))
        fk_violations = fk_check.fetchall()
        print("\n--- FOREIGN KEY INTEGRITY CHECK ---")
        if not fk_violations:
            print("  ✓ Zero foreign key violations detected across all relational tables.")
        else:
            print(f"  ✗ WARNING: {len(fk_violations)} FK violations found: {fk_violations}")

    print("=" * 70)

if __name__ == '__main__':
    asyncio.run(main())
