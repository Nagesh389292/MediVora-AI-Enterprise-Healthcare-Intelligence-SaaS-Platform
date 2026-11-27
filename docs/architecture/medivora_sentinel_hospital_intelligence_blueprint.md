# MediVora Sentinel — Hospital Intelligence & Prevention System
## Flagship Engineering Blueprint: 300-Bed Multi-Specialty Hospital Operating & Safety Platform

**Document Version:** 4.0.0  
**Target Hospital Profile:** 300-Bed Tertiary Multi-Specialty Hospital (Emergency, ICUs, Cardiology, Neurology, Orthopedics, General Surgery, Central Lab, Inpatient Pharmacy)  
**Database Core:** PostgreSQL 17.4 (TIMESTAMPTZ, Deterministic Event-Sourced Workflows, Relational Auditability)  
**Product Mandate:** Eliminate preventable patient harm, operational bottlenecks, bed gridlock, and administrative revenue leakage through **Hospital Dependency Intelligence**.

---

## 1. The Core Hospital Problems & Sentinel Prevention Architecture

Modern hospital operations fail not because clinicians lack medical knowledge, but because **care and operational workflows are fragmented across isolated silos**. When step B in a clinical workflow is delayed, hospital leadership only discovers it hours later when downstream operations grind to a halt.

```mermaid
flowchart TD
    subgraph Emergency ["Emergency Department (30 Bays)"]
        ED_Arr["Patient Arrives / Triage"] --> ED_Consult["Emergency Physician Consult"]
        ED_Consult --> ED_Invest["Stat Labs & Diagnostics Ordered"]
        ED_Invest --> ED_AdmDec["Admission Decision Made"]
        ED_AdmDec --> ED_BedReq["Bed Requested (Awaiting Allocation)"]
    end

    subgraph DependencyGridlock ["The Sentinel Dependency Bottleneck"]
        ED_BedReq -.->|"BLOCKED: No Ready Bed"| InpatientBed["Inpatient Bed Allocation"]
        InpatientBed -.->|"BLOCKED: Housekeeping Cleaning"| BedTurnover["Housekeeping Cleaning Bed"]
        BedTurnover -.->|"BLOCKED: Patient Not Vacated"| DischargeExec["Discharge Execution"]
        DischargeExec -.->|"BLOCKED: Pharmacy Meds Pending"| PharmRecon["Pharmacy Medication Reconciliation"]
        PharmRecon -.->|"BLOCKED: Physician Signature"| ClinApproval["Doctor Discharge Approval"]
    end

    subgraph ResolutionEngine ["MediVora Sentinel Active Resolution"]
        ClinApproval --> AutoTask["Auto-Generated Workflow Tasks"]
        AutoTask --> SLA["Configurable SLA & Escalation Timers"]
        SLA --> RootBlocker["Root Blocker Attribution (Department & Role)"]
        RootBlocker --> CommandCentre["Live Hospital Operations Command Centre"]
    end
```

---

## 2. The Seven Specialized Sentinel Engines

| Engine | Primary Responsibility | Critical Hospital KPI Impact |
|:---|:---|:---|
| **1. Patient Safety Surveillance** | Multimodal correlation of longitudinal vitals, serial labs, and nursing records. Computes deterministic NEWS2-aligned Early Deterioration Scores and critical panic lab alerts. | Rapid recognition of decompensating patients; 100% clinician acknowledgement of critical diagnostics within 15 minutes. |
| **2. Hospital Flow & ED Bottlenecks** | Tracks patient operational trajectory from Emergency Arrival $\to$ Triage $\to$ Consult $\to$ Stat Labs $\to$ Admission $\to$ Bed Placement. | Eliminates untracked ED boarding time; surfaces root cause of delays (sample uncollected, bed unavailable). |
| **3. Bed & Capacity Intelligence** | Real-time state machine for 300 hospital beds (`AVAILABLE`, `OCCUPIED`, `DISCHARGED_CLEANING`, `CLEANED_READY`, `RESERVED`, `MAINTENANCE`). | Maximizes bed turnover velocity; cuts median post-discharge cleaning turnaround by 40%. |
| **4. Discharge Readiness Pipeline** | 6-stage coordinated discharge workflow (Doctor Approval $\to$ Med Recon $\to$ Pharmacy Dispense $\to$ Billing Documentation $\to$ Nursing Instructions $\to$ Bed Release). | Eliminates afternoon discharge surges; prevents readmission through "Pending Result After Discharge" tracking. |
| **5. Operating Theatre Readiness** | 5-point pre-operative safety check (Consent, Pre-op Labs/Crossmatch, Anesthesia Clearance, Sterile Trays, PACU Bed). | Prevents day-of-surgery cancellations; optimizes surgical suite utilization across 8 operating rooms. |
| **6. Medication Safety & Reconciliation**| Longitudinal comparison of home medications vs inpatient orders vs discharge prescriptions. Detects duplicate therapies and contraindications. | Eliminates preventable adverse drug events (ADEs) during care transitions. |
| **7. Revenue Integrity & Pre-Auth** | Audits clinical documentation completeness prior to discharge (operative notes, discharge summaries, lab attachments) and tracks TPA/insurance pre-auth status. | Zero unbilled clinical services; dramatic reduction in insurance claim repudiations. |

