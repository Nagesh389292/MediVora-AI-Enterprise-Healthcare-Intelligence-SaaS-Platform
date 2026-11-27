# MediVora AI — Project Overview

**Release:** `v1.7.0-local.1` (Phase 7 Multi-Tenant SaaS Baseline)  
**Validation Scope:** `SYNTHETIC_WORKFLOW_VALIDATION_ONLY` · `ABDM_MODE="SYNTHETIC_READINESS_ONLY"` · `₹0` AWS Spend

---

## 1. Executive Summary

MediVora AI is an end-to-end **Clinical Decision Support Platform (CDSP)**, **Hospital Operations Command Center**, and **Multi-Tenant Healthcare SaaS** system. Built as a modular monolith in Python (FastAPI + SQLAlchemy 2.0 Async) and React 18 (TypeScript + Vite), it demonstrates how clinical EHR workflows, point-in-time machine learning risk prediction, healthcare interoperability (FHIR R4 / HL7 v2), and multi-tenant SaaS monetization can coexist inside strict database-level and application-level safety boundaries.

Rather than stopping at prototype notebooks or CRUD screens, the platform was engineered through seven structured delivery phases with production-hardened non-root containers, PostgreSQL Row-Level Security (RLS), cryptographic audit trails, automated browser and API regression suites, SBOM generation, and local one-command deployment (`medivora-local.ps1`).

---

## 2. The Problem Space

Modern hospital software typically suffers from four disconnected silos:

1. **Reactive Clinical Workflows:** EHR screens display historical vitals and labs, but clinicians lack point-in-time readmission or deterioration risk context with transparent feature explanations—or worse, encounter uncalibrated "black box" scores without abstention guardrails.
2. **Unsafe Patient & Caregiver Handoffs:** Discharge instructions and translations are often sent without structured clinical approval workflows or revocable, permission-ranked caregiver consent.
3. **Brittle Interoperability:** External HL7 v2 feeds and FHIR APIs frequently duplicate patient databases instead of projecting cleanly over authoritative clinical records with idempotency and dead-letter replay.
4. **Bolted-On SaaS Controls:** Multi-tenant SaaS billing and feature gating can accidentally lock out clinical safety checks if entitlements are not explicitly partitioned between commercial features and safety-critical workflows.

---

## 3. How MediVora AI Solves Each Pillar

### Pillar A — Clinical EHR & Care Companion Ecosystem (Phases 1–4)
- **Clinical Workspace:** Manages patients, encounters, vital signs, lab orders/results, allergies, prescriptions, and medication catalog checks.
- **Sentinel Operations Command Centre:** Tracks 300-bed ward census, capacity bottlenecks, and care-gap surveillance alerts.
- **Patient & Caregiver Ecosystem:** Provides a dedicated Patient Care Portal, Caregiver Workspace (`APPOINTMENTS_ONLY`, `VIEW_TIMELINE`, `FULL_CARE_DELEGATE`), live Patient Journey, and a Care Companion Governance Console for clinical approvals, translation governance, and emergency profiles.

### Pillar B — Governed Predictive Intelligence & MLOps (Phases 5 & 6D)
- **Two Predictive Endpoints:** 30-day Unplanned Readmission (`medivora_readmission_30d`) and 30-day Severe Deterioration (`medivora_deterioration_30d`), trained on a synthetic Synthea cohort (`283` patients, `1,841` inpatient discharges) with `0` patient overlap across splits and `0` lookahead leakage violations.
- **Shared Feature Contract (`feat-v1.0.0`):** A 16-feature catalog shared between offline training and online SQLAlchemy extraction, encrypted at rest via AES-256-GCM 6-key JSONB envelopes.
- **Non-Autonomy & Abstention:** Models never issue autonomous orders or discharges (`autonomous_actions_executed = 0`). Sparse inputs (`< 0.50` completeness) trigger clean abstention (`INSUFFICIENT_DATA`).
- **Production MLOps:** HMAC-SHA256 signed manifests, bounded LRU model cache, isolated `SHADOW` dual-scoring (zero clinical alert emission), and automated 35-day outcome maturation drift and Wilson-CI subgroup fairness monitoring.

### Pillar C — Healthcare Interoperability Control Plane (Phase 6E)
- **FHIR R4 Facade:** Projects `15` FHIR R4 resource types directly from PostgreSQL ORM tables with `ETag`/`If-Match` optimistic locking and transactional Bundles.
- **HL7 v2 ER7 Ingestion:** Parses `ADT^A01/A02/A03/A04/A08` and `ORU^R01` with MSH-10 idempotency and `DEAD_LETTER` replay.
- **SMART on FHIR & Terminology:** Dual internal/OIDC JWT validation, consent-gated external reads, and curated LOINC / SNOMED CT / ICD-10 crosswalks (`ABDM_MODE="SYNTHETIC_READINESS_ONLY"`).

### Pillar D — Multi-Tenant SaaS & Security Hardening (Phases 6C, 6F–6H & 7)
- **Defense-in-Depth Isolation:** PostgreSQL RLS via transaction-local `app.current_organization_id` across clinical, interoperability, telemetry, and 9 tenant-scoped Phase 7 SaaS tables, backed by `medivora_app` (`NOBYPASSRLS`) and `SECURITY DEFINER` governance schemas.
- **Commercial vs. Safety Partitioning:** Commercial entitlements fail closed when subscriptions expire or cancel, while `SAFETY_CRITICAL_FEATURES` (`ALLERGY_CHECK`, `PRESCRIPTION_SAFETY`, `CONSENT_GATE`, `EMERGENCY_ACCESS`) **always fail open**.
- **Mock Billing & Dual-Approval Offboarding:** Provider-agnostic billing (`MockBillingProvider` + `StripeSandboxAdapter` rejecting `sk_live_*`), integer minor currency units, HMAC webhook deduplication, and dual-admin offboarding with `legal_hold` protection.

---

## 4. Verified Engineering Scorecard (`v1.7.0-local.1`)

| Metric | Verified Result |
|---|---|
| **Backend Automated Tests** | `297 / 297` passed (`144` Batch 1 + `153` Batch 2) |
| **Backend Statement Coverage** | `91.58%` (`12,407 / 13,547` statements, `concurrency = ["greenlet", "thread"]`) |
| **Playwright E2E Tests** | `50 / 50` passed (`46` core + `4` Phase 7 SaaS specs) |
| **Frontend Lint & Build** | `0` ESLint errors/warnings (`--max-warnings=0`); Vite build (`2,018` modules in `8.56s`) |
| **Container Scans (Trivy)** | `0` CRITICAL across all 3 images; Frontend `0` HIGH (Alpine `3.23.4`); Backend/Worker `0` Python CVEs (`53` Debian 13.8 OS HIGH with no upstream fix) |
| **Static & Secret Scans** | Bandit `0` HIGH/MED, Semgrep `0` findings (`287` rules), Gitleaks `0` leaks, `pip-audit` `0`, `npm audit` `0` |

---

## 5. Honest Scope & Non-Claims

MediVora AI `v1.7.0-local.1` is an **engineering portfolio and local demonstration release**:
- Uses **synthetic Synthea and seeded demo data only** (`SYNTHETIC_WORKFLOW_VALIDATION_ONLY`).
- Operates **100% locally** (`₹0` AWS spend); Terraform IaC and GitHub Actions workflows are defined and validated offline, not provisioned or executed in a live cloud account.
- Makes **no claims** of HIPAA certification, SOC 2 attestation, SaMD regulatory clearance, or live ABDM/hospital production readiness. See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) for the complete register.
