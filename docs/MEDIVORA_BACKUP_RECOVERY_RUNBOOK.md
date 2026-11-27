# MediVora AI — PostgreSQL Backup, Restore & Migration Recovery Runbook

## 1. Scope & Supported Databases
This runbook documents the verified physical/logical backup, restore, and schema recovery procedures for MediVora AI PostgreSQL 17 databases (`medivora_db`, `medivora_test_db`, `medivora_e2e_db`).

## 2. Pre-Change Backup Procedure (pg_dump Custom Format)
Always capture a custom-format compressed dump (`-Fc`) before running Alembic migrations, ETL bulk loads, or administrative data operations:

```powershell
$env:PGPASSWORD="<DB_PASSWORD>"
$pg_dump = "C:\Program Files\PostgreSQL\17\bin\pg_dump.exe"
& $pg_dump -h localhost -p 5433 -U medivora -Fc -f "backup_medivora_db_$(Get-Date -Format 'yyyyMMdd_HHmmss').dump" medivora_db
```

Verify the dump archive table of contents before proceeding:

```powershell
& "C:\Program Files\PostgreSQL\17\bin\pg_restore.exe" --list "backup_medivora_db_<timestamp>.dump" | Select-Object -First 30
```

## 3. Isolated Recovery & Pre-Upgrade Verification Drill
Never apply schema downgrades or experimental migrations directly against a live database without validating on a restored clone first:

```powershell
$env:PGPASSWORD="<DB_PASSWORD>"
$psql = "C:\Program Files\PostgreSQL\17\bin\psql.exe"
$pg_restore = "C:\Program Files\PostgreSQL\17\bin\pg_restore.exe"

& $psql -h localhost -p 5433 -U medivora -d postgres -c "DROP DATABASE IF EXISTS medivora_recovery_drill;" -c "CREATE DATABASE medivora_recovery_drill OWNER medivora;"
& $pg_restore -h localhost -p 5433 -U medivora -d medivora_recovery_drill --no-owner --no-privileges "backup_medivora_db_<timestamp>.dump"

Push-Location medivora-ai\backend
$env:DATABASE_URL="postgresql+asyncpg://medivora:<DB_PASSWORD>@localhost:5433/medivora_recovery_drill"
alembic upgrade head
alembic current
alembic check
Pop-Location
```

## 4. Row-Count & Timestamp Reconciliation Checks
After any restore or migration, confirm row preservation across core clinical/operational tables:

```sql
SELECT count(*) AS patients FROM patients;
SELECT count(*) AS encounters FROM encounters;
SELECT count(*) AS vital_signs FROM vital_signs;
SELECT version_num FROM alembic_version;
```

## 5. Rollback Procedure
1. Stop application API workers cleanly (`SIGTERM`) so no in-flight writes span rollback boundaries.
2. Either:
   - Run `alembic downgrade <target_revision>` if only an additive/reversible schema change needs reversal, **or**
   - Restore the pre-change `.dump` archive into a clean target database with `pg_restore --clean --if-exists` and cut over `DATABASE_URL`.
3. Re-run `alembic current`, `alembic check`, and smoke checks (`/health`) before restoring traffic.

## 6. Operational Constraints & Remaining Risks
- Custom-format `pg_dump` backups provide point-in-time logical snapshots; continuous Point-In-Time Recovery (PITR) requires PostgreSQL WAL archiving (`archive_mode = on`) in production deployments.
- Encrypted off-site backup replication and automated restore cadence are deployment infrastructure responsibilities outside the local development database cluster.

