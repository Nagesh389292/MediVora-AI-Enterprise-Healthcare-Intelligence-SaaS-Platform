# MediVora AI — Operations Handbook (`v1.6.0-rc.1`)

**Release Candidate:** `v1.6.0-rc.1`  
**Operating Boundary:** `SYNTHETIC_WORKFLOW_VALIDATION_ONLY` / `ABDM_MODE="SYNTHETIC_READINESS_ONLY"`

---

## 1. Observability & Distributed Tracing
- **Structured Logging:** JSON logs include `timestamp`, `level`, `logger`, `service`, `environment`, `correlation_id`, `trace_id`, `span_id`, and `message`.
- **Trace Propagation:** Requests carrying `X-Correlation-ID` and W3C `traceparent` headers propagate `X-Correlation-ID` verbatim and generate a child span under the incoming `trace_id` (verified in [phase6i_pg_verification.json](file:///C:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/docs/deployment/reports/phase6i_pg_verification.json)).

## 2. Health Checks & Dependency Failure Handling
- **Liveness/Readiness:** `GET /health` returns HTTP `200`.
- **PostgreSQL Unavailability:** Unreachable database connections fail gracefully with `TimeoutError` rather than unhandled process crashes.

## 3. Backup, Restore & Queue Recovery
- **RPO / RTO:** Controlled backup/restore drill (`1,000` `clinical_events` rows) achieved `0.0 s` RPO and `3.99 ms` (`0.004 s`) RTO with `100%` row integrity verified.
- **Queue Drain:** `200` synthetic events drained by `10` concurrent workers in `0.313 s` (`638.55 events/s`).
