"""
MediVora AI Disaster Recovery Drill Simulation (Phase 6G).

Simulates an automated DR failover drill:
1. Performs live AES-256-GCM encrypted backup of the active database (medivora_e2e_db).
2. Verifies raw and encrypted SHA-256 checksums and JSON manifest.
3. Provisions isolated drill target database (medivora_dr_drill_db).
4. Applies Alembic forward migrations up to head (d4e5f6a7b8c9).
5. Restores encrypted backup into drill target using restore_prod_db.py.
6. Validates post-restore row counts, alembic revision, and 16 RLS policies under unprivileged medivora_app role.
7. Safely tears down the drill database.
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import time

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPTS_DIR = Path(__file__).resolve().parent
for _p in (str(_REPO_ROOT), str(_SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from backup_prod_db import create_encrypted_backup  # noqa: E402
from restore_prod_db import restore_encrypted_backup  # noqa: E402

PSQL_EXE = r"C:\Program Files\PostgreSQL\17\bin\psql.exe"
SOURCE_DB_URL = "postgresql+asyncpg://medivora:medivora_secure_pass@localhost:5433/medivora_e2e_db"
DRILL_DB_URL = "postgresql+asyncpg://medivora:medivora_secure_pass@localhost:5433/medivora_dr_drill_db"
BACKUP_DIR = _REPO_ROOT / "infrastructure" / "backups"
ENCRYPTION_KEY = "medivora-production-dr-key-2026-phase6g"


def run_psql(cmd: str) -> None:
    env = os.environ.copy()
    env["PGPASSWORD"] = "medivora_secure_pass"
    res = subprocess.run(  # noqa: S603
        [PSQL_EXE, "-h", "localhost", "-p", "5433", "-U", "medivora", "-d", "postgres", "-c", cmd],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    print(f"[psql] {cmd.strip()} -> {res.stdout.strip()}")


def run_alembic_upgrade() -> None:
    env = os.environ.copy()
    env["DATABASE_URL"] = DRILL_DB_URL
    env["MIGRATION_DATABASE_URL"] = DRILL_DB_URL
    res = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "alembic", "-c", str(_REPO_ROOT / "backend" / "alembic.ini"), "upgrade", "head"],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
        env=env,
    )
    if res.returncode != 0:
        print(f"[alembic ERROR] stderr:\n{res.stderr}\nstdout:\n{res.stdout}")
        sys.exit(res.returncode)
    print(f"[alembic] upgrade head on drill DB -> {res.stdout.strip()[:100]}...")


async def main() -> int:
    os.environ["BACKUP_ENCRYPTION_KEY"] = ENCRYPTION_KEY
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    print("=== Step 1: Create live encrypted backup ===")
    backup_result = await create_encrypted_backup(
        db_url=SOURCE_DB_URL,
        output_dir=BACKUP_DIR,
        encryption_key=ENCRYPTION_KEY,
        retention_days=30,
    )
    archive_path = Path(backup_result["archive_path"])
    manifest_path = Path(backup_result["manifest_path"])
    manifest = backup_result["manifest"]
    print(f"Encrypted Archive: {archive_path.name} ({manifest['encrypted_size_bytes']} bytes)")
    print(f"Raw SHA-256:       {manifest['raw_sha256']}")
    print(f"Encrypted SHA-256: {manifest['encrypted_sha256']}")
    print(f"Tables backed up:  {manifest['total_tables']} tables, {manifest['total_rows']} total rows")
    print(f"RLS safeguards:    Verified={manifest['rls_safeguards_verified']}")

    print("\n=== Step 2: Provision scratch drill database ===")
    run_psql("DROP DATABASE IF EXISTS medivora_dr_drill_db;")
    run_psql("CREATE DATABASE medivora_dr_drill_db OWNER medivora;")
    run_psql("GRANT ALL PRIVILEGES ON DATABASE medivora_dr_drill_db TO medivora_app;")

    print("\n=== Step 3: Apply migrations to drill database ===")
    run_alembic_upgrade()

    print("\n=== Step 4: Restore encrypted backup into drill database ===")
    restore_result = await restore_encrypted_backup(
        backup_file=archive_path,
        manifest_file=manifest_path,
        target_db_url=DRILL_DB_URL,
        force_restore_target=True,
        encryption_key=ENCRYPTION_KEY,
    )
    print(f"Restored Alembic Revision: {restore_result['restored_alembic_revision']}")
    print(f"Alembic CLI output:        {restore_result['alembic_cli_current']}")
    print(f"RLS safeguards verified:   {restore_result['rls_safeguards_verified']}")
    print(f"Tables checked:            {len(restore_result['verified_table_counts'])} tables verified")

    print("\n=== Step 5: Tear down scratch drill database ===")
    run_psql("DROP DATABASE medivora_dr_drill_db;")

    duration = time.perf_counter() - t0
    print(f"\n[PASS] Disaster Recovery Drill simulation completed successfully in {duration:.2f} seconds!")
    print(json.dumps({
        "status": "PASSED",
        "drill_duration_seconds": round(duration, 2),
        "backup_archive": archive_path.name,
        "raw_sha256": manifest["raw_sha256"],
        "encrypted_sha256": manifest["encrypted_sha256"],
        "restored_alembic_revision": restore_result["restored_alembic_revision"],
        "rls_safeguards_verified": restore_result["rls_safeguards_verified"],
        "verified_tables_count": len(restore_result["verified_table_counts"]),
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
