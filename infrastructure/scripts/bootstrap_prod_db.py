"""
MediVora AI Production Database Role Bootstrap & Controlled Governance Key Sync (Phase 6B).

Subcommands:
  --init-roles        Idempotently provisions `medivora_deployer` and `medivora_app` before Alembic runs.
  --sync-signing-key  Idempotently registers active HMAC key in `auth_governance.signing_keys`.
  --seed-synthetic    Explicit opt-in only (`ALLOW_SYNTHETIC_DEMO_SEED=true`); seeds synthetic demo records & ML registry.
"""
from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path
import sys
from urllib.parse import urlparse

import asyncpg

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
_BACKEND_ROOT = str(Path(_REPO_ROOT) / "backend")
for _p in (_REPO_ROOT, _BACKEND_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _raw_asyncpg_dsn(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


async def init_roles() -> None:
    admin_url = os.environ["POSTGRES_ADMIN_URL"]
    deployer_pw = os.environ["MEDIVORA_DEPLOYER_PASSWORD"]
    app_pw = os.environ["MEDIVORA_APP_PASSWORD"]
    parsed = urlparse(_raw_asyncpg_dsn(admin_url))
    db_name = parsed.path.lstrip("/") or "medivora_db"

    conn = await asyncpg.connect(_raw_asyncpg_dsn(admin_url))
    try:
        for role_name, role_pw, attrs in (
            ("medivora_deployer", deployer_pw, "LOGIN NOSUPERUSER NOCREATEDB CREATEROLE NOINHERIT"),
            ("medivora_app", app_pw, "LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"),
        ):
            exists = await conn.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", role_name)
            escaped_pw = role_pw.replace("'", "''")
            if exists:
                await conn.execute(f"ALTER ROLE {role_name} WITH PASSWORD '{escaped_pw}' {attrs};")
            else:
                await conn.execute(f"CREATE ROLE {role_name} WITH PASSWORD '{escaped_pw}' {attrs};")

        await conn.execute(f"GRANT ALL PRIVILEGES ON DATABASE {db_name} TO medivora_deployer;")
        await conn.execute(f"GRANT CONNECT ON DATABASE {db_name} TO medivora_app;")
        await conn.execute("GRANT USAGE, CREATE ON SCHEMA public TO medivora_deployer;")
        await conn.execute("GRANT USAGE ON SCHEMA public TO medivora_app;")
        await conn.execute(
            "ALTER DEFAULT PRIVILEGES FOR ROLE medivora_deployer IN SCHEMA public "
            "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO medivora_app;"
        )
        await conn.execute(
            "ALTER DEFAULT PRIVILEGES FOR ROLE medivora_deployer IN SCHEMA public "
            "GRANT USAGE, SELECT ON SEQUENCES TO medivora_app;"
        )
    finally:
        await conn.close()
    print("[BOOTSTRAP] Roles `medivora_deployer` and `medivora_app` verified.")


async def sync_signing_key() -> None:
    admin_url = os.environ["POSTGRES_ADMIN_URL"]
    key_id = os.environ["GOVERNANCE_ASSERTION_SIGNING_KEY_ID"]
    secret = os.environ["GOVERNANCE_ASSERTION_SIGNING_SECRET"].encode("utf-8")
    if len(secret) < 32:
        raise RuntimeError("GOVERNANCE_ASSERTION_SIGNING_SECRET must be >= 32 bytes.")

    conn = await asyncpg.connect(_raw_asyncpg_dsn(admin_url))
    try:
        await conn.execute(
            """
            INSERT INTO auth_governance.signing_keys (key_id, secret_key, algorithm, is_active)
            VALUES ($1, $2, 'HS256', TRUE)
            ON CONFLICT (key_id) DO UPDATE
            SET secret_key = EXCLUDED.secret_key, is_active = TRUE, retired_at = NULL;
            """,
            key_id,
            secret,
        )
        # Grant DML on non-Phase-5 operational tables cleanly without altering 8d2e1c9b3a4f governance grants
        await conn.execute(
            """
            DO $$
            DECLARE
                t RECORD;
            BEGIN
                FOR t IN
                    SELECT tablename FROM pg_tables
                    WHERE schemaname = 'public'
                      AND tablename NOT IN (
                        'alembic_version',
                        'ml_models', 'ml_model_versions', 'ml_model_approvals',
                        'ml_feature_definitions', 'ml_prediction_logs',
                        'clinical_prediction_reviews', 'ml_ground_truth_outcomes',
                        'ml_drift_metrics', 'clinical_followup_evidence_records'
                      )
                LOOP
                    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.%I TO medivora_app', t.tablename);
                END LOOP;
            END $$;
            """
        )
        await conn.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO medivora_app;")
    finally:
        await conn.close()
    print(f"[BOOTSTRAP] Governance signing key '{key_id}' registered.")


async def run_synthetic_seed() -> None:
    if os.environ.get("ALLOW_SYNTHETIC_DEMO_SEED", "").strip().lower() != "true":
        raise RuntimeError(
            "Refusing synthetic seed: ALLOW_SYNTHETIC_DEMO_SEED=true must be explicitly set."
        )

    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy.future import select
    from app.models.all_models import Organization
    from app.scripts.seed_data import seed_database
    from app.services.seed_300bed_hospital import seed_300bed_hospital_data
    from ml.registry.seed_governance_registry import seed_database as seed_governance

    admin_url = os.environ["POSTGRES_ADMIN_URL"]
    if admin_url.startswith("postgresql://"):
        admin_url = admin_url.replace("postgresql://", "postgresql+asyncpg://", 1)

    await seed_database()
    admin_engine = create_async_engine(admin_url, echo=False, future=True)
    admin_factory = async_sessionmaker(bind=admin_engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with admin_factory() as db:
            org = (await db.execute(select(Organization).limit(1))).scalars().first()
            if org:
                await seed_300bed_hospital_data(db, org.id)
                await db.commit()
    finally:
        await admin_engine.dispose()

    await seed_governance(
        db_url=os.environ.get("APP_RUNTIME_DATABASE_URL", os.environ["DATABASE_URL"]),
        create_schema=False,
        bootstrap_admin_url=admin_url,
    )
    print("[BOOTSTRAP] Opt-in synthetic demo dataset & ML registry initialized cleanly.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--init-roles", action="store_true")
    parser.add_argument("--sync-signing-key", action="store_true")
    parser.add_argument("--seed-synthetic", action="store_true")
    args = parser.parse_args()

    async def _run() -> None:
        if args.init_roles:
            await init_roles()
        if args.sync_signing_key:
            await sync_signing_key()
        if args.seed_synthetic:
            await run_synthetic_seed()

    asyncio.run(_run())


if __name__ == "__main__":
    main()
