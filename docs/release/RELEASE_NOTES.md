# MediVora AI — Release Notes (`v1.6.0-rc.1`)

**Release Candidate:** `v1.6.0-rc.1` (Core Engineering Release Candidate)  
**Date:** 2026-11-27  
**Operating Boundary:** `SYNTHETIC_WORKFLOW_VALIDATION_ONLY` / `ABDM_MODE="SYNTHETIC_READINESS_ONLY"`  
**Alembic Migration Head:** `d4e5f6a7b8c9`

---

## 1. Release Scope
`v1.6.0-rc.1` packages the Phase 1–6H engineering capabilities of MediVora AI:
- **Core Healthcare EHR & Clinical Workflows:** Patient demographics, encounters, vitals, labs, medications, and allergy management.
- **Sentinel 300-Bed Hospital Operations:** Real-time bed capacity, surge forecasting, and workforce scenario planning.
- **Care Companion:** Longitudinal patient journey tracking and engagement workflows.
- **Production MLOps & Predictive Intelligence:** Model registry, governance/promotion controls, drift monitoring, and evaluation summaries.
- **Healthcare Interoperability:** FHIR R4 / HL7 v2 / ABDM synthetic readiness adapters.
- **Security, Observability & Reliability:** PostgreSQL Row-Level Security (RLS), `X-Correlation-ID` & W3C `traceparent` distributed tracing, structured JSON logging, and backup/restore RPO/RTO verification.

## 2. Readiness Tier Distinction
| Tier | Status | Notes |
| :--- | :--- | :--- |
| **1. Local Engineering Release Readiness** | **Verified (`v1.6.0-rc.1`)** | Verified against local PostgreSQL 16 (`medivora_e2e_db`), in-process ASGI, and Phase 6H concurrency/reliability suites. |
| **2. Public Cloud Deployment Readiness** | **IaC / Packaging Ready** | Terraform & Docker production configs exist; live AWS provisioning was **not** executed in Phase 6I. |
| **3. Enterprise SaaS Product Readiness** | **Excluded (Phase 7)** | Multi-tenant self-serve onboarding, billing, and commercial SLA automation are deferred to Phase 7. |
| **4. Clinical / Regulatory Authorization** | **Excluded (Phase 8)** | Not cleared for live clinical use; HIPAA/HITRUST/SOC 2/ABDM external certifications are deferred to Phase 8. |

## 3. Known Limitations
- **Live Cloud & External Integrations:** External ABDM sandbox/production gateways and live AWS resources are not provisioned.
- **Authenticated ML Inference Load:** Phase 6H/6I benchmarks exercised `/health` and auth-gated `/api/v1/predictive-intelligence/evaluation-summary` (401); full authenticated ML inference load testing under production GPU/CPU sizing remains a pre-production step.
