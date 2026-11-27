import asyncio
import asyncpg

async def check():
    conn = await asyncpg.connect("postgresql://medivora:medivora_secure_pass@localhost:5433/medivora_e2e_db")
    rev = await conn.fetchval("SELECT version_num FROM alembic_version")
    tables = await conn.fetchval("SELECT count(1) FROM information_schema.tables WHERE table_schema = 'public'")
    users = await conn.fetchval("SELECT count(1) FROM users")
    patients = await conn.fetchval("SELECT count(1) FROM patients")
    print(f"medivora_e2e_db: revision={rev}, tables={tables}, users={users}, patients={patients}")
    await conn.close()

if __name__ == "__main__":
    asyncio.run(check())
