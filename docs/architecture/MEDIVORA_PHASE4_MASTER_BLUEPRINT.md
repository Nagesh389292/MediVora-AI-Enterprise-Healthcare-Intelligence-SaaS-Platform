# MediVora AI — Phase 4 Master Architecture Blueprint
## Complete Care Companion Ecosystem

**Document Version:** `v4.0.0-final-signoff`  
**Identity:** `PHASE 4 — COMPLETE CARE COMPANION ECOSYSTEM`  
**Status:** **PHASE 4 COMPLETE & FULLY VERIFIED (PRODUCTION EMAIL DEPLOYMENT-BLOCKED)**  
**Foundation:** PostgreSQL 17.4 (`TIMESTAMPTZ`, Alembic revision `7c5d9e3f2a1b`, `54` tables, `169` foreign keys, `397` check constraints, `39` unique constraints, `8` triggers, `0` naive timestamps); FastAPI `/api/v1` backend (`138/138` passing automated test suite: 57 Core Regression + 81 Phase 4); React 18 + TypeScript + Vite frontend (`27/27` Playwright E2E browser tests passing across 5 specs; production build passed in 16.47s with 0 errors).  
**Baseline Cohort Preservation:** Exactly 1,000 synthetic Synthea patients, 18,744 encounters, 472 prescriptions intact (with 1 isolated fixture patient `p-gov-78291b` documented for reconciliation).  

---

## 1. Product Vision and Objectives

### 1.1 Core Mission
MediVora Care Companion bridges the dangerous gap between acute hospital discharge/ambulatory consultation and patient recovery at home. Historically, hospital instructions are handed to patients on complex, jargon-dense paper documents, resulting in medication non-adherence, delayed identification of complications, unread discharge summaries, and avoidable emergency department (ED) readmissions.

Phase 4 establishes an end-to-end, closed-loop clinical and patient-centered care coordination ecosystem that unifies:
1. **Clinician Instruction Authoring & Dual-Clinician Governance:** Versioned, plain-language clinical discharge and ambulatory instructions, vetted by licensed clinicians with mandatory dual-clinician approval for published revisions.
2. **Deterministic Multilingual Translation:** Controlled, hospital-governed translation into verified regional languages (`en`, `hi`, `te`, `ta`, `kn`, `mr`, `bn`), safeguarding medication names, units, and dosages verbatim.
3. **Patient Self-Service Engagement:** Accessible portal for patients to view active instructions, complete domain-based teach-back comprehension checks, self-report medication doses, submit recovery check-ins, and request nurse clarification.
4. **Caregiver & Family Delegation:** Granular, consent-backed capability delegation allowing authorized family members or caregivers to assist patients with medication tracking and recovery reporting under separate actor attribution.
5. **Sentinel Operational Intelligence & Safety Escalations:** Automated background monitoring detecting comprehension deficits, elevated recovery symptoms, delivery outbox failures, and overdue clinical follow-ups, routing urgent alerts to clinical triage officers.

### 1.2 Core Product Principles
- **Licensed Clinicians Retain Exclusive Medical Authority:** AI and automated systems never diagnose, prescribe, alter signed orders, or discharge patients autonomously.
- **Single Continuous Phase 4 Identity:** All care companion capabilities belong to Phase 4. No artificial phase fragmentation; an item is only complete when backend, frontend, database, permissions, tests, and documentation are verified.
- **Fail-Closed Privacy and Consent:** Missing, ambiguous, or revoked consent blocks external communication immediately. Consent history is strictly append-only.
- **Zero-PHI External Notifications:** SMS and email messages contain zero Protected Health Information (PHI), serving solely as delivery vehicles with secure, authenticated portal links.

---

## 2. Complete Functional Scope

The Phase 4 Care Companion ecosystem encompasses five interconnected functional domains:

```mermaid
flowchart TD
    subgraph G1["1. Clinical Governance Console"]
        Auth["Authoring & Versioning"] --> Appr["Dual-Clinician Approval"]
        Appr --> TransGov["Translation Governance"]
        TransGov --> Emerg["Emergency Profile Admin"]
        Emerg --> Pub["Publication Engine"]
    end

    subgraph G2["2. Patient Self-Service Portal"]
        Pub --> PatDash["Patient Care Dashboard"]
        PatDash --> Teach["Domain Teach-Back Checks"]
        PatDash --> Meds["Medication Adherence Tracking"]
        PatDash --> Recov["Recovery Check-in Forms"]
        PatDash --> Clarif["Clarification Requests"]
    end

    subgraph G3["3. Caregiver Ecosystem"]
        PatDash --> Deleg["Caregiver Delegation & Consent"]
        Deleg --> CareDash["Caregiver Dashboard"]
        CareDash --> DoseAssist["Caregiver Dose Reporting"]
    end

    subgraph G4["4. Sentinel & Operational Intelligence"]
        Teach -->|Deficit <0.70| Esc1["Comprehension Escalation"]
        Recov -->|Severity >=8.0| Esc2["Emergency Triage Escalation"]
        OutboxFail["Outbox Dispatcher Failure"] --> DLQ["Outbox DLQ & Phone Triage"]
        Esc1 & Esc2 & DLQ --> OpsDash["Hospital Command Centre"]
    end

    subgraph G5["5. Platform Quality & Safety Core"]
        RBAC["Role-Based Access Control"]
        Tenant["Multi-Tenant Isolation"]
        Audit["Immutable Audit Ledger"]
        PG["PostgreSQL Triggers & Constraints"]
    end
```

