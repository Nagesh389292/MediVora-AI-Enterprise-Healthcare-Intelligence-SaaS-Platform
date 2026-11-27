# MediVora AI — Security & Privacy Overview (`v1.6.0-rc.1`)

**Release Candidate:** `v1.6.0-rc.1`  
**Operating Boundary:** `SYNTHETIC_WORKFLOW_VALIDATION_ONLY` / `ABDM_MODE="SYNTHETIC_READINESS_ONLY"`

---

## 1. Data Isolation & Access Controls
- **PostgreSQL Row-Level Security (RLS):** Enforced via migrations `a1b2c3d4e5f6` and `d4e5f6a7b8c9`.
- **Least-Privilege DB Roles:** Runtime (`medivora_app`) is separated from schema deployment (`medivora_deployer`) and governance roles.
- **Authentication & Authorization:** Protected endpoints (e.g., `/api/v1/predictive-intelligence/evaluation-summary`) enforce authentication (returning HTTP `401` when unauthenticated) and role-based governance checks.

## 2. Regulatory & Certification Boundary
- **Not Certified:** `v1.6.0-rc.1` has **not** undergone external HIPAA, HITRUST, SOC 2, or ABDM production certification. Those activities are scoped to **Phase 8**.
- **Synthetic Data Only:** All Phase 6H/6I verification was executed under `SYNTHETIC_WORKFLOW_VALIDATION_ONLY` with synthetic datasets.
