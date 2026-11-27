import asyncio
import asyncpg

async def check_users():
    conn = await asyncpg.connect("postgresql://medivora:medivora_secure_pass@localhost:5433/medivora_e2e_db")
    rows = await conn.fetch("SELECT id, email, full_name, role, organization_id FROM users")
    for r in rows:
        print(dict(r))
    await conn.close()

if __name__ == "__main__":
    asyncio.run(check_users())