### Scope Summary Matrix
| Domain | Capabilities | User Personas | Target Interfaces |
| :--- | :--- | :--- | :--- |
| **Clinical Governance** | Authoring, itemization, draft revision, dual-clinician approval, translation audit, emergency profile setup, outbox oversight | `DOCTOR`, `NURSE`, `PHARMACIST`, `ADMIN` | `/care-companion/*` |
| **Patient Self-Service** | Active care plan viewing, domain teach-back, dose self-reporting, symptom check-in, clarification chat, emergency guidance | `PATIENT` | `/my-journey`, `/care-companion/patient` |
| **Caregiver Access** | Delegation setup, relationship consent, separate dose assistance logging, emergency view | `PATIENT`, `CAREGIVER` | `/caregiver`, `/care-companion/delegation` |
| **Sentinel Intelligence** | Comprehension deficit triage, red-flag symptom dispatch, delivery retry DLQ, unfinished care detection | `NURSING_NAVIGATOR`, `ED_TRIAGE_OFFICER`, `OUTPATIENT_CARE_MANAGER`, `ADMIN` | `/sentinel/operations`, `/care-companion/dashboard` |
| **Platform Quality** | Schema integrity, multi-tenant DB isolation, at-least-once outbox worker, zero-PHI redaction, 85+ test gates | System Core, SecOps, DevOps | Background Daemons, REST API |

---

## 3. User Roles and Permission Matrix

MediVora enforces strict Role-Based Access Control (RBAC) at the FastAPI dependency layer (`deps.py`) and database row-level tenant filtering.

| Operation / Capability | `PATIENT` | `CAREGIVER` | `DOCTOR` | `NURSE` | `PHARMACIST` | `ADMIN` | Cross-Tenant |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Author Instruction Draft** | `403` | `403` | **Allowed** | **Allowed** | **Allowed** | `403` | `403` |
| **Approve Instruction (v1 or revision)** | `403` | `403` | **Allowed** (Non-Author) | `403` | `403` | `403` | `403` |
| **Reject Instruction Draft** | `403` | `403` | **Allowed** | `403` | `403` | `403` | `403` |
| **Create Translation Draft** | `403` | `403` | **Allowed** | **Allowed** | **Allowed** | `403` | `403` |
| **Approve Translation (Clinical)** | `403` | `403` | **Allowed** (Non-Author) | Gated (Policy) | **Allowed** (Rx Only) | `403` | `403` |
| **Publish Translation (Admin)** | `403` | `403` | `403` | `403` | `403` | **Allowed** | `403` |
| **View Active Patient Instructions** | **Own ONLY** | **Delegated** | **Org-Wide** | **Org-Wide** | **Org-Wide** | **Org-Wide** | `403` |
| **Submit Teach-Back Understanding** | **Own ONLY** | `403` (View Only) | `403` | `403` | `403` | `403` | `403` |
| **Create Medication Reminder** | **Own ONLY** | `403` | `403` | `403` | `403` | `403` | `403` |
| **Log Medication Dose (Intake)** | **`PATIENT_CONFIRMED`** | **`CAREGIVER_REPORTED`** | `403` | Clinical Admin | Clinical Admin | `403` | `403` |
| **Submit Recovery Check-in** | **Own ONLY** | `403` | `403` | `403` | `403` | `403` | `403` |
| **Configure Emergency Profile** | `403` (Read Only) | `403` (Read Only) | **Allowed** | `403` | `403` | **Allowed** | `403` |
| **Grant / Revoke Caregiver Consent** | **Own ONLY** | `403` | `403` | `403` | `403` | Emergency Override | `403` |
| **Dispatch Outbox Notifications** | `403` | `403` | `403` | `403` | `403` | **Allowed** (Worker) | `403` |
| **Acknowledge / Resolve Escalations** | `403` | `403` | **Allowed** | **Allowed** | **Allowed** | **Allowed** | `403` |

---

## 4. System Architecture

The MediVora system architecture separates clinical governance, patient interaction, and background operations into scalable, secure tiers:

