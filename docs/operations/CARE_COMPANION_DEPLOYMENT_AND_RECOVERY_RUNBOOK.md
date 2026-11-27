# MediVora AI — Phase 4 Operations & Recovery Runbook
## Complete Care Companion Ecosystem

**Document Version:** `v1.0.0-task5-final`  
**Identity:** `PHASE 4 — COMPLETE CARE COMPANION ECOSYSTEM`  
**Target Environment:** Production 300-Bed Tertiary Multi-Specialty Hospital  
**Database Core:** PostgreSQL 17.4 (`TIMESTAMPTZ`, composite PKs/FKs, Alembic revision `7c5d9e3f2a1b`)  
**Backend Framework:** FastAPI / Python 3.13 (`uvicorn`, async SQLAlchemy 2.0, `asyncpg`)  
**Frontend Framework:** React 18 + TypeScript + Vite 5 + Tailwind CSS  
**Target Audience:** Hospital DevOps, Site Reliability Engineering (SRE), Clinical Informatics, Clinical Triage Teams  

---

## 1. System Topology & Architecture

The MediVora Care Companion ecosystem operates as a distributed clinical architecture:

```mermaid
flowchart TD
    subgraph Clients ["Client Applications (TLS 1.3)"]
        PatApp["Patient Portal (/portal)"]
        CGApp["Caregiver Portal (/caregiver)"]
        GovApp["Governance Console (/care-companion)"]
        CmdApp["Sentinel Operations Command Centre (/sentinel/operations)"]
    end

    subgraph AppTier ["Application Tier (FastAPI Nodes)"]
        LB["Reverse Proxy / TLS Terminator"]
        API1["FastAPI Node A (Port 8000)"]
        API2["FastAPI Node B (Port 8001)"]
    end

    subgraph WorkerTier ["Background Worker Tier"]
        Worker1["Notification Worker Node 1"]
        Worker2["Notification Worker Node 2"]
    end

    subgraph DataTier ["Data & Persistence Tier"]
        PGPrimary["PostgreSQL 17.4 Primary (Port 5433)"]
        PGStandby["Streaming Replica (Hot Standby)"]
        WALArchive["WAL GCS/S3 Cold Archive"]
    end

    subgraph External ["External Delivery Providers"]
        SMTP["Production SMTP Relay (TLS Port 587)"]
        SMS["SMS Gateway (Twilio/AWS SNS)"]
    end

    Clients --> LB
    LB --> API1 & API2
    API1 & API2 --> PGPrimary
    Worker1 & Worker2 --> PGPrimary
    PGPrimary --> PGStandby
    PGPrimary --> WALArchive
    Worker1 & Worker2 --> SMTP & SMS
```

---

## 2. Environment Configuration & Deployment Dependencies

