# MediVora AI — Clinical Governance & Limitations (`v1.6.0-rc.1`)

**Release Candidate:** `v1.6.0-rc.1`  
**Operating Boundary:** `SYNTHETIC_WORKFLOW_VALIDATION_ONLY` / `ABDM_MODE="SYNTHETIC_READINESS_ONLY"`

---

## 1. Intended Use & Hard Operating Boundary
- `v1.6.0-rc.1` is an **engineering release candidate** validated solely on synthetic workflows (`SYNTHETIC_WORKFLOW_VALIDATION_ONLY`).
- It is **NOT** authorized for live clinical decision-making, patient diagnosis, or treatment in production healthcare settings.

## 2. Model Governance Controls
- **Role-Gated Promotion:** Model promotion requires `clinical_lead` authorization; unauthorized roles (`clinician`, `viewer`) are rejected.
- **Clinical/Regulatory Authorization (Phase 8):** Formal clinical validation, SaMD/regulatory submissions, and live ABDM production onboarding are deferred to Phase 8.