```mermaid
graph TD
    Client["React 18 Single-Page Application (Vite + TS)"]
    API["FastAPI 0.115 Application Server (/api/v1)"]
    Worker["Notification & Escalation Background Worker"]
    DB[(PostgreSQL 17.4 Enterprise Database)]

    Client -->|JWT Bearer Authentication| API
    API -->|AsyncPG Connection Pool| DB
    Worker -->|FOR UPDATE SKIP LOCKED Polling| DB
    Worker -->|At-Least-Once Delivery via Mock Adapters| External["Carrier Gateways (SMS/Email/WhatsApp)"]

    subgraph Security Layer
        RBAC["FastAPI Role Verification"]
        TenantFilter["Tenant ID Enforcement"]
        AuditTriggers["PostgreSQL Trigger-Enforced Immutability"]
    end

    API --- Security Layer
    Security Layer --- DB
```

---

## 5. Frontend Architecture

### 5.1 Component Structure and Route Registry
The frontend is built on React 18, TypeScript, TailwindCSS, and Lucide React icons. Code-splitting is enforced via Vite dynamic imports to maintain rapid initial load times.

- **`/care-companion`**: `CareCompanionDashboardPage.tsx` — Real-time operational dashboard featuring 5 KPI cards (Pending Approval, Translation Review, Active Instructions, Care Escalations, Failed Outbox Alerts), recent instructions table, active escalations drawer, and notification health monitor.
- **`/care-companion/instructions`**: `PatientInstructionManagementPage.tsx` — Instruction drafting modal, itemized clinical sections, version lineage inspector, patient search integration, and filterable instruction data grid.
- **`/care-companion/approvals`**: `ClinicalApprovalWorkflowPage.tsx` — Dual-clinician approval queue, comparative version diff viewer, author self-approval block enforcement, rejection modal with clinical rationale.
- **`/care-companion/translations`**: `TranslationGovernancePage.tsx` — Multilingual translation workbench, language tab switching, linguistic discrepancy audit viewer, clinical certification actions.
- **`/care-companion/emergency-profile`**: `EmergencyProfileAdminPage.tsx` — Emergency hotline configuration, localized banner management, emergency trigger keyword editor, number-free fallback simulator.
- **`/my-journey`**: `PatientJourneyPage.tsx` (Phase 3 baseline) — Chronological care timeline, encounters, vital signs, diagnostics, and appointments.
- **`/care-companion/patient`** *(Target Phase 4 Completion)*: Dedicated Patient Care Companion portal with interactive instruction cards, domain teach-back check-in, dose reminder checklist, and clarification requests.
- **`/caregiver`** *(Target Phase 4 Completion)*: Caregiver delegation management, delegated patient switcher, and proxy dose logging.

### 5.2 Responsive Layout & Design System
All governance and patient screens support full responsive layouts across:
- **Desktop:** 1440px / 1280px grid layouts with side-by-side data tables and detail drawers.
- **Tablet:** 768px - 1024px responsive flex wrapping.
- **Mobile:** 375px viewport with collapsible bottom-sheet drawers, touch-friendly tap targets (minimum 44x44px), and sticky mobile headers.

---

## 6. Backend Architecture

### 6.1 Modular Services Tier
- **`CareCompanionService`** (`backend/app/services/care_companion_service.py`):
  - Handles complete instruction versioning, drafting, approval, and rejection logic.
  - Enforces dual-clinician segregation: `author_doctor_id != approver_doctor_id`.
  - Manages translation creation, clinical certification, and publishing.
  - Evaluates teach-back comprehension scores (0.0–1.0) and triggers `COMPREHENSION_DEFICIT` escalations if `< 0.70`.
  - Evaluates recovery check-in submissions: scans text for acute emergency keywords and assesses symptom severity (0.0–10.0), triggering `RED_EMERGENCY_DISPATCH` if keywords detected or score `>= 8.0`.
  - Records append-only patient consent and validates caregiver delegations.
- **`NotificationWorker`** (`backend/app/services/notification_worker.py`):
  - Executes asynchronous background leasing using PostgreSQL `FOR UPDATE SKIP LOCKED`.
  - Guarantees at-least-once delivery with exponential backoff and maximum retry exhaustion.
  - Automatically captures delivery failures and routes dead-letter queue (DLQ) alerts to `PatientContactOutreachLog`.

---

## 7. Database and Data Model

The Care Companion database tier comprises 18 dedicated tables registered in PostgreSQL under Alembic migration `7c5d9e3f2a1b`, bringing the database total to 54 tables.

```mermaid
erDiagram
    organizations ||--o{ patient_instructions : owns
    patients ||--o{ patient_instructions : receives
    encounters ||--o{ patient_instructions : contextualizes
    patient_instructions ||--o{ patient_instruction_items : contains
    patient_instructions ||--o{ instruction_translations : translates
    patient_instructions ||--o{ patient_understanding_checks : verifies
    patient_instructions ||--o{ notification_outbox : dispatches
    organizations ||--o{ hospital_emergency_profiles : configures
    organizations ||--o{ clinical_governance_policies : enforces
    patients ||--o{ care_escalations : triggers
    patients ||--o{ medication_reminder_schedules : schedules
    medication_reminder_schedules ||--o{ medication_dose_logs : records
    patients ||--o{ recovery_checkin_assignments : assigns
    recovery_checkin_assignments ||--o{ recovery_checkin_submissions : submits
    patients ||--o{ caregiver_activity_records : logs
```