---

## 3. Hospital Operational Dependency Model

Every delayed hospital process has an identifiable root dependency:
- **What is blocked?** Downstream workflow, patient transfer, or resource allocation.
- **What is the root dependency?** The uncompleted upstream task or missing documentation.
- **Which department and role owns it?** Concrete accountability (e.g. Pharmacy, Housekeeping, Attending Physician).
- **How long has it been blocked?** Real-time clock against institutional SLA.
- **Which downstream operations are affected?** Ripple effect across emergency admissions, surgical schedules, or bed availability.
- **What is the next authorized action?** Secure clinical or operational resolution with role-based proof-of-completion.

---

## 4. Implemented Modules vs. Planned Role Extensions

### A. Verified Implemented Frontend & Backend Modules (Phase 3)

1. **Hospital Operations & Executive Command Centre (`/sentinel/operations`, Backend: `/api/v1/sentinel/*`)**:
   - 300-bed multi-specialty capacity census across 11 departments (`Emergency Department`, `MICU`, `SICU`, `CICU`, `Cardiology`, `Neurology`, `Orthopedics`, `General Surgery & Medicine`, `Central Pathology Lab`, `Inpatient Pharmacy`, etc.).
   - Interactive Bed Turnover state management and Emergency Department boarding visibility.
   - Live Dependency Bottleneck Matrix & Operational Workflow Task Queue (assignment, escalation, dependency blocking evaluation, and resolution-with-evidence).
   - Deteriorating Patient Safety Surveillance (alert surveillance and clinician acknowledgement with action documentation).
   - Operating Theatre 5-point readiness checklist tracking (`Consent`, `Pre-op Labs/Crossmatch`, `Anesthesia`, `Sterile Trays`, `PACU Bed`), plus 6-stage Discharge Readiness Pipeline & Revenue Integrity Pre-Auth audit views.
2. **Patient Care Journey & Experience Twin (`/my-journey`, Backend: `/api/v1/patient-journey/*`)**:
   - Event-driven live journey timeline filtered to patient-safe milestones (explicitly excluding internal SOAP clinical notes and staff-only blocker/workflow events).
   - Guarded MediVora Care Companion with deterministic emergency symptom interception (`EMERGENCY` triage routing) and grounded patient medication/appointment Q&A.
   - Plain-language Discharge Care Plan & Patient Acknowledgement, Closed-Loop Pending Diagnostic Result Guardian, Financial Cost Transparency & Dispute submission, Patient Voice SLA Tickets, Caregiver Delegation & Revocable Consent controls, and SHA-256 verifiable Medical Passport export/verification.

### B. Planned Future Multi-Role Extensions (Phase 4+ — Not Yet Implemented as Separate Routes)

- **Doctor Command Centre (`/sentinel/doctor`)**: Dedicated clinician high-acuity NEWS2 rounding queue and one-click critical lab acknowledgment view (planned).
- **Nursing Station Command Centre (`/sentinel/nursing`)**: Dedicated unit-level bed turnover and specimen collection worklists (planned).
- **Pharmacy & Medication Safety Centre (`/sentinel/pharmacy`)**: Dedicated pharmacy dispensing and discharge med-reconciliation workbench (planned).
- **Dedicated Caregiver Portal (`/sentinel/patient`)**: Standalone multi-dependent caregiver route complementing `/my-journey` (planned).

---

## 5. Schema Revisions & Verification Architecture

1. **Schema Migrations (`medivora-ai/backend/migrations/versions/`)**:
   - `1d3acaa93014_initial_postgresql_schema.py` — Core Phase 1/2 clinical, EHR, lab, appointment, and audit tables (21 tables).
   - `4f2a7b8c9d01_sentinel_hospital_operations_schema.py` — Sentinel 300-bed departments, hospital beds, events, workflow tasks & dependencies, safety surveillance alerts, surgical cases, medication reconciliations, and revenue integrity cases.
   - `5e3d2c1b0a9f_patient_journey_experience_schema.py` — Patient discharge instructions, treatment cost estimates, service tickets, pending result follow-ups, caregiver authorizations, and patient consent records (36 tables total at `head`).
2. **Strict Role-Based & Consent Access Controls**:
   - Staff-only endpoints (`/api/v1/sentinel/*`) enforce `ADMIN`, `DOCTOR`, and `NURSE` boundaries (with alert acknowledgment and revenue pre-auth reviews restricted to `ADMIN` and `DOCTOR`); `LAB_TECH`, `PATIENT`, and `CAREGIVER` roles are denied with `403 Forbidden`.
   - Patient-facing endpoints (`/api/v1/patient-journey/*`) enforce multi-tenant organization boundaries, self-only access for `PATIENT`, verified `CaregiverAuthorization` + `PatientConsentRecord` delegation checks for `CAREGIVER`, and fail-closed redaction of internal clinical notes (`clinical_notes`) and internal staff workflow events.
3. **300-Bed Synthetic Demo Seed (`SYNTHETIC_DEMO`)**:
   - Explicit opt-in seeding via `POST /api/v1/sentinel/demo-seed` (`seed_300bed_hospital_data`); read-only `GET` endpoints never auto-seed production/empty tenants.

