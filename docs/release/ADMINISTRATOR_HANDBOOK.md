# MediVora AI — Administrator Handbook (`v1.6.0-rc.1`)

**Release Candidate:** `v1.6.0-rc.1`  
**Operating Boundary:** `SYNTHETIC_WORKFLOW_VALIDATION_ONLY` / `ABDM_MODE="SYNTHETIC_READINESS_ONLY"`

---

## 1. Role-Based Access Control (RBAC) & Governance
- **Application Roles:** `clinical_lead`, `clinician`, `viewer`, and administrative roles enforced at API and service layers.
- **Model Governance:** Only authorized `clinical_lead` actors may promote ML models; unauthorized promotion attempts (`clinician`, `viewer`) are rejected (verified in `tests_phase6h/test_phase6h_concurrency_safety.py`).
- **Database Roles:** PostgreSQL separates `medivora_app` (runtime), `medivora_deployer` (migrations), and specialized governance roles (`medivora_auth_guardian`, `medivora_evidence_verifier`, `medivora_evidence_superseder`, `medivora_model_approver`, `medivora_ground_truth_cascader`).

## 2. Tenant Isolation & Row-Level Security (RLS)
- PostgreSQL RLS policies (`a1b2c3d4e5f6`, `d4e5f6a7b8c9`) enforce tenant boundaries at the database layer.
- Concurrent tenant isolation is verified in `tests_phase6h` across 40 concurrent queries.

## 3. Configuration Management
- All runtime environment variables are documented in [ENVIRONMENT_CONFIG_REFERENCE.md](file:///C:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/docs/deployment/ENVIRONMENT_CONFIG_REFERENCE.md).