### Table Inventory & Key Constraints
1. **`hospital_emergency_profiles`**: Multi-tenant emergency configuration (jurisdiction code, ED hotline, ambulance numbers, localized banners, emergency trigger keywords).
2. **`clinical_governance_policies`**: Hospital policies governing dual-approval thresholds, nurse translation scopes, and emergency escalation paths.
3. **`patient_instructions`**: Canonical instruction container (versioning, status, author/approver FKs, condition summary, red-flag warnings, legacy discharge bridge). Check constraint: `chk_instruction_author_not_approver`.
4. **`patient_instruction_items`**: Categorized line items (`MEDICATION`, `WOUND_CARE`, `ACTIVITY`, `DIET`, `WARNING_SIGN`, `FOLLOW_UP`).
5. **`instruction_translations`**: Regional language translations (`hi`, `te`, `ta`, etc.) with translation status, certification metadata, and glossary match verification.
6. **`patient_understanding_checks`**: Teach-back records tracking 4 comprehension domains (`MEDICATIONS`, `WARNING_SIGNS`, `NEXT_APPOINTMENT`, `PENDING_REPORTS`), comprehension score (0.0–1.0), and clarification requests.
7. **`care_escalations`**: Clinical escalation tickets (`COMPREHENSION_DEFICIT`, `RECOVERY_RED_FLAG`, `SYMPTOM_ELEVATION`, `OUTBOX_DELIVERY_FAILURE`).
8. **`care_companion_interactions`**: Comprehensive audit log of all Care Companion patient/caregiver interactions.
9. **`patient_communication_preferences`**: Patient delivery channels, language preferences, and quiet hours.
10. **`notification_outbox`**: Zero-PHI notification queue with provider tracking, bounded retries, and lease tokens.
11. **`notification_delivery_attempts`**: Granular attempt logs with provider response codes and latency.
12. **`patient_contact_outreach_logs`**: Human outreach resolution records for failed notifications or critical escalations.
13. **`caregiver_activity_records`**: Append-only audit of caregiver actions, proxy submissions, and delegation views.
14. **`medication_reminder_schedules`**: Patient-configured reminder times, channels, and linked prescriptions.
15. **`medication_dose_logs`**: Dose intake confirmations (`PATIENT_CONFIRMED`, `CAREGIVER_REPORTED`, `MISSED`, `SKIPPED`).
16. **`recovery_questionnaire_templates`**: Clinician-curated symptom check-in question sets.
17. **`recovery_checkin_assignments`**: Active check-in schedules tied to clinical recovery protocols.
18. **`recovery_checkin_submissions`**: Patient symptom scores (0.0–10.0), emergency keyword detection, and triage outcomes.

---

## 8. API Specifications

All endpoints are hosted under `/api/v1/care-companion` and require JWT Bearer authentication.