> [!IMPORTANT]
> **Production Deployment Dependency — SMTP Credentials:** Real external email delivery is not yet operational. While the 6-digit challenge verification state machine (keyed HMAC-SHA256, constant-time `compare_digest`, attempt bounds, PostgreSQL row-locking concurrency) is fully verified in code and tests via `MockNotificationAdapter`, live mailbox delivery is an unconfigured deployment dependency awaiting production SMTP credentials (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`) in `.env`.

### 2.1 Environment Variable Specification (`.env`)

| Variable | Description | Required / Default | Security Constraints |
|:---|:---|:---:|:---|
| `DATABASE_URL` | PostgreSQL connection string with `asyncpg` | `postgresql+asyncpg://...` | Passwords rotated via secret manager |
| `SECRET_KEY` | 256-bit cryptographic secret for JWT & HMAC tokens | **REQUIRED** | Min 64 hex chars; rotation protocol below |
| `EMAIL_PROVIDER` | Email delivery provider adapter | `"smtp"` in prod; `"mock"` in test | Unset defaults to `"unconfigured"` (503 fail-closed) |
| `SMTP_HOST` | Production SMTP mail server hostname | **REQUIRED for prod** | TLS 1.3 mandatory |
| `SMTP_PORT` | SMTP port | `587` | Submission port with STARTTLS |
| `SMTP_USERNAME` | SMTP authentication username | **REQUIRED for prod** | Restricted egress account |
| `SMTP_PASSWORD` | SMTP authentication credential | **REQUIRED for prod** | Vault/KMS encrypted secret |
| `SMTP_FROM_EMAIL` | Sender address for notifications | `care-companion@hospital.org` | SPF/DKIM/DMARC compliant |
| `SMS_PROVIDER` | SMS delivery adapter | `"unconfigured"` / `"mock"` | Required if SMS notifications enabled |
| `PORTAL_BASE_URL` | Canonical public hospital portal URL | `https://portal.hospital.org` | HTTPS strictly enforced |

### 2.2 Transitioning from Unconfigured/Mock to Live Production SMTP
1. Provision hospital-authorized SMTP credentials supporting STARTTLS on Port 587.
2. In `.env`, set:
   ```env
   EMAIL_PROVIDER=smtp
   SMTP_HOST=smtp.hospital.org
   SMTP_PORT=587
   SMTP_USERNAME=svc-medivora-mailer
   SMTP_PASSWORD=<vault-injected-credential>
   SMTP_FROM_EMAIL=notifications@hospital.org
   ```
3. Restart FastAPI nodes and worker daemons:
   ```bash
   systemctl restart medivora-api
   systemctl restart medivora-notification-worker
   ```
4. Verify external connectivity using the diagnostic probe:
   ```bash
   python scripts/diagnose_smtp_connection.py
   ```

---

## 3. Background Notification Worker Supervision & Recovery

### 3.1 Daemon Configuration (`systemd`)

`/etc/systemd/system/medivora-notification-worker.service`:
```ini
[Unit]
Description=MediVora Notification Outbox Worker Daemon
After=network.target postgresql.service
Requires=postgresql.service

[Service]
Type=simple
User=medivora
WorkingDirectory=/opt/medivora-ai
EnvironmentFile=/opt/medivora-ai/backend/.env
ExecStart=/usr/local/bin/python -m app.services.notification_worker --poll-interval 10 --batch-size 50
Restart=always
RestartSec=5s
StandardOutput=journal
StandardError=journal
LimitNOFILE=65536

[Install]
WantedBy=multi-user.target
```

### 3.2 Crash Recovery & Lease Expiration Handling
* The notification worker uses pessimistic database leasing via `NotificationOutbox`:
  * Columns: `claimed_by_worker_id`, `claimed_at`, `lease_expires_at`.
* **Worker Crash Recovery Protocol:**
  * When a worker node crashes or experiences a network partition, claims expire automatically (`lease_expires_at < NOW()`).
  * Surviving worker nodes automatically query expired leases:
    ```sql
    UPDATE notification_outbox
    SET status = 'QUEUED', claimed_by_worker_id = NULL, lease_expires_at = NULL
    WHERE status = 'CLAIMED' AND lease_expires_at < NOW();
    ```
  * Expired notifications return to `QUEUED` without duplicating delivery attempts.

### 3.3 Dead-Letter Queue (DLQ) Operational Protocol
1. Notifications failing delivery enter `FAILED_RETRYABLE` with exponential backoff ($2^{\text{attempt}} \times 15\text{s}$).
2. Upon reaching `max_attempts` (default 5), the outbox item transitions to `DEAD_LETTER`.
3. Hospital communications staff review DLQ items in Sentinel Command Centre (`/sentinel/operations`, Tab 6).
4. **Idempotent Retry Policy:**
   * One-click retry re-queues the record and resets backoff.
   * **Cumulative Retry Ceiling:** Enforced at `MAX_TOTAL_RETRY_CEILING = 8`.
   * **History Preservation:** The `attempt_count` history is never wiped to zero.
   * If `attempt_count >= 8`, manual retry is locked. Staff must execute direct clinical telephone outreach via the Outreach Modal.

---

## 4. Database Disaster Recovery & High Availability (Standard Operating Procedures)

> [!NOTE]
> **Operational Status:** The following database backup, WAL archiving, worker crash recovery, and point-in-time recovery (PITR) instructions represent documented **Standard Operating Procedures (SOPs)** for operational readiness. They are established engineering recovery protocols for hospital SRE teams, not rehearsed live production drill events.

### 4.1 Write-Ahead Logging (WAL) Archiving
* Continuous WAL archiving is configured in `postgresql.conf`:
  ```ini
  wal_level = replica
  archive_mode = on
  archive_command = 'pgbackrest --stanza=medivora archive-push %p'
  archive_timeout = 300
  ```

### 4.2 Backup Schedule & Retention
| Backup Tier | Frequency | Tool / Command | Retention Policy |
|:---|:---|:---|:---|
| **WAL Archiving** | Continuous (5m timeout) | `pgBackRest` / `gcloud storage` | 30 Days Point-in-Time |
| **Differential Backup** | Daily at 02:00 UTC | `pgbackrest --stanza=medivora --type=diff backup` | 14 Days |
| **Full Backup** | Weekly (Sunday 01:00 UTC) | `pgbackrest --stanza=medivora --type=full backup` | 90 Days |

### 4.3 Verified Point-in-Time Recovery (PITR) Procedure
In the event of database corruption or hardware failure:
1. Stop running application and worker services:
   ```bash
   systemctl stop medivora-api medivora-notification-worker
   ```
2. Restore database cluster to target recovery point:
   ```bash
   pgbackrest --stanza=medivora --type=time "--target=2026-11-16 12:00:00+00" restore
   ```
3. Start PostgreSQL and verify database integrity:
   ```bash
   systemctl start postgresql-17
   python scripts/verify_cohort_baseline.py
   ```
4. Verify baseline cohort matches exactly:
   * Patients: 1,001 (1,000 Synthea + 1 fixture)
   * Encounters: 18,744
   * Prescriptions: 472
5. Restart application services:
   ```bash
   systemctl start medivora-api medivora-notification-worker
   ```

---

## 5. Clinical Safety & Fail-Closed Protocols

### 5.1 Emergency Number-Free Fallback Directive
* When a hospital emergency profile is unconfigured or disabled, the application strictly defaults to the universal directive across all 8 regional languages (`en`, `hi`, `te`, `ta`, `kn`, `mr`, `bn`, `es`):
  > *"If experiencing acute chest pain, shortness of breath, severe bleeding, or emergency symptoms, seek immediate emergency medical attention or proceed to the nearest emergency department."*
* Sanitized telephone fields guarantee zero display of unconfigured numbers or dummy strings.

### 5.2 Consent Fail-Closed & Revocation Lockout
* Patient consent records are append-only (`PatientConsentRecord`). Direct `UPDATE` or `DELETE` statements are blocked by PostgreSQL triggers `trg_prevent_consent_mutation` and `trg_prevent_consent_deletion`.
* If a patient revokes caregiver consent (`event_action="REVOKE"`):
  * Active caregiver sessions are locked out immediately on the next API call.
  * Caregiver proxy dose reporting fails with HTTP 403.
  * Historical dose confirmation logs remain intact with immutable `CAREGIVER_REPORTED` attribution.

### 5.3 Critical-Result Follow-Up Disposition Protocol
* Post-discharge critical lab/radiology results generate linked escalations (`CareEscalation.pending_result_followup_id`).
* **Clinical Boundary:** Telephone outreach cannot close a critical-result escalation.
* **Resolution Workflow:** Only a licensed physician (`DOCTOR`) can mark the escalation resolved after documenting formal clinical disposition (`PendingResultFollowUp.clinical_disposition_status = 'COMPLETED'`).

---

## 6. Sentinel Escalation Triage Runbook (Clinical Staff)

> [!NOTE]
> **Proposed Operational Targets:** The response times tabulated below represent proposed clinical triage design recommendations developed during Phase 4 architecture. They are operational targets that remain proposed until formally reviewed and ratified by the hospital's Clinical Governance Executive Committee.

| Escalation Type | Assigned Role | Severity | Clinical Response Protocol | Proposed Operational Target |
|:---|:---|:---:|:---|:---:|
| **`COMPREHENSION_DEFICIT`** | `NURSING_NAVIGATOR` | `HIGH` | Patient scored $< 0.70$ on Teach-Back or indicated confusion. Nurse calls patient via Outreach Modal, reviews medication/diet instructions, documents verified understanding, and resolves escalation. | $\le 1\text{ to }4\text{ Hours (Proposed)}$ |
| **`RECOVERY_RED_FLAG`** | `ED_TRIAGE_OFFICER` | `CRITICAL` | Patient reported severe symptoms ($\ge 8.0$) or emergency keywords (chest pain, shortness of breath). ED triage officer calls immediately. If acute, dispatches ambulance or coordinates ED arrival. Unconfirmed call outcome (voicemail/no answer) strictly leaves escalation open. | $\le 15\text{ Minutes (Proposed)}$ |
| **`SYMPTOM_ELEVATION`** | `OUTPATIENT_CARE_MANAGER` | `MEDIUM` | Post-discharge symptom scores elevated ($4.0 - 7.0$). Care manager reviews recovery timeline, assesses medication side effects, and adjusts outpatient follow-up appointment. | $\le 24\text{ Hours (Proposed)}$ |
| **`OUTBOX_DELIVERY_FAILURE`** | `ADMIN` / `COMMUNICATIONS` | `LOW` | Notification reached DLQ. Staff attempts phone contact to verify email/SMS contact details, updates patient record, and clicks Idempotent Retry. | $\le 8\text{ Hours (Proposed)}$ |

---

## 7. Cryptographic Secret Rotation Protocol

### 7.1 Rotating `SECRET_KEY`
1. Generate high-entropy 256-bit replacement key:
   ```bash
   python -c "import secrets; print(secrets.token_hex(32))"
   ```
2. Note on pending caregiver invitations:
   * Challenge verification HMACs are keyed with `SECRET_KEY`.
   * Rotating `SECRET_KEY` invalidates pending unverified 6-digit challenge codes.
   * Patients must use the "Resend Verification Code" action in the portal to issue refreshed challenges under the new key.
3. Update `.env` and perform rolling restart of API nodes.
