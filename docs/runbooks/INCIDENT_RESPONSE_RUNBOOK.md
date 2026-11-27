# MediVora AI — Incident Response Runbook

**Version:** 2.0.0 (Phase 6G)  
**Classification:** Operational Runbook / Security Operations & SRE  
**Compliance Standards:** HIPAA Breach Notification Rule 45 CFR §§ 164.400-414, ISO 27035  
**Operating Mode:** `SYNTHETIC_WORKFLOW_VALIDATION_ONLY`  

---

## 1. Incident Classification & Severity Matrix

| Severity | Definition | Target Response | Paging & Escalation |
|---|---|---|---|
| **SEV-1 (Critical)** | Active security breach, suspected cross-tenant data access, audit chain tampering, complete service outage, or cryptographic key exposure. | **< 15 minutes** | Immediate page to Lead DevSecOps, SRE On-Call, CISO, and Medical Director. |
| **SEV-2 (High)** | API error rate > 1%, API p95 latency > 300ms, database pool exhaustion, MLOps model drift alert (PSI > 0.25), or HL7/FHIR DLQ accumulation > 50 messages. | **< 30 minutes** | Page to Primary SRE and On-Call Backend Engineer. |
| **SEV-3 (Medium)** | Individual container restart, elevated warning log rate, non-critical scheduled job failure, or minor UI degradation. | **< 2 hours** | Slack/Teams alert to Engineering Team. |
| **SEV-4 (Low)** | Non-blocking telemetry anomaly, documentation issue, or minor lint/formatting deviation. | **Next Business Day** | JIRA/Linear ticket created. |

---

## 2. CloudWatch & Prometheus Alarm Playbooks

### Alarm: `alb_5xx_error_rate` (API 5xx Rate > 1%)
1. **Diagnosis:** Check `/metrics` endpoint and Grafana `System Overview` dashboard (`medivora-system-overview`).
2. **Container Health:** Inspect ECS task logs or `docker compose logs --tail=100 backend`.
3. **Database Connectivity:** Verify PostgreSQL pool metrics (`medivora_db_pool_in_use` vs `medivora_db_pool_size`).
4. **Immediate Action:** If backend is hung, restart unhealthy task instances; if database connection pool is saturated, scale worker/pool capacity.

### Alarm: `alb_high_latency_p95` (Target Response Time > 300ms)
1. **Diagnosis:** Check OpenTelemetry trace waterfall via `X-Correlation-ID` or `traceparent` headers.
2. **Bottlenecks:** Identify whether latency originates in ML inference (`medivora_inference_duration_seconds`), database queries, or external interoperability endpoints.
3. **Mitigation:** Enable Redis caching fallback or scale read replicas.

### Alarm: `ecs_cpu` / `ecs_memory` (> 80% Utilization)
1. **Diagnosis:** Inspect active process threads and ML model memory residency.
2. **Auto-scaling:** Verify AWS ECS Application Auto Scaling triggers additional task instances.
3. **Leak Investigation:** Check memory heap profiles and garbage collection telemetry.

### Alarm: `interop_dlq_backlog` (HL7/FHIR Dead-Letter Queue > 20)
1. **Diagnosis:** Inspect Grafana `Healthcare Interoperability` dashboard (`medivora-interoperability`).
2. **Payload Triage:** Query `interoperability_message_events` where `status = 'DLQ'`.
3. **Resolution:** Validate synthetic schema mismatch, correct mapping rule in `terminology_mapping_records`, and trigger replay.

---

## 3. Security Containment & Breach Playbook

| Trigger Event | Immediate Action | Verification Command / Endpoint |
|---|---|---|
| **Compromised User Session / Replay Alert** | Call `POST /api/v1/auth/logout-all` (or set `users.session_revoked_after = now()`); inspect `audit_logs` for `REFRESH_TOKEN_REUSE_DETECTED`. | `GET /api/v1/security/audit-chain/verify` |
| **Audit Chain Tampering (`valid=false`)** | Freeze `medivora_app` write access; trigger emergency logical snapshot; preserve PostgreSQL WAL and container logs; escalate to Privacy Officer. | `GET /api/v1/security/audit-chain/verify` |
| **Inappropriate Break-Glass Access** | Flag grant via `POST /api/v1/security/break-glass/{grant_id}/review` (`FLAGGED_VIOLATION`); revoke actor sessions; notify Clinical Lead. | `GET /api/v1/security/break-glass/reviews` |
| **Suspected Backup Tampering** | Reject backup immediately; fail closed on `encrypted_sha256` or `raw_sha256` mismatch; trigger clean-room DR restore drill. | `python infrastructure/scripts/restore_prod_db.py` |
| **PHI/PII Leak in Logs** | Confirm `PhiPiiRedactionFilter` is active; verify regex masks MRN, SSN, and ABHA numbers; invalidate leaked logs from centralized log forwarder. | `pytest tests_phase6g/test_phase6g_observability_and_redaction.py` |

---

## 4. Post-Mortem Incident Template

Following every SEV-1 or SEV-2 incident, a formal blameless post-mortem must be published within 48 hours:

```markdown
# Incident Post-Mortem: [INCIDENT-ID] - [Brief Title]

**Date:** YYYY-MM-DD  
**Severity:** SEV-1 / SEV-2  
**Incident Commander:** [Name / Role]  
**Duration:** [Start Time UTC] to [Resolution Time UTC] ([Duration in Minutes])  

## 1. Executive Summary
Brief non-technical description of what occurred, user impact, and resolution.

## 2. Timeline (UTC)
- **HH:MM** - Anomaly detected by CloudWatch alarm [Alarm Name].
- **HH:MM** - On-call engineer paged and acknowledged incident.
- **HH:MM** - Containment action initiated.
- **HH:MM** - Service restored and healthy status verified.

## 3. Root Cause Analysis (5 Whys)
1. Why did the issue occur? ...
2. Why was that not prevented? ...
3. Why did existing tests not catch it? ...
4. Why did monitoring not trigger earlier? ...
5. Root systemic cause: ...

## 4. Corrective & Preventative Actions
| Action Item | Owner | Target Date | Tracking Ticket |
|---|---|---|---|
| Add regression test for failure mode | Backend Lead | YYYY-MM-DD | MED-XXXX |
| Update CloudWatch threshold | DevOps Lead | YYYY-MM-DD | MED-YYYY |
```