| Method | Endpoint Path | Primary Roles | Purpose | Error Codes |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/governance/dashboard` | `ADMIN`, `DOCTOR`, `NURSE` | Returns KPI metrics, recent instructions, open escalations | `401`, `403` |
| `GET` | `/instructions` | `ADMIN`, `DOCTOR`, `NURSE` | Filterable list of all patient instructions | `401`, `403` |
| `POST` | `/instructions/{patient_id}` | `DOCTOR`, `NURSE`, `PHARMACIST` | Create draft or new instruction version | `401`, `403`, `404`, `422` |
| `GET` | `/instructions/{instruction_id}` | `DOCTOR`, `NURSE`, `PATIENT`, `CAREGIVER` | Fetch instruction detail, items, and translations | `401`, `403`, `404` |
| `POST` | `/instructions/{instruction_id}/approve` | `DOCTOR` | Clinically approve instruction (Author blocked) | `401`, `403`, `404`, `422` |
| `POST` | `/instructions/{instruction_id}/reject` | `DOCTOR` | Reject instruction draft with required clinical reason | `401`, `403`, `404`, `422` |
| `GET` | `/translations` | `ADMIN`, `DOCTOR`, `NURSE` | Filterable list of instruction translations | `401`, `403` |
| `POST` | `/instructions/{instruction_id}/translations` | `DOCTOR`, `NURSE`, `PHARMACIST` | Draft new language translation | `401`, `403`, `404`, `422` |
| `POST` | `/translations/{translation_id}/approve` | `DOCTOR`, `PHARMACIST`, `NURSE` (Gated) | Clinically certify translation accuracy | `401`, `403`, `404`, `422` |
| `POST` | `/translations/{translation_id}/reject` | `DOCTOR`, `PHARMACIST`, `NURSE` | Reject translation draft with reason | `401`, `403`, `404`, `422` |
| `GET` | `/emergency-profile` | `ADMIN`, `DOCTOR`, `NURSE`, `PATIENT`, `CAREGIVER` | Fetch active organization emergency profile | `401`, `403` |
| `PUT` | `/emergency-profile` | `ADMIN`, `DOCTOR` | Update emergency hotlines, keywords, banners | `401`, `403`, `422` |
| `POST` | `/instructions/{instruction_id}/understanding-check`| `PATIENT` | Submit teach-back comprehension check | `401`, `403`, `404`, `422` |
| `POST` | `/reminders/{patient_id}` | `PATIENT` | Configure personal medication reminder schedule | `401`, `403`, `404`, `422` |
| `POST` | `/medication-doses/{patient_id}` | `PATIENT`, `CAREGIVER` | Log dose intake confirmation or missed dose | `401`, `403`, `404`, `422` |
| `GET` | `/medication-doses/{patient_id}/adherence` | `PATIENT`, `CAREGIVER`, `DOCTOR`, `NURSE` | Calculate patient adherence percentages | `401`, `403`, `404` |
| `POST` | `/recovery/{patient_id}/assign` | `DOCTOR`, `NURSE` | Assign recovery questionnaire to patient | `401`, `403`, `404`, `422` |
| `POST` | `/recovery/{patient_id}/submit` | `PATIENT` | Submit recovery questionnaire answers & symptoms | `401`, `403`, `404`, `422` |
| `GET` | `/escalations` | `ADMIN`, `DOCTOR`, `NURSE` | Fetch open clinical escalations | `401`, `403` |
| `GET` | `/notifications/failed` | `ADMIN`, `DOCTOR`, `NURSE` | Fetch failed notification outbox items | `401`, `403` |
| `POST` | `/consent/{patient_id}` | `PATIENT`, `ADMIN` | Record append-only communication/caregiver consent| `401`, `403`, `404`, `422` |
| `GET` | `/consent/{patient_id}/status` | `ADMIN`, `DOCTOR`, `NURSE`, `PATIENT`, `CAREGIVER` | Inspect active effective consent state | `401`, `403`, `404` |
| `POST` | `/caregivers/{patient_id}` | `PATIENT` | Authorize caregiver with scoped capabilities | `401`, `403`, `404`, `422` |
| `POST` | `/caregivers/{patient_id}/activity` | `CAREGIVER` | Log caregiver proxy session activity | `401`, `403`, `404`, `422` |

---

## 9. Patient Instruction Lifecycle

```mermaid
stateDiagram-v2
    [*] --> DRAFT : Clinician creates instruction
    DRAFT --> PENDING_APPROVAL : Clinician submits for review
    PENDING_APPROVAL --> APPROVED : Second Clinician Approves (Author Blocked)
    PENDING_APPROVAL --> REJECTED : Reviewer Rejects (Requires Rationale)
    REJECTED --> DRAFT : Author edits and resubmits
    APPROVED --> ACTIVE : Published & Outbox Dispatched
    ACTIVE --> SUPERSEDED : New approved version supersedes
    ACTIVE --> CANCELLED : Clinician cancels instruction
    SUPERSEDED --> [*]
    CANCELLED --> [*]
