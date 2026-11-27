import sys
import os
sys.path.append(os.path.abspath('medivora-ai/backend'))
from app.etl.eda_analyzer import SyntheaEDA

def main():
    csv_dir = os.path.abspath('medivora-ai/ml/synthea/output/csv')
    eda = SyntheaEDA(csv_dir)
    tables_info = eda.inspect_tables()
    integrity = eda.validate_referential_integrity()

    print("=" * 65)
    print("MEDIVORA AI — SYNTHEA SYNTHETIC HEALTHCARE DATASET ANALYSIS")
    print("=" * 65)
    print(f"Data Directory: {csv_dir}\n")

    print("--- 1. TABLE INVENTORY & VOLUME ---")
    for t, info in tables_info.items():
        if info['status'] == 'AVAILABLE':
            print(f"  ✓ {t:<22}: {info['total_rows']:>8,} rows | {len(info['columns']):>2} columns")
        else:
            print(f"  ✗ {t:<22}: MISSING")

    print("\n--- 2. REFERENTIAL INTEGRITY CHECKS ---")
    print(f"  Patients count           : {integrity.get('patients_count', 0):,}")
    print(f"  Encounters count         : {integrity.get('encounters_count', 0):,}")
    print(f"  Orphan encounters        : {integrity.get('orphan_encounters', 0)} (Expected: 0)")
    print(f"  Patients with encounters : {integrity.get('patients_with_encounters', 0):,}")
    print(f"  Conditions recorded      : {integrity.get('conditions_count', 0):,}")
    print(f"  Observations recorded    : {integrity.get('observations_count', 0):,}")

    print("\n--- 3. TOP CLINICAL CONDITIONS RECORDED ---")
    for cond, cnt in list(integrity.get('top_conditions', {}).items())[:10]:
        print(f"  • {cond:<45}: {cnt:>6,} occurrences")

    print("\n--- 4. OBSERVATION CATEGORIES ---")
    for cat, cnt in integrity.get('observation_categories', {}).items():
        print(f"  • {cat:<30}: {cnt:>8,} records")
    print("=" * 65)

if __name__ == '__main__':
    main()

