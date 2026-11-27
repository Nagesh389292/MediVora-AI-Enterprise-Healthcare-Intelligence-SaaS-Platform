# MediVora AI — Backup & Restore Runbook

**Version:** 1.0.0 (Phase 6G)  
**Classification:** Operational Runbook / Infrastructure & Data Protection  
**Compliance Standards:** HIPAA §164.312(a)(2)(iv) (Encryption and Decryption), §164.308(a)(7)(ii)(A) (Data Backup Plan)  
**Operating Mode:** `SYNTHETIC_WORKFLOW_VALIDATION_ONLY`  

---

## 1. Backup Strategy Overview

MediVora AI employs a multi-tiered backup architecture:

1. **Logical Encrypted Snapshots:** Pure-Python `asyncpg` utility creates AES-256-GCM encrypted `.bak.enc` archives paired with cryptographic `.manifest.json` manifests.
2. **PostgreSQL Write-Ahead Logging (WAL):** Continuous archiving enabling Point-In-Time Recovery (PITR).
3. **AWS S3 Versioned Storage:** Automated lifecycle transitioning backups to `GLACIER` after 30 days and expiring at 90 days.
4. **Tenant Isolation Enforcement:** Every backup run validates that Row-Level Security (`relrowsecurity`) and `FORCE ROW LEVEL SECURITY` are active before emitting the archive.

---

## 2. Backup Execution Procedures

### Automated Scheduled Backup (Cron / Systemd / EventBridge)
The backup script runs hourly in production or nightly in standard environments:

```bash
# Production scheduled execution
python infrastructure/scripts/backup_prod_db.py \
  --db-url "$MIGRATION_DATABASE_URL" \
  --output-dir infrastructure/backups \
  --retention-days 30
```

### Manual On-Demand Backup (Before Major Migrations or Deployments)

```bash
# 1. Export encryption key
export BACKUP_ENCRYPTION_KEY="<production-backup-secret-key>"

# 2. Trigger backup
python infrastructure/scripts/backup_prod_db.py \
  --db-url "postgresql://medivora:medivora_secure_pass@localhost:5433/medivora_e2e_db" \
  --output-dir infrastructure/backups
```

### Emitted Manifest Format (`.manifest.json`):

```json
{
  "backup_id": "741de7727eb0",
  "timestamp": "2026-11-26T19:20:38.123456+00:00",
  "database_name": "medivora_e2e_db",
  "alembic_revision": "d4e5f6a7b8c9",
  "tables_backed_up": [ ... ],
  "total_tables": 72,
  "total_rows": 1842,
  "raw_size_bytes": 108027,
  "encrypted_size_bytes": 108044,
  "raw_sha256": "9bacc3c53e6fa105bce65ee052d0a1eef5dfcd69798e898e0d347656242bfff9",
  "encrypted_sha256": "6d147829d7a03833b819378a6149dbbec55038aa11881168cd5c0869cba4d555",
  "encryption_algorithm": "AES-256-GCM",
  "rls_safeguards_verified": true,
  "rls_tables_checked": [ ... ],
  "archive_file": "medivora_backup_20261126T192038Z_741de7727eb0.bak.enc"
}
```

---

## 3. Restore & Verification Procedures

### Target Database Protection (Fail-Closed Guard)
`restore_prod_db.py` enforces safety guards:
- **Refuses** to restore into active production databases (`medivora_db`, `medivora_prod`) without the explicit flag `--force-restore-target`.
- **Refuses** to restore if `encrypted_sha256` or `raw_sha256` fails tamper verification.

### Restoring into a Clean or Standby Database:

```bash
# 1. Ensure target schema is created
alembic -c backend/alembic.ini upgrade head

# 2. Restore data and verify post-restore health
python infrastructure/scripts/restore_prod_db.py \
  --backup-file infrastructure/backups/medivora_backup_20261126T192038Z_741de7727eb0.bak.enc \
  --target-db-url "postgresql://medivora:medivora_secure_pass@localhost:5433/medivora_dr_drill_db" \
  --force-restore-target
```

### Post-Restore Automatic Verifications:
1. `alembic current` matches the manifest revision.
2. Table counts on all 72 tables match or exceed manifest counts.
3. All 16 RLS-protected tables are verified to enforce `relrowsecurity = true` and `FORCE ROW LEVEL SECURITY`.
4. Sequence current values are restored and synchronized.

---

## 4. Retention Policy & Pruning

- **Local Storage:** `backup_prod_db.py` automatically prunes archives older than `--retention-days` (default: 30 days).
- **Cloud Storage (AWS S3):**
  - Days 0-30: S3 Standard with KMS encryption (`aws:kms`).
  - Days 31-90: S3 Glacier Flexible Retrieval.
  - Day 91+: Automatic expiration.
  - Multipart upload abort after 7 days.