```

### Inviolable Lifecycle Rules
1. **Append-Only Versioning:** Every modification to an instruction creates a new version record (`version_number = N + 1`). Prior versions remain immutable.
2. **Dual-Clinician Approval:** The author clinician cannot approve their own instruction draft (`chk_instruction_author_not_approver` constraint).
3. **Active Version Uniqueness:** Exactly one instruction version may have `is_active = True` per patient encounter at any time, enforced by partial unique index `idx_patient_instructions_active_unique`.
4. **Rejection Safeguard:** Rejecting a draft sets status to `REJECTED` and requires a non-empty `rejection_reason`.

---

## 10. Consent and Caregiver Delegation

### 10.1 Append-Only Consent Architecture
- Consent events are never updated or deleted in place. Every grant, modification, or revocation inserts a new row with timestamp and reviewer attribution.
- Current consent state is derived deterministically from the latest active event.
- **Fail-Closed Rule:** If consent is missing, uncertain, or expired, the system defaults to `CONSENT_DENIED`. All outbound automated messages are blocked.

### 10.2 Caregiver Delegation Model
- Patients may delegate access to designated family members or caregivers.
- Delegations are bounded by:
  - Specific capability scopes (`VIEW_CARE_PLAN`, `LOG_MEDICATION_DOSE`, `VIEW_APPOINTMENTS`).
  - Strict expiration date.
  - Revocation triggers.
- **Separate Actor Attribution:** When a caregiver records a medication dose, it is logged with `actor_user_id = caregiver_id` and status `CAREGIVER_REPORTED`. It is strictly prohibited to record caregiver actions under the patient's identity.

---

## 11. Translation Governance

### 11.1 Regional Language Policy
- Supported languages: Hindi (`hi`), Telugu (`te`), Tamil (`ta`), Kannada (`kn`), Marathi (`mr`), Bengali (`bn`), alongside English (`en`).
- **Verbatim Medical Integrity:** Brand names, generic drug names, unit measures (`mg`, `mL`), frequencies (`BD`, `TDS`), and numeric dosages must never be translated into colloquial text. They must appear verbatim alongside translated explanations.
- **Prohibition of Unverified Autonomous Translation:** No external translation API may publish translations directly to patients without licensed clinician review.
- **Nurse Scope Safeguards:** Nurses may only certify verified non-clinical logistical templates under active clinical governance policy. Clinical discharge instructions require doctor certification.

---

## 12. Medication Reminders and Adherence

- **Ownership:** Medication reminder schedules are owned and managed strictly by the patient. Clinicians may suggest reminder times based on prescriptions, but patient schedules cannot be modified without patient consent.
- **Dose Status Classification:**
  - `PATIENT_CONFIRMED`: Patient personally attested to taking the dose.
  - `CAREGIVER_REPORTED`: Authorized caregiver logged dose intake on behalf of the patient.
  - `MISSED`: Dose was not logged within the scheduled intake window.
  - `SKIPPED`: Patient explicitly skipped the dose (with optional clinical reason).
- **Adherence Computation:** Adherence percentage is calculated dynamically as:
  $$\text{Adherence Rate} = \frac{\text{Confirmed Doses} + \text{Caregiver Doses}}{\text{Total Scheduled Doses}} \times 100$$
  Low adherence triggers outpatient care manager follow-up.

---

## 13. Notification Architecture

```mermaid
sequenceDiagram
    participant API as FastAPI Backend
    participant DB as PostgreSQL 17.4
    participant Worker as Notification Worker
    participant Carrier as Carrier Gateway

    API->>DB: INSERT INTO notification_outbox (status='PENDING', zero_phi_payload)
    Worker->>DB: SELECT FOR UPDATE SKIP LOCKED WHERE status='PENDING'
    Worker->>Carrier: POST zero-PHI notification (SMS/Email)
    alt Carrier Success
        Carrier-->>Worker: HTTP 200 OK + Message ID
        Worker->>DB: UPDATE notification_outbox status='SENT', delivered_at=NOW()
    else Carrier Temporary Failure
        Carrier-->>Worker: HTTP 500 / 429
        Worker->>DB: UPDATE status='PENDING', retry_count=retry_count+1, backoff
    else Retries Exhausted
        Worker->>DB: UPDATE status='FAILED'
        Worker->>DB: INSERT INTO care_escalations (OUTBOX_DELIVERY_FAILURE)
    end
