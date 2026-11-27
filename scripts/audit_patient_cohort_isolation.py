import asyncio
import json
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import text

async def main():
    engine = create_async_engine('postgresql+asyncpg://medivora:medivora_secure_pass@localhost:5433/medivora_db')
    async with engine.connect() as conn:
        res = await conn.execute(text("SELECT id, mrn, first_name, last_name, organization_id, created_at FROM patients WHERE id = 'p-gov-78291b';"))
        test_pat = res.mappings().first()
        print('TEST_PATIENT:', dict(test_pat) if test_pat else None)

        res = await conn.execute(text("SELECT count(*) FROM encounters WHERE patient_id = 'p-gov-78291b';"))
        print('TEST_PATIENT_ENCOUNTERS:', res.scalar())

        res = await conn.execute(text("SELECT count(*) FROM prescriptions WHERE patient_id = 'p-gov-78291b';"))
        print('TEST_PATIENT_PRESCRIPTIONS:', res.scalar())

        res = await conn.execute(text("SELECT count(*) FROM patient_instructions WHERE patient_id = 'p-gov-78291b';"))
        print('TEST_PATIENT_INSTRUCTIONS:', res.scalar())

        # Synthea counts
        res = await conn.execute(text("SELECT count(*) FROM patients WHERE id != 'p-gov-78291b';"))
        print('SYNTHEA_PATIENTS_COUNT:', res.scalar())

        res = await conn.execute(text("SELECT count(*) FROM encounters WHERE patient_id != 'p-gov-78291b';"))
        print('SYNTHEA_ENCOUNTERS_COUNT:', res.scalar())

        res = await conn.execute(text("SELECT count(*) FROM prescriptions WHERE patient_id != 'p-gov-78291b';"))
        print('SYNTHEA_PRESCRIPTIONS_COUNT:', res.scalar())

        # Check organizations of Synthea patients
        res = await conn.execute(text("SELECT DISTINCT organization_id, count(*) FROM patients WHERE id != 'p-gov-78291b' GROUP BY organization_id;"))
        print('SYNTHEA_ORGS:', [dict(r) for r in res.mappings().fetchall()])

        # Check all organizations in database
        res = await conn.execute(text("SELECT id, name FROM organizations;"))
        print('ALL_ORGS:', [dict(r) for r in res.mappings().fetchall()])

        # Verify sample of Synthea patient ID range
        res = await conn.execute(text("SELECT min(id), max(id) FROM patients WHERE id != 'p-gov-78291b';"))
        min_id, max_id = res.fetchone()
        print('SYNTHEA_ID_MIN_MAX:', min_id, max_id)

    await engine.dispose()

if __name__ == '__main__':
    asyncio.run(main())
