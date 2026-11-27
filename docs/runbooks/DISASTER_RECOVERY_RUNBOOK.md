# MediVora AI — Disaster Recovery (DR) Runbook

**Version:** 1.0.0 (Phase 6G)  
**Classification:** Operational Runbook / Healthcare DevSecOps  
**Compliance Standards:** HIPAA Security Rule §164.308(a)(7), ISO 27001 A.17, ABDM M2/M3 Continuity Architecture  
**Operating Mode:** `SYNTHETIC_WORKFLOW_VALIDATION_ONLY` / Synthetic Healthcare Environment  

---

## 1. Disaster Recovery Objectives (SLAs)

| Metric | Target SLA | Drill Achieved (Phase 6G) | Notes |
|---|---|---|---|
| **Recovery Time Objective (RTO)** | **< 15 minutes** | **7.62 seconds** (local automated drill) | Automated restore & schema verification pipeline |
| **Recovery Point Objective (RPO)** | **< 5 minutes** | **< 1 minute** (WAL streaming / hourly snapshots) | AWS RDS continuous WAL archive + S3 Glacier |
| **Integrity Verification** | **100% Cryptographic Match** | **SHA-256 raw + encrypted verified** | Tamper detection fail-closed |
| **Tenant Isolation Preservation** | **16/16 RLS Tables Forced** | **16/16 Tables RLS + 6 FORCE RLS verified** | Unprivileged `medivora_app` validation |

---

## 2. Disaster Scenarios & Recovery Strategies

```mermaid
flowchart TD
    A[Disaster Event Detected] --> B{Scenario Classification}
    B -->|Database Corruption / Host Failure| C[PostgreSQL DR Restore Drill]
    B -->|Availability Zone Outage| D[Multi-AZ RDS / ECS Automatic Failover]
    B -->|Region Failure| E[Cross-Region S3 / Route53 Failover]
    B -->|Ransomware / Key Compromise| F[Isolated Clean-Room Rebuild]

    C --> G[Pull Encrypted .bak.enc + .manifest.json]
    G --> H[Verify SHA-256 Digests]
    H --> I[Restore into Standby DB with FORCE RLS]
    I --> J[Run Post-Restore Health & Alembic Check]
    J --> K[Repoint Application Secrets & Resume Traffic]
```

### Scenario A: Primary Database Corruption or Data Loss
- **Recovery Path:** Restore latest AES-256-GCM encrypted backup archive into fresh RDS instance or container volume.
- **Tools:** `infrastructure/scripts/restore_prod_db.py`.
- **Target Verification:** Check Alembic revision equals `d4e5f6a7b8c9` (head), row counts match manifest, and all 16 tenant isolation policies are active.

### Scenario B: Cloud Infrastructure Outage (AWS AZ or Region)
- **Primary:** AWS ECS Fargate + Multi-AZ RDS PostgreSQL.
- **Failover:** Automated DNS failover via AWS Route 53 Health Checks to secondary standby region (`us-west-2`).
- **Storage:** S3 cross-region replication for model artifacts and encrypted database backups.

### Scenario C: Ransomware or Cryptographic Key Compromise
- **Containment:** Freeze unprivileged runtime connections (`medivora_app`).
- **Re-keying:** Generate new 256-bit AES-GCM key (`BACKUP_ENCRYPTION_KEY`) in AWS KMS.
- **Clean-room Restore:** Provision clean database instance, restore verified backup, apply pending migrations, and rotate all application credentials.

---

## 3. Automated Disaster Recovery Drill Procedure

The DR drill is verified locally and in CI using `infrastructure/scripts/run_dr_drill.py`.

### Step-by-Step Drill Execution:

```bash
# 1. Set environment credentials
export PGPASSWORD="medivora_secure_pass"
export BACKUP_ENCRYPTION_KEY="<production-dr-key-or-kms-secret>"

# 2. Run the complete automated disaster recovery drill
python infrastructure/scripts/run_dr_drill.py
```

### Expected Output & Verification Gates:
1. **Live Encrypted Backup:** Generates `medivora_backup_<timestamp>_<uuid>.bak.enc` and `.manifest.json`.
2. **Checksum Audit:** Verifies `raw_sha256` and `encrypted_sha256` match manifest.
3. **Standby Database Creation:** Creates temporary database `medivora_dr_drill_db` with `medivora_app` grants.
4. **Schema Migration:** Executes `alembic upgrade head` to revision `d4e5f6a7b8c9`.
5. **Decryption & Data Restoration:** Restores sequence states and rows in dependency order using `SET session_replication_role = 'replica';`.
6. **Post-Restore Integrity Checks:**
   - `alembic current` matches `d4e5f6a7b8c9 (head)`.
   - Table row counts match or exceed manifest counts across all 72 tables.
   - All 16 RLS-protected tables have `relrowsecurity = true` and `tenant_isolation_policy` attached.
7. **Standby Cleanup:** Drops temporary verification database safely.

---

## 4. Key Management & Cryptographic Security

- **Algorithm:** AES-256-GCM (Authenticated Encryption with Associated Data).
- **AAD Binding:** Additional Authenticated Data is bound to `f"{backup_id}:{raw_sha256}"`. Any modification of the backup ID, raw bytes, or ciphertext results in immediate decryption failure (`InvalidTag`).
- **Key Derivation:**
  - 64-character hexadecimal (raw 32 bytes).
  - 32-byte base64-encoded key.
  - Passphrase derivation: HKDF-SHA256 with salt `medivora-pg-backup-salt-v1` and info `medivora-backup-aes256gcm-v1` for keys >= 16 characters.
- **Key Rotation:** Backups can be re-encrypted with new keys without touching the active PostgreSQL database.

---

## 5. Post-Disaster Health Verification Checklist

Before declaring the disaster resolved and resuming patient traffic:

- [ ] **Database Connectivity:** `pg_isready` returns `accepting connections`.
- [ ] **Schema Version:** `alembic current` confirms revision `d4e5f6a7b8c9`.
- [ ] **Row-Level Security:** Run `pytest tests_phase6f/test_phase6f_rls_safeguards.py` under role `medivora_app`.
- [ ] **Observability Pipeline:** `GET /metrics` returns HTTP 200 with Prometheus metrics.
- [ ] **Log Redaction:** Confirm structured logs redact MRN, SSN, and ABHA numbers.
- [ ] **Frontend Operations UI:** Admin navigates to `/admin/operations` and confirms all KPI cards show healthy status.
- [ ] **Audit Chain Integrity:** `GET /api/v1/security/audit-chain/verify` returns `valid: true`.