```

### Delivery Guarantees
- **At-Least-Once Delivery:** Network drops or worker restarts never lose outbox records. Outbox leasing uses a 5-minute lease token (`leased_until`).
- **Zero-PHI Guarantee:** The outbox message body contains only generic directives:
  `"You have a new care update from MediVora Hospital. Log in to your secure portal to review: https://portal.medivora.com"`

---

## 14. Emergency Profile and Escalation

### 14.1 Zero Universal Hardcoded Emergency Number
- Universal emergency numbers (e.g. "911") must **never** be hardcoded as global fallbacks.
- Each hospital organization must configure its jurisdiction-specific emergency hotlines (e.g. `112` in India/EU, `999` in UK, `911` in US).
- **Number-Free Fallback Directive:** If an organization's emergency profile is inactive, unconfigured, or invalid, the system displays the universal number-free safety directive:
  > *"In case of a medical emergency, seek urgent medical care immediately or contact your local emergency services."*

### 14.2 Clinical Score Semantics Reconciliation
The codebase enforces a strict separation between two clinical scoring domains:

| Dimension | Teach-Back Comprehension | Recovery Symptom Severity |
| :--- | :--- | :--- |
| **Clinical Concept** | Educational grasp of discharge care plan | Acute post-discharge physical symptom distress |
| **Score Scale** | **`0.0 – 1.0`** (Normalized float / percentage) | **`0.0 – 10.0`** (Clinical symptom scale) |
| **Trigger Threshold** | **`< 0.70`** (or `clarification_needed = True`) | **`>= 8.0`** (or acute emergency keyword detected) |
| **Escalation Type** | `COMPREHENSION_DEFICIT` | `RECOVERY_RED_FLAG` / `SYMPTOM_ELEVATION` |
| **Clinical Severity** | `MEDIUM` / `HIGH` | `CRITICAL` / `HIGH` |
| **Assigned Responder**| `NURSING_NAVIGATOR` | `ED_TRIAGE_OFFICER` (Emergency) / `OUTPATIENT_CARE_MANAGER` |
| **Follow-up Protocol** | Phone teach-back & patient re-education | Emergency department dispatch or immediate clinical triage |

---

## 15. Patient Self-Service Experience

The patient portal provides an intuitive, accessible experience for discharged patients:
1. **Care Plan Feed:** Prominently highlights active instructions, condition summaries, and red-flag warning signs.
2. **Interactive Teach-Back Form:** Patients verify their understanding across 4 domains before discharge or upon returning home.
3. **Medication Checklist:** Daily schedule with one-tap dose intake confirmation.
4. **Clarification Chat:** Secure channel allowing patients to ask questions directly to their assigned nursing care team.
5. **Emergency Action Banner:** Always visible, displaying verified local emergency hotline and direct hospital ED phone numbers.

---

## 16. Caregiver Experience

Caregivers access MediVora through a dedicated proxy workspace:
1. **Patient Selection:** Caregivers supporting multiple dependents can switch between authorized care plans.
2. **Capability Constraints:** The caregiver UI strictly renders controls permitted by the patient's active delegation (e.g. dose logging permitted, but changing prescriptions or contact preferences blocked).
3. **Emergency Transparency:** Caregivers receive parallel alerts if their dependent triggers a recovery red flag or misses critical doses.

---

## 17. Sentinel and Operational Intelligence

MediVora Sentinel operates background surveillance and operational intelligence across all hospital operations and Care Companion recovery activities:
1. **Unfinished-Care Detection:** Flags patients discharged without verified teach-back checks, uncompleted discharge pipeline steps, or open clarification requests (`PatientDischargeInstruction`, `WorkflowTask`, `CareEscalation`).
2. **Critical-Result Follow-Up:** Bridges pending lab/radiology results (`PendingResultFollowUp`, `LabOrder`) released post-discharge directly into clinical triage. Enforces the Clinical Safety Gate: critical-result follow-up escalations require formal clinician disposition and strictly cannot be closed through generic telephone outreach.
3. **Comprehension Deficit Triage:** Continuously scans patient teach-back answers; scores < 0.70 or negative comprehension indicators generate high-severity alerts assigned to nursing navigators (`NURSING_NAVIGATOR`).
4. **Recovery Red-Flag Triage:** Monitors post-discharge recovery check-ins; symptom elevations >= 8.0 or clinical danger keywords immediately trigger critical escalations assigned to ED triage officers (`ED_TRIAGE_OFFICER`).
5. **Outbox Health Surveillance & Dead-Letter Queue (DLQ):** Continuously monitors notification delivery; failures transition to `FAILED_RETRYABLE` / `DEAD_LETTER`. Hospital administrators can inspect failures and trigger idempotent retries with exponential backoff reset, bounded by a strict cumulative ceiling of 8 attempts and preserving historical attempt counts.
6. **Escalation Resolution & Telephone Outreach:** Full staff lifecycle (`OPEN` -> `ACKNOWLEDGED` -> `RESOLVED`) backed by PostgreSQL row-level locks (`with_for_update()`), mandatory clinical rationale (>= 10 chars), immutable transition auditing, and safeguards preventing unconfirmed outreach (voicemail, no answer) from resolving clinical escalations.
7. **Medication Adherence Intelligence:** Real-time tracking of patient and caregiver-assisted dose confirmations, adherence metrics, and non-adherence alerts.
8. **Hospital Operational Resource Coordination:** Real-time 300-bed capacity matrix, bed turnover velocity tracking, surgical theatre 5-point readiness verification, and dependency graph root-blocker analysis unified in the Sentinel Command Centre (`/sentinel/operations`).

---

## 18. Security and Privacy

- **Tenant Isolation:** Every Care Companion table includes `organization_id` enforced in composite primary and foreign keys. Cross-tenant reads or writes return `403 Forbidden`.
- **BOLA / IDOR Protection:** Direct object references (patient IDs, instruction IDs) validate that the authenticated user owns or is clinically assigned to the target record.
- **Encryption:** All data in transit is encrypted via TLS 1.3. Sensitive database columns (tokens, contact credentials) are hashed or encrypted at rest.
- **Synthetic Data Demarcation:** Synthetic Synthea data is tagged `SYNTHETIC_DEMO` and must never be merged with or represented as real clinical data.

---

## 19. Audit and Traceability

- **PostgreSQL Trigger-Enforced Immutability:** Triggers prevent updating or deleting historical consent events, audit logs, and closed escalation records.
- **Care Companion Interaction Log:** Every API call, instruction view, dose confirmation, and approval action is written to `care_companion_interactions` with user ID, role, IP address, and timestamp.
- **Traceable Clinical Attribution:** Signed approvals record the full name, medical license number, and organization of the approving clinician.

---

## 20. Error Handling and Recovery

- **Deterministic Error Mapping:** FastAPI exception handlers map validation errors to `422`, missing entities to `404`, permission violations to `403`, and unauthorized calls to `401`.
- **Database Transaction Safety:** Service operations execute inside isolated atomic transactions. Any failure during instruction versioning or escalation triggers an immediate rollback.
- **Worker Crash Resilience:** If the notification worker process crashes while processing a batch, expired lease tokens (`leased_until < NOW()`) are automatically reclaimed by surviving worker nodes.

---

## 21. Testing Strategy

MediVora enforces a multi-layered verification strategy:
1. **Unit & Property Tests:** Validates scoring algorithms, keyword scanners, permission checks, and data models.
2. **Database Integrity & Safety Tests:** Automated pytest suite (`tests_phase4a1/test_phase4a1_schema_and_safety.py`) verifying 0 metadata diffs, composite foreign keys, and trigger immutability.
3. **API Security & Workflow Gate Tests:** Automated pytest suite (`tests/test_phase4a2_1_security_and_workflow_gate.py`) verifying unauthenticated denials, cross-tenant isolation, IDOR blocks, and worker resilience.
4. **Runtime Integration Tests:** Automated pytest suite (`tests/test_phase4a2_runtime_integration.py` and `tests/test_phase4b1_governance_api.py`) verifying complete multi-step business workflows.
5. **Regression Verification:** Full execution of 57 Phase 1–3.1 tests ensuring zero regressions in core EHR, diagnostics, vitals, and Sentinel operations.
6. **Playwright End-to-End Suites:** Real browser verification across 5 dedicated test suites (27/27 tests passed):
   - `care-companion-governance.spec.ts` (6 tests: Clinician Governance Console Screens A–E & mobile)
   - `patient-portal.spec.ts` (6 tests: Patient Self-Service Portal `/portal`, Teach-Back, Doses, Check-in, mobile)
   - `caregiver-portal.spec.ts` (7 tests: Caregiver Portal `/caregiver`, Multi-Dependent Switcher, Scoped Guard, Fail-Closed Lockout)
   - `sentinel-care-companion-unification.spec.ts` (3 tests: Command Centre Care Escalation Queue, Phone Outreach Safety Gate, RBAC 403)
   - `care-companion-complete-ecosystem.spec.ts` (5 tests: Master Connected Cross-Role Journey across Clinician, Patient, Caregiver, Triage, and RBAC security boundaries)

---

## 22. Deployment and Operational Requirements

- **Runtime Prerequisites:** PostgreSQL 17.4 with `pg_trgm` extension; Python 3.13; Node.js 20+; Vite 5.
- **Environment Isolation:** Separate production, staging, and E2E databases (`medivora_db`, `medivora_e2e_db`).
- **Worker Deployment:** Notification workers must run as supervised background daemons (systemd / Docker container) with healthcheck probes.
- **Disaster Recovery:** Automated hourly PostgreSQL write-ahead log (WAL) archiving and daily full database backups with verified restore procedures.

---

## 23. Known Limitations and Architectural Risks

1. **Emergency Profile Default Risk (Remediated):** Successfully remediated in Task 1. Defaults to inactive with number-free fallback directives across 8 regional languages.
2. **Test Patient Fixture in Cohort (Reconciled):** The test patient `p-gov-78291b` created during Phase 4B.1 verification accounts for the 1,001st patient record in `medivora_db`. The 1,000 original Synthea patients remain 100% intact and unpolluted.
3. **Frontend Coverage (Remediated):** Fully closed with dedicated Patient Self-Service Portal (`PatientPortalPage.tsx`) and Caregiver Portal (`CaregiverPortalPage.tsx`).
4. **Production Email Delivery Dependency (Deployment Blocked):** While the 6-digit challenge verification state machine (keyed HMAC-SHA256, constant-time `compare_digest`, attempt limits, resend bounds, PostgreSQL row-locking concurrency) is fully verified and passes all automated tests via `MockNotificationAdapter`, **live external mailbox delivery is an unconfigured deployment dependency** because production SMTP credentials (host, port, TLS, user, password) are not yet configured in `.env`.

---

## 24. Complete Acceptance Criteria

Phase 4 is complete if and only if:
1. All 5 Governance screens are verified in real browsers with zero console errors.
2. Patient self-service portal is fully implemented and connected to backend APIs.
3. Caregiver portal and capability-based delegation are fully implemented and verified.
4. Emergency profiles enforce zero hardcoded universal emergency numbers and fail closed to number-free directives.
5. Dual-clinician approval and append-only instruction versioning are mathematically enforced at API and database layers.
6. Teach-back comprehension scores (0.0–1.0) and recovery symptom scores (0.0–10.0) remain strictly separated without semantic conflation.
7. Notification worker guarantees at-least-once delivery with zero-PHI payloads and automated DLQ escalation.
8. 100% of automated tests pass (unit, safety, security, runtime, regression, and Playwright E2E).
9. All 1,000 baseline Synthea patients, encounters, and prescriptions remain 100% preserved.
10. The complete requirement traceability matrix records evidence for every requirement without unverified claims.
