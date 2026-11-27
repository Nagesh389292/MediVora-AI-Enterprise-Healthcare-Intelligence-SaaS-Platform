import asyncio
import asyncpg
import json

async def check_fixture_records():
    conn = await asyncpg.connect("postgresql://medivora:medivora_secure_pass@localhost:5433/medivora_db")
    orgs = await conn.fetch("SELECT id, name FROM organizations WHERE id LIKE '%78291b%'")
    users = await conn.fetch("SELECT id, email, role FROM users WHERE id LIKE '%78291b%'")
    patients = await conn.fetch("SELECT id, mrn, first_name, last_name FROM patients WHERE id LIKE '%78291b%'")
    policies = await conn.fetch("SELECT id, policy_code FROM clinical_governance_policies WHERE id LIKE '%78291b%'")
    em_profiles = await conn.fetch("SELECT id, jurisdiction_code FROM hospital_emergency_profiles WHERE id LIKE '%78291b%'")
    instructions = await conn.fetch("SELECT id, instruction_series_id, version_number FROM patient_instructions WHERE id LIKE '%78291b%'")
    translations = await conn.fetch("SELECT id, target_language FROM instruction_translations WHERE id LIKE '%78291b%'")
    
    data = {
        "organizations": [dict(r) for r in orgs],
        "users": [dict(r) for r in users],
        "patients": [dict(r) for r in patients],
        "policies": [dict(r) for r in policies],
        "emergency_profiles": [dict(r) for r in em_profiles],
        "instructions": [dict(r) for r in instructions],
        "translations": [dict(r) for r in translations],
    }
    print(json.dumps(data, indent=2))
    await conn.close()

if __name__ == "__main__":
    asyncio.run(check_fixture_records())
