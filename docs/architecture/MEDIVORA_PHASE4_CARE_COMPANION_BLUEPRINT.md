# MediVora Phase 4 — Patient Care Companion Blueprint

**Document Version:** `v1.3.1-final-implementation-review`  
**Status:** **CORRECTIVE ARCHITECTURE REVISION — IMPLEMENTATION HOLD ACTIVE (DOCUMENTATION-ONLY; ZERO APPLICATION CODE, MODELS, TESTS, OR MIGRATIONS MODIFIED; AWAITING FINAL `v1.3.1` GO/NO-GO REVIEW FOR PHASE 4A)**  
**Foundation:** MediVora AI Phase 3 (`Sentinel` + `Patient Journey`) & Phase 3.1 Hardening (`PostgreSQL 17.4 TIMESTAMPTZ`, Alembic `6f4e8d2a1c0b`, `36` tables, `0` naive timestamp columns, FastAPI `/api/v1`, React 18 + TypeScript + Vite split bundle `84.18 kB` entry / `29.39 kB` gzip, `57/57` backend pytest, `11/11` Playwright desktop + mobile `375x812`).  
**Clinical Authority & Safety Mandate:** Licensed clinicians retain exclusive medical authority. Care Companion never diagnoses, never alters signed prescriptions, never permits caregiver impersonation, never silently overwrites issued instructions, never mutates historical consent events, enforces **at-least-once** external notification delivery with duplicate reduction (never claiming exactly-once external delivery), separates **clinical review**, **clinical disposition**, **patient communication**, and **patient understanding** into independent status dimensions, never invents fallback emergency numbers or routes emergency guidance through the notification outbox, and flags seeded defaults/thresholds `SYNTHETIC_DEMO` until department clinical governance approval.

---

## 1. Executive Summary & Final Decision Register

### 1.1 Product Mandate
MediVora Phase 4 establishes an end-to-end patient-centered care coordination loop unifying clinical care plans, controlled multilingual explanations, patient-controlled medication reminders, clinician-configured recovery tracking, strictly scoped caregiving, and privacy-minimized hospital outreach onto MediVora's existing relational schema without duplicating medical records.

### 1.2 Final Decision, Policy & Safeguard Register

| ID | Category | Item | Final Approved Ruling (`v1.3.1-final-implementation-review`) |
| :--- | :--- | :--- | :--- |
| **A0** | Arch | **Multilingual Explanation Engine** | Clinician-approved static templates + reviewed hospital glossaries ONLY (`en`, `hi`, `te`, `ta`, `kn`, `mr`, `bn`). External LLM translation of arbitrary clinical text is **prohibited**. Preserves drug names, dosages, units, frequencies, and durations verbatim alongside official English source. |
| **A1** | Arch | **Decision 1 — Legacy Discharge Compatibility** | **Option A:** Keep `PatientDischargeInstruction` (`patient_discharge_instructions`) intact; bridge via optional unique FK `legacy_discharge_instruction_id` on versioned `patient_instructions`; serve one canonical deduplicated patient read path (`GET /patients/{id}/instructions`); preserve Phase 3 endpoints. |
| **A2** | Arch | **Decision 2 — Split Translation Governance** | Separate **clinical approval** (qualified `DOCTOR` / `PHARMACIST` / policy-and-template-gated `NURSE`) from **administrative workflow orchestration & publishing** (`ADMIN` blocked `403` on clinical approval; may publish `CLINICALLY_REVIEWED` items). |
| **A3** | Arch | **Decision 3 — Strict Route & API Exposure** | `/my-journey` -> **`PATIENT` ONLY**; `/caregiver` -> **`CAREGIVER` ONLY**; `/patients/:id` -> clinical staff (includes Patient Portal View Preview); `/sentinel/operations` -> ops staff. FastAPI enforces all RBAC independently of frontend routing. |
| **A4** | Arch | **Decision 4 — Notification Dispatcher** | Provider-independent adapters + in-process FastAPI `asyncio` dispatcher & protected dispatch endpoint using PostgreSQL `FOR UPDATE SKIP LOCKED`, bounded retries, lease renewal, stale-claim sweep, and documented worker extraction path. |
| **A5** | Arch | **Decision 5 — Medication Reminder Ownership** | **`PATIENT` ONLY** CRUD on `medication_reminder_schedules`; `FULL_CARE_DELEGATE` reads permitted schedules and submits separately attributed `CAREGIVER_REPORTED_*` dose/concern logs (`403` on reminder, Rx, preference, or consent changes). |
| **P1** | Policy | **Nurse Translation Approval Scope & Uncertainty Gate** | `NURSE` approval is strictly restricted to **verified static non-clinical logistics templates** (`APPOINTMENT_LOGISTICS`, `HOSPITAL_NAVIGATION_CHECKIN`, `OPD_GENERAL_PREP_LOGISTICS`, `FOLLOW_UP_LOGISTICS`) or `STANDARDIZED_WOUND_CARE` under explicit `ClinicalGovernancePolicy` + competency attestation. **The deterministic clinical-content scanner is a blocking safeguard only, never proof that content is non-clinical.** Any uncertain, custom/free-text, or unclassified content (`UNCERTAIN_OR_UNCLASSIFIED`) is **blocked for `NURSE` (`403`/`422`)** and requires `DOCTOR` or `PHARMACIST`. Review must cover **both source and translated meaning**. |
| **P2** | Policy | **Routine vs Critical Follow-Up Closure & Contact Evidence** | Carrier `DELIVERED` closes **only** the `ROUTINE` communication-delivery subtask (`notification_outbox`), **never** a clinical follow-up. **`ROUTINE` (and non-critical `URGENT`)** `PendingResultFollowUp` clinical closure requires **only** documented `Clinical Review` + `Clinical Disposition` (no blocking communication gate; outbox runs asynchronously). **`CRITICAL`** `PendingResultFollowUp` clinical closure requires `Clinical Review` + `Clinical Disposition` **AND** auditable `PatientContactOutreachLog` evidence (`CONTACT_CONFIRMED_PHONE` or `CONTACT_CONFIRMED_SUPERVISED_PORTAL` with verified clinical actor, two-identifier/session identity verification, active `FULL_CARE_DELEGATE` authorization + active `CAREGIVER_ACCESS` consent if caregiver-contacted, explicit interactive outcome, and immutable `AuditLog`). Carrier delivery, passive portal `VIEWED`, or `ACKNOWLEDGED` alone never closes a critical task (`409 Conflict`). |
| **P3** | Policy | **Recovery Thresholds & Operational SLAs** | `15m` urgent staff acknowledgement SLA, `4h` moderate clinical review, `24h` routine clarification approved strictly as configurable **`SYNTHETIC_DEMO`** engineering defaults. Emergency indicators trigger **immediate synchronous fail-safe handling without waiting for an SLA timer or notification worker**; department sign-off required prior to live deployment. |
| **SA** | Safe | **Safeguard A — Immutable Instruction Versioning** | Never silently overwrite issued instructions. Revisions lock prior version (`FOR UPDATE`), set `SUPERSEDED`, insert `v+1` with `previous_version_id`, require non-empty `revision_reason`, invalidate mismatched translations (`NEEDS_RE_REVIEW`), and reset comprehension state for `v+1`. |
| **SB** | Safe | **Safeguard B — 4-Dimension Closure Independence** | Separate `Clinical Review`, `Clinical Action/Disposition`, `Patient Communication`, and `Patient Understanding`. Notification queuing/failure (`DEAD_LETTER`/`OPTED_OUT_BLOCKED`) keeps tasks open and escalates critical outreach to Sentinel nursing phone calls. |
| **S1** | Safe | **Translation Author != Approver** | Independent clinical reviewer required (`authored_by_user_id <> clinically_approved_by_user_id`, enforced in API + DB `CHECK` constraint). |
| **S2** | Safe | **Understanding Domain Applicability** | Support per-domain applicability (`REQUIRED` vs `NOT_APPLICABLE`) validated against patient Rx/labs; `NOT_APPLICABLE` never fails comprehension. |
| **S3** | Safe | **Explicit Caregiver Capability Sets** | Enumerate exact allowed & forbidden capabilities for `APPOINTMENTS_ONLY`, `VIEW_TIMELINE`, and `FULL_CARE_DELEGATE` without implicit `+` rank inheritance. |
| **S4** | Safe | **Strictly Append-Only Consent & Monotonic Sequence** | `patient_consent_records` is **strictly append-only (zero `UPDATE`/`DELETE` on historical rows)**. Each grant or revocation acquires a transaction lock on the parent `Patient` row (`FOR UPDATE`), allocates a strictly monotonic `effective_seq` per `(organization_id, patient_id, consent_type)`, and inserts one immutable event row. Current consent derives **strictly from the single latest row (`ORDER BY effective_seq DESC LIMIT 1`)**. |
| **S5** | Safe | **Configurable Hospital Emergency Profiles & Fail-Visible Fallback** | Configure emergency/ambulance/ED hotline numbers, ER routing paths, and localized banners per `organization_id` (and `department_id`) via `hospital_emergency_profiles`; zero hardcoded/invented phone numbers (`112`/`108`/`911` prohibited). Missing or unavailable runtime profiles trigger a **visible configuration failure + `CRITICAL` admin alert** and display a static local emergency-department/EMS care directive with **zero dependency on SMS, push, or `notification_outbox`**. |
| **S6** | Safe | **Notification Data Protection, Deep-Link Security & At-Least-Once** | **At-least-once** external delivery with duplicate reduction (provider idempotency keys, persisted `provider_message_id`, reconcile-before-retry, idempotent webhooks, lease renewal). SMS/Push payloads and **notification deep-link URLs** carry **zero PHI** and **zero bearer/auth tokens**; every deep link enforces normal login and full server-side RBAC/tenant/consent authorization. TLS/encryption, contact verification, and bounded log retention enforced. |

---

## 2. Personas, Explicit Caregiver Capabilities & Permission Matrix

### 2.1 Personas & Authentication Separation
1. **Patient (`PATIENT`):** Linked 1:1 via `Patient.user_id`. Exclusive owner of portal understanding checks, medication reminder schedules, communication preferences, consent grants/revocations, and caregiver authorizations (`/my-journey`).
2. **Caregiver (`CAREGIVER`):** Independent `User` account (`user.patient is None`; shared credentials prohibited). Accesses `/caregiver` ONLY with an active, unrevoked, non-expired (`expires_at IS NULL OR expires_at > NOW()`) `CaregiverAuthorization` and active derived `CAREGIVER_ACCESS` consent. `FULL_CARE_DELEGATE` is never equivalent to legal guardianship, surrogate medical consent, or durable power of attorney.
3. **Physician (`DOCTOR`):** Authors/publishes versioned `PatientInstruction` records, approves clinical/warning/diagnostic translations authored by *another* user, records lab clinical review + disposition, resolves clinical escalations, closes clinical `PendingResultFollowUp` tasks.
4. **Clinical Pharmacist (`PHARMACIST`):** Approves medication/dosage/timing translations authored by *another* user, triages medication confusion and side-effect dose logs.
5. **Registered Nurse (`NURSE`):** Approves *another* user's non-clinical logistics translations under an active `ClinicalGovernancePolicy` (and `STANDARDIZED_WOUND_CARE` ONLY under explicit policy + competency scope), triages recovery queues, executes phone outreach, and records auditable `PatientContactOutreachLog` entries.
6. **Lab Technician (`LAB_TECH`):** Emits diagnostic specimen/result status transitions into `notification_outbox`; denied (`403`) clinical charts, care plans, translations, and SOAP notes.
7. **Hospital Admin (`ADMIN`):** Manages localization assignments, publishes `CLINICALLY_REVIEWED` translations (`403` on clinical approval), configures `HospitalEmergencyProfile` and `ClinicalGovernancePolicy`, monitors dead-letter outreach queues, and invokes protected dispatch endpoints.

### 2.2 Explicit Caregiver Capability Contract (Zero Implicit Inheritance — Safeguard S3)
Phase 4 replaces ambiguous `"VIEW_TIMELINE+"` / ordinal rank shorthand with explicit positive capability sets in `CAREGIVER_CAPABILITY_MATRIX`:

| Capability / Endpoint Scope | `APPOINTMENTS_ONLY` | `VIEW_TIMELINE` | `FULL_CARE_DELEGATE` | Explicit Guardrail |
| :--- | :---: | :---: | :---: | :--- |
| Read Appointments & Schedule Notices (`/appointments`, `/caregiver/delegations`) | **Allow** | **Allow** | **Allow** | Scoped to delegated `patient_id` only |
| Read Own Caregiver Auth / Appointment Push Notices | **Allow** | **Allow** | **Allow** | Zero clinical content in notices |
| Controlled Companion Q&A — Logistics / Appts Only | **Allow** | **Allow** | **Allow** | Medication/care Q&A blocked `403` for `APPOINTMENTS_ONLY` |
| Read Hospital Journey Timeline & Billing Estimates | `403` | **Allow** | **Allow** | Verified via explicit capability lookup |
| Read Canonical Patient Instructions & Med Regimen (Read-Only) | `403` | **Allow** | **Allow** | English + `PUBLISHED` translations only |
| Read Patient Reminder Times & Recovery History | `403` | **Allow** | **Allow** | Always read-only for all caregiver scopes |
| Controlled Companion Q&A — Delegated Care Plan / Med Scope | `403` | **Allow** | **Allow** | Zero internal `ClinicalNote` / SOAP access |
| Submit Understanding Clarification / Assistance Request | `403` | **Allow** | **Allow** (`CAREGIVER_REPORTED`) | Recorded with caregiver user ID; never sets `PATIENT` `UNDERSTANDING_CONFIRMED` |
| Record Receipt `VIEWED` on Patient Instructions | `403` | **Allow** | **Allow** (`CAREGIVER_REPORTED`) | Distinct from patient personal comprehension |
| Submit `CAREGIVER_REPORTED` Medication Dose Log / Side-Effect Concern | `403` | `403` | **Allow** (`CAREGIVER_REPORTED`) | Writes `CaregiverActivityRecord`; side-effect opens `CareEscalation` |
| Submit `CAREGIVER_REPORTED` Recovery Check-In | `403` | `403` | **Allow** (`CAREGIVER_REPORTED`) | Tagged `UNVERIFIED_CAREGIVER_REPORTED` for clinician triage |
| CRUD `medication_reminder_schedules`, `PatientCommunicationPreference`, `PatientConsentRecord`, Grant/Revoke Caregivers, Edit `Prescription` | **`403`** | **`403`** | **`403`** | Strictly `PATIENT`-only (or `DOCTOR` for `Prescription`); denied + `AuditLog` |
| Read Clinical Charts (`ClinicalNote`/SOAP), Raw Unreviewed Labs, Clinical Orders | **`403`** | **`403`** | **`403`** | Denied (`allow_caregiver=False`) |

### 2.3 Final Role-by-Role Capability & API Permission Matrix

| Capability / Action | `PATIENT` | `CAREGIVER` (`APPOINTMENTS_ONLY`) | `CAREGIVER` (`VIEW_TIMELINE`) | `CAREGIVER` (`FULL_CARE_DELEGATE`) | `DOCTOR` | `NURSE` | `PHARMACIST` | `LAB_TECH` | `ADMIN` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Access `/my-journey` UI Route** | **Allow** | Redirect `/caregiver` | Redirect `/caregiver` | Redirect `/caregiver` | **Denied** (Use `/patients/:id`) | **Denied** | **Denied** | **Denied** | **Denied** |
| **Access `/caregiver` UI Route** | Redirect | **Allow** | **Allow** | **Allow** | **Denied** | **Denied** | **Denied** | **Denied** | **Denied** |
| **Canonical Patient Instructions (Read)** | Own | `403` | **Allow** | **Allow** | Org Scope | Org Scope | Med Scope | `403` | Audit View |
| **Create / Revise `PatientInstruction` Versions** | `403` | `403` | `403` | `403` | **Author & Publish** | Draft Only | Med Draft | `403` | `403` |
| **Create `InstructionTranslation` Draft** | `403` | `403` | `403` | `403` | **Yes** | **Yes** | **Yes** | `403` | **Yes** |
| **Clinically Approve `InstructionTranslation`** *(Must satisfy `Reviewer != Author` + Content Validator)* | `403` | `403` | `403` | `403` | **Clinical / Med / Warning / Dx** | **Logistics Only** (+ Policy/Competency Wound Care) | **Med Scope Only** | `403` | **`403` Prohibited** |
| **Publish `CLINICALLY_REVIEWED` Translation** | `403` | `403` | `403` | `403` | Publish (`Reviewer` / Clinician) | Request Review | Request Review | `403` | **Yes** |
| **Manage `medication_reminder_schedules` (CRUD)** | **Own ONLY** | **`403`** | **`403`** | **`403`** (Read-Only) | View | View | View | `403` | View |
| **Log Dose Intake / Miss / Concern** | `PATIENT_CONFIRMED` | `403` | `403` | **`CAREGIVER_REPORTED`** | View | View | Triage | `403` | View |
| **Grant / Modify / Revoke Caregivers & Manage Consents / Comm Prefs** | **Own ONLY** | **`403`** | **`403`** | **`403`** | Read Prefs | Read Prefs | Read Prefs | `403` | Emergency Caregiver Revoke Only |
| **Record `PendingResultFollowUp` Clinical Review & Disposition** | `403` | `403` | `403` | `403` | **Clinical Review & Disposition** | Triage Note Only | Med Consult | Specimen Status Emit | SLA View |
| **Log `PatientContactOutreachLog` (Phone Call Resolution)** | `403` | `403` | `403` | `403` | **Yes** | **Yes** | Med Follow-Up | `403` | Escalation Audit |
| **Trigger Outbox Dispatch (`/dispatch-pending`) & Manage DLQ** | `403` (Own History Only) | Own Auth History | Shared Routine History | Shared History | Trigger Patient Outreach | DLQ Phone Outreach | Med Notice Retry | `403` | **Full Dispatch & DLQ** |
| **Configure `HospitalEmergencyProfile` & `ClinicalGovernancePolicy`** | Read Emergency Banner | Read Emergency Banner | Read Emergency Banner | Read Emergency Banner | Read / Propose | Read | Read | Read | **Configure (`ADMIN`)** |
| **Internal `ClinicalNote` (SOAP)** | **`403`** | **`403`** | **`403`** | **`403`** | Authorized | Clinical | Med Safety | **`403`** | Audit |

---

## 3. Understanding Safety, Versioning, Consent Derivation & Emergency Config

### 3.1 Non-Equivalence of Communication & 5 Comprehension States (+ Domain Applicability)
MediVora isolates every milestone independently and supports **per-domain applicability (`REQUIRED` vs `NOT_APPLICABLE` — Safeguard S2)**:
- Every `PatientInstruction` defines applicability across the 4 comprehension domains (`MEDICATIONS`, `WARNING_SIGNS`, `NEXT_APPOINTMENT`, `PENDING_REPORTS`).
- Deterministic guardrails prevent falsely suppressing active clinical risks: if active `PrescriptionItem` rows exist for the encounter, `MEDICATIONS` cannot be `NOT_APPLICABLE`; if open `PendingResultFollowUp` items exist, `PENDING_REPORTS` cannot be `NOT_APPLICABLE`; `WARNING_SIGNS` is `REQUIRED` for all `DISCHARGE`, `POST_PROCEDURE`, and emergency-risk care plans.
- A domain set to `NOT_APPLICABLE` renders visibly as *"Not applicable for this visit"* and **never blocks or fails** achieving `UNDERSTANDING_CONFIRMED`. All `REQUIRED` domains must equal `CONFIRMED_UNDERSTOOD` to reach `UNDERSTANDING_CONFIRMED`.

| Canonical State | Storage Proof | Explicit Semantics & Clinical Restriction |
| :--- | :--- | :--- |
| **`DELIVERED`** | `notification_outbox.subtask_status = "DELIVERED"`, `provider_message_id`, `delivered_at` | External carrier/provider acknowledged receipt. **Never** implies viewing, understanding, or clinical follow-up closure. |
| **`VIEWED`** | `patient_understanding_checks.viewed_at`, `actor_user_id`, `actor_role` | Portal document opened (`PATIENT` vs `CAREGIVER` logged separately). Does **not** satisfy `CRITICAL` follow-up closure alone. |
| **`ACKNOWLEDGED`** | `patient_understanding_checks.receipt_acknowledged = True`, `receipt_acknowledged_at` | Explicit receipt click recorded (`comprehension = "RECEIPT_ONLY"`). **Never** treated as comprehension proof or legal informed consent. |
| **`UNDERSTANDING_CONFIRMED`** | `overall_status = "UNDERSTANDING_CONFIRMED"`, all `REQUIRED` domains = `CONFIRMED_UNDERSTOOD` (`N/A` excluded) | Patient completed domain comprehension check for a specific `instruction_version`. **Not** cognitive capacity or legal informed consent. |
| **`ASSISTANCE_REQUESTED`** | `overall_status = "ASSISTANCE_REQUESTED"`, linked `care_escalations.id`, `workflow_tasks.id` | >= 1 applicable domain marked `NEEDS_CLARIFICATION`; routes human teach-back task without altering receipt state. |

```mermaid
stateDiagram-v2
    [*] --> DELIVERED : Carrier webhook confirms external delivery
    [*] --> VIEWED : Patient opens portal directly
    DELIVERED --> VIEWED : Patient opens active instruction version
    VIEWED --> ACKNOWLEDGED : Receipt confirmation clicked (RECEIPT_ONLY)
    ACKNOWLEDGED --> UNDERSTANDING_CONFIRMED : All REQUIRED domains CONFIRMED_UNDERSTOOD
    VIEWED --> UNDERSTANDING_CONFIRMED : Receipt plus all REQUIRED domains clear (N/A excluded)

    VIEWED --> ASSISTANCE_REQUESTED : NEEDS_CLARIFICATION on an applicable domain
    ACKNOWLEDGED --> ASSISTANCE_REQUESTED : Question submitted during check
    UNDERSTANDING_CONFIRMED --> ASSISTANCE_REQUESTED : New instruction version or late confusion

    ASSISTANCE_REQUESTED --> CLARIFICATION_PROVIDED : Clinician or Pharmacist or Nurse posts teach-back
    CLARIFICATION_PROVIDED --> UNDERSTANDING_CONFIRMED : Patient confirms clarity on REQUIRED domains
```

### 3.2 Safeguard A — Immutable Instruction Versioning & Legacy Canonical Read Path

```mermaid
flowchart TD
    DocEdit["Doctor Revises Guidance After New Result"] --> CheckPrev["Lock Active v1 Row (FOR UPDATE)"]
    CheckPrev --> Supersede["Mark v1: status = SUPERSEDED, superseded_at = NOW()"]
    Supersede --> CreateV2["Insert v2: previous_version_id = v1.id, version_number = 2, effective_at = NOW(), mandatory revision_reason"]
    CreateV2 --> StaleTrans["Flag Prior v1 Translations -> NEEDS_RE_REVIEW"]
    CreateV2 --> EnqueueRev["Enqueue Minimum-PHI Revision Notice in notification_outbox"]
    CreateV2 --> ResetCheck["v2 Starts Fresh Comprehension State (v1 Preserved Historically)"]

    PatientRead["GET /patients/{id}/instructions (Canonical Read Path)"] --> Merge{"Merge patient_instructions + Unbridged patient_discharge_instructions"}
    Merge -->|"legacy_discharge_instruction_id Matches Bridge"| Dedup["Return Canonical patient_instructions Only (Zero Duplicate Cards)"]
    Merge -->|"Legacy Phase 3 Row Without Bridge"| Adapt["Project Virtual v1 Read-Only View"]
    Dedup & Adapt --> Display["UI Shows Active Version + Revision Reason Banner + Read-Only v1 History"]
```

**Canonical Read Path Guarantees (Decision 1 Option A Compliance):**
1. One shared service `get_canonical_patient_instructions(session, patient_id, organization_id, include_superseded=False)` feeds `/my-journey`, `/caregiver`, `/patients/:id`, Companion Q&A, and `/patient-journey/timeline`.
2. Any `PatientDischargeInstruction` already bridged via `patient_instructions.legacy_discharge_instruction_id` is excluded from fallback synthesis, guaranteeing **zero duplicate patient-facing cards** while keeping `/api/v1/patient-journey/discharge-plan/{patient_id}` working intact.

### 3.3 Immutable Consent Event Ledger, Sequencing & Deterministic Derivation (`Safeguard S4`)
Phase 3 sorted `PatientConsentRecord` by `granted_at DESC`, creating ambiguity when multiple events shared timestamps or when historical records were inspected. Phase 4 makes `patient_consent_records` **strictly append-only** and eliminates historical row mutation completely:

1. **Strictly Immutable Append-Only Events (Zero Historical Mutation):**
   - `patient_consent_records` supports **`INSERT` ONLY**. Updating `granted`, `granted_at`, `revoked_at`, or `effective_seq` on any existing consent row is **prohibited** at the service layer (and enforced via PostgreSQL `BEFORE UPDATE OR DELETE` protection trigger or permission restriction on runtime application code).
   - **Grant event (`event_action = "GRANT"`):** Inserts a new row (`granted = True`, `granted_at = event_ts`, `revoked_at = NULL`, `effective_seq = next_seq`, `created_by_user_id = actor_user_id`).
   - **Revocation event (`event_action = "REVOKE"`):** Inserts a new row (`granted = False`, `granted_at = event_ts`, `revoked_at = event_ts`, `effective_seq = next_seq`, `created_by_user_id = actor_user_id`, `revocation_reason = ...`) **without modifying any prior `GRANT` row**.
   - When `consent_type == "CAREGIVER_ACCESS"` is revoked, active rows in the mutable delegation table `caregiver_authorizations` for that patient are deactivated (`is_active = False, revoked_at = event_ts`) in the same transaction; the `patient_consent_records` ledger itself remains strictly append-only.

2. **Monotonic `effective_seq` Allocation & Concurrency Control:**
   - Every write to `(organization_id, patient_id, consent_type)` runs inside a single database transaction that **first acquires an exclusive row lock on the parent `Patient` record**:
     `SELECT id FROM patients WHERE id = :patient_id AND organization_id = :organization_id FOR UPDATE`
   - Locking the parent `Patient` row works even on the very first consent event (preventing phantom-insert races when `patient_consent_records` has zero rows for that patient).
   - Under that lock, the service computes `next_seq = COALESCE(MAX(effective_seq), 0) + 1` scoped to `(organization_id, patient_id, consent_type)` and inserts the new row with `UNIQUE (organization_id, patient_id, consent_type, effective_seq)`.
   - **Concurrent Request Behavior:** Simultaneous `GRANT` and `REVOKE` requests for the same patient serialize cleanly on the `Patient` `FOR UPDATE` lock (zero race conditions, zero duplicate `effective_seq`, and unambiguous total ordering even if two operations execute within the same microsecond). Unrelated patients do not contend on each other's locks.

3. **Single Canonical Derivation Query (`get_effective_consent_state`):**
   - Queries `patient_consent_records` for `(organization_id, patient_id, consent_type)` ordered strictly by **`(effective_seq DESC, COALESCE(revoked_at, granted_at) DESC, id DESC) LIMIT 1`**.
   - Returns `True` **if and only if** `latest is not None and latest.event_action == "GRANT" and latest.granted is True and latest.revoked_at is None`.
   - **Zero Historical Reactivation:** Because evaluation inspects **strictly the single highest-sequence event (`LIMIT 1`)**, an older `GRANT` row at `effective_seq = 1` remains untouched for full legal/audit provenance and **can never** override a newer `REVOKE` event at `effective_seq = 2`. Only a patient-initiated `GRANT` event at `effective_seq = 3` reactivates consent.
   - **Fail-Closed Defaults:** Absence of any consent row for `DIGITAL_COMMUNICATION` or `CAREGIVER_ACCESS` resolves to `DENIED / OPTED_OUT` (fail-closed).

4. **Migration & Backfill for Existing `patient_consent_records`:**
   - Phase 4A migration executes in 4 deterministic steps:
     1. Add nullable columns `effective_seq BIGINT NULL`, `event_action VARCHAR(20) NULL`, `created_by_user_id VARCHAR(36) NULL`, `revocation_reason VARCHAR(255) NULL`.
     2. Backfill `effective_seq` atomically via deterministic window numbering with an explicit record-ID tie-breaker:
        `ROW_NUMBER() OVER (PARTITION BY organization_id, patient_id, consent_type ORDER BY COALESCE(revoked_at, granted_at) ASC, granted_at ASC, id ASC)`.
        *(Wait-free and completely deterministic even when multiple historical rows have identical timestamps; `id ASC` guarantees reproducible ordering.)*
     3. Backfill `event_action` while **preserving the exact meaning of previously revoked grants**:
        - Wherever `granted IS FALSE OR revoked_at IS NOT NULL`, set `event_action = 'REVOKE'` (preserving legacy `granted_at` and `revoked_at` verbatim without clearing or overwriting them).
        - Only where `granted IS TRUE AND revoked_at IS NULL`, set `event_action = 'GRANT'`.
        - Consequently, both append-only Phase 3 revocation rows (`granted=False, revoked_at=T1`) and any legacy grant rows that already carried a non-null `revoked_at` resolve deterministically to `'REVOKE'` (`get_effective_consent_state` returns `False`).
     4. Enforce `NOT NULL` on `effective_seq` and `event_action`, create `UNIQUE (organization_id, patient_id, consent_type, effective_seq)`, and create derivation index `(organization_id, patient_id, consent_type, effective_seq DESC)`.

### 3.4 Configurable Hospital Emergency Profiles & Runtime Resilience (`Safeguard S5`)
All hardcoded phone literals (`112/108/911`, `+91-80-4567-8911`) are eliminated in favor of tenant-scoped **`HospitalEmergencyProfile`** (`hospital_emergency_profiles`):
- Stores `organization_id`, optional `department_id`, `jurisdiction_code` (e.g., `IN-KA`, `US-CA`), `primary_emergency_number`, `ambulance_dispatch_number`, `hospital_ed_hotline`, `er_routing_path`, `localized_emergency_banners_json` (`en`..`bn`), and `emergency_trigger_keywords_json`.
- **Startup & Onboarding Validation:** Application startup checks active organizations for a valid active `HospitalEmergencyProfile` (blocking production startup if an active org lacks one, and rejecting activation of any newly onboarded org/department missing a valid profile).
- **Runtime Missing / Unavailable Profile Resilience (Fail-Visible, Never Fabricated):**
  - Lookup resolves active department-level profile first, falling back to active organization-level profile.
  - **Never Invent Fallback Numbers:** Backend and frontend must **never** synthesize, hardcode, or guess an emergency phone number (`112`, `911`, `108`, or placeholder numbers) if `hospital_emergency_profiles` has no active row or raises a DB/lookup error.
  - **Visible Configuration Failure & Administrative Alert:** If a profile is missing, inactive, or unavailable at runtime, the API/service immediately logs a `CRITICAL` `AuditLog` + `SafetySurveillanceAlert` (`EMERGENCY_PROFILE_UNAVAILABLE`), returns explicit status `emergency_config_status = "CONFIGURATION_ERROR_UNAVAILABLE"`, and renders a visible configuration warning banner to hospital administrators in `/sentinel/operations` and `/patients/:id`.
  - **Safe Patient Emergency Directive & Zero Outbox Dependency:** Even during a missing-profile configuration failure, acute symptom intercepts and emergency banners execute via **immediate synchronous fail-safe handling without waiting for an SLA timer or notification worker**, rendering a static, number-free safety directive in the active UI (*"Seek immediate in-person emergency medical care at the nearest hospital Emergency Department or contact local emergency medical services immediately; hospital emergency contact configuration is currently unavailable and administration has been alerted"*), while simultaneously opening an immediate `CRITICAL` `SafetySurveillanceAlert` and Sentinel escalation. Emergency guidance and ER routing **never** depend on SMS, email, web push, or `notification_outbox`.

---

## 4. Multilingual Controlled Explanation Engine (`A0`, `Decision 2`, `Policy 1`, `Safeguard S1`)

1. **Approved Mechanism:** Static clinician-approved templates + reviewed glossaries ONLY across `en`, `hi`, `te`, `ta`, `kn`, `mr`, `bn`. Zero unreviewed runtime LLM translation.
2. **Independent Author vs. Clinical Approver (`Safeguard S1`):**
   - `InstructionTranslation` records `authored_by_user_id`.
   - `POST /api/v1/care-companion/translations/{id}/clinical-approve` rejects with **`HTTP 403 Forbidden`** (or `409`) whenever `current_user.id == translation.authored_by_user_id`.
   - Database constraint enforces `CHECK (clinically_approved_by_user_id IS NULL OR clinically_approved_by_user_id <> authored_by_user_id)`.
3. **Fail-Closed Scanner Role, Uncertainty Escalation & Dual-Meaning Review (`Decision 2` + `Policy 1`):**
   - **Scanner Is a Blocking Safeguard Only (Never Proof of Non-Clinical Safety):** The deterministic clinical-content scanner exists strictly to *block* unsafe approvals; passing the scanner **never** proves text is safe or non-clinical.
   - **Uncertainty / Unclassified Text Rule:** Any custom/free-text edit, unverified template, unrecognized term, or inconclusive classification (`template_classification_status = "UNCERTAIN_OR_UNCLASSIFIED"`) **cannot** be approved by `NURSE` (`HTTP 403 / 422`) and automatically routes to **`DOCTOR`** (or **`PHARMACIST`** when strictly medication-administration scope).
   - **Mandatory Qualified Human Dual-Meaning Review & Cryptographic/Structural Binding:**
     - Setting `dual_meaning_review_confirmed = True` alone is **never sufficient**. Clinical approval requires an authenticated, role-qualified human reviewer (`DOCTOR`, `PHARMACIST` for medication scope, or policy-and-competency-verified `NURSE` for verified static logistics/wound-care templates ONLY; `current_user.id != authored_by_user_id`) to actively review **both** the official English source text and the target-language translated text (`target_language`), verify preserved drug/dose/frequency/duration tokens, and record a language-qualification/glossary attestation (`reviewer_language_attestation`).
     - The approval record **strictly binds** that confirmation to `(clinically_approved_by_user_id, clinically_approved_role, patient_instruction_id, instruction_version_number, target_language, source_content_hash, translated_content_hash, clinically_approved_at)` on `instruction_translations` and in an immutable `AuditLog` (`TRANSLATION_CLINICALLY_APPROVED`).
     - Any instruction revision (`v+1` changing `source_content_hash` or `instruction_version_number`) or any edit to `translated_content` (`translated_content_hash` mismatch) **automatically invalidates** the prior approval (`review_status -> "NEEDS_RE_REVIEW"`, `dual_meaning_review_confirmed -> False`), blocking `/publish` (`HTTP 409 Conflict`) until a fresh qualified human dual-meaning review is recorded for the exact new hashes, language, and version.

| Content / Template Classification | Eligible Approving Clinical Role (`!= Author`) | Mandatory Enforcement Checks |
| :--- | :--- | :--- |
| **`APPOINTMENT_LOGISTICS`**, **`HOSPITAL_NAVIGATION_CHECKIN`**, **`OPD_GENERAL_PREP_LOGISTICS`**, **`FOLLOW_UP_LOGISTICS`** *(Verified Static Templates Only)* | **`DOCTOR`**, or **`NURSE`** (with active `ClinicalGovernancePolicy`) | **Verified Template + Blocking Scanner + Bound Human Dual-Meaning Review:** Allowed for `NURSE` **only** when `template_classification_status == "VERIFIED_STATIC_LOGISTICS_TEMPLATE"` (only safe logistics slots: dates, times, clinics, org profile phones), active policy permits the category, blocking scanner detects zero clinical/med/symptom/threshold triggers in source & translation, and qualified human dual-meaning review is recorded and bound to `(reviewer, version, target_language, source_content_hash, translated_content_hash)`. |
| **`STANDARDIZED_WOUND_CARE`** *(Verified Static Template Only)* | **`DOCTOR`**, or **`NURSE`** (strictly policy + competency gated) | Requires `template_classification_status == "VERIFIED_STATIC_WOUND_TEMPLATE"`, active `ClinicalGovernancePolicy` allowing `STANDARDIZED_WOUND_CARE`, verified nurse competency scope on `governance_policy_ref`, blocking scanner pass, and bound human dual-meaning review (`403` without competency attestation). |
| **Uncertain, Custom / Free-Text, or Unclassified Content (`UNCERTAIN_OR_UNCLASSIFIED`)** | **`DOCTOR`** or **`PHARMACIST`** (meds only); **`NURSE` & `ADMIN` -> `403`** | Fail-closed escalation whenever template provenance is unverified or scanner/classifier result is inconclusive. |
| **`MEDICATION_GUIDE` / Medication, Dosage & Administration** | **`DOCTOR`** or **`PHARMACIST`** (`NURSE` & `ADMIN` -> `403`) | Token-preservation validator verifies every drug name, numeric dose, unit, frequency, and duration matches `preserved_tokens_json` (`422` on mismatch) + bound human dual-meaning review. |
| **Warning Signs, Clinical Thresholds, Emergency Advice, Diagnosis, Treatment Recommendations** | **`DOCTOR` ONLY** (`NURSE`, `PHARMACIST`, `ADMIN` -> `403`) | Immutable clinician sign-off (`DOCTOR` scope + token preservation + bound human dual-meaning review verified). |

4. **Separated Administrative Publishing (`Decision 2`):**
   - **`ADMIN` receives `HTTP 403 Forbidden` on `/clinical-approve`** under all circumstances.
   - `POST /api/v1/care-companion/translations/{id}/publish` requires `review_status == "CLINICALLY_REVIEWED"`, `dual_meaning_review_confirmed == True`, non-null `clinically_approved_by_user_id` (`!= authored_by_user_id`), `clinically_approved_at IS NOT NULL`, `instruction_version_number == current_instruction.version_number`, `source_content_hash == current_instruction.source_content_hash`, and `translated_content_hash == sha256(current_translation_text)`; callable by `ADMIN` or the non-author clinical approver (`409 Conflict` if unapproved, unbound, or stale).
5. **Unreviewed Fallback:** Missing or stale translations return `translation_status = "UNREVIEWED_FALLBACK_ENGLISH"`, display the official English instruction alongside a static localized safety notice, and provide 1-click escalation to a bilingual care coordinator.

---

## 5. Clinical Closure Separation (`Change B` & `Policy 2`), Med Routine & Recovery

### 5.1 Four Independent Status Dimensions for Clinical Follow-Ups (`PendingResultFollowUp`)
Phase 3 collapsed result review, patient notification, and closure onto a single `status` + `patient_notified` flag. Phase 4 enforces **four orthogonal dimensions** with unambiguous `ROUTINE` vs `CRITICAL` closure semantics:

| Status Dimension | Enumerated States | Authoritative Updater | Rules & Independence |
| :--- | :--- | :--- | :--- |
| **1. Clinical Review (`clinical_review_status`)** | `PENDING_RESULT` -> `RESULT_RECEIVED_UNREVIEWED` -> `CLINICIAN_REVIEWED` | Treating / Ordering `DOCTOR` (or designated covering physician) | Carrier delivery or patient portal opening **never** marks a result clinically reviewed. |
| **2. Clinical Action / Disposition (`clinical_disposition_status`)** | `PENDING_DISPOSITION` -> `NO_ACTION_REQUIRED` \| `ACTION_ORDERED` \| `FOLLOW_UP_PLAN_RECORDED` | `DOCTOR` | Required alongside Clinical Review before **any** `PendingResultFollowUp` (`ROUTINE`, `URGENT`, or `CRITICAL`) may transition to `FOLLOW_UP_COMPLETED`. |
| **3. Patient Communication (`communication_status`)** | `NOT_INITIATED` \| `OUTBOX_QUEUED` \| `DELIVERY_RETRYING` \| `CHANNEL_DELIVERED` \| `CONTACT_CONFIRMED_SUPERVISED_PORTAL` \| `CONTACT_CONFIRMED_PHONE` \| `DEAD_LETTER_UNREACHED` \| `OPTED_OUT_BLOCKED` | Outbox Worker (`CHANNEL_DELIVERED` / `DEAD_LETTER_*`), Clinical Staff (`CONTACT_CONFIRMED_PHONE` / `CONTACT_CONFIRMED_SUPERVISED_PORTAL`) | **`ROUTINE` (and non-critical `URGENT`):** Clinical closure requires **only** Dimensions 1 & 2 (`CLINICIAN_REVIEWED` + disposition); there is **no blocking external communication gate** on routine clinical closure. `CHANNEL_DELIVERED` closes **only** the `notification_outbox` delivery subtask (`DELIVERY_COMPLETED`).<br>**`CRITICAL`:** Clinical closure (`FOLLOW_UP_COMPLETED`) additionally requires auditable `PatientContactOutreachLog` evidence (`CONTACT_CONFIRMED_PHONE` or `CONTACT_CONFIRMED_SUPERVISED_PORTAL`). Carrier delivery, passive portal `VIEWED`, or `ACKNOWLEDGED` alone is **never** sufficient (`409 Conflict`). |
| **4. Patient Understanding (`patient_understanding_state`)** | `DELIVERED` \| `VIEWED` \| `ACKNOWLEDGED` \| `UNDERSTANDING_CONFIRMED` \| `ASSISTANCE_REQUESTED` \| `CLARIFICATION_PROVIDED` \| `NOT_APPLICABLE` | `PATIENT` (or `CAREGIVER` clarification/view where permitted) | Driven solely by `PatientUnderstandingCheck` per instruction version; `ACKNOWLEDGED` never satisfies `UNDERSTANDING_CONFIRMED`. |

**Mandatory Evidence Standard for Critical Contact Resolution (`PatientContactOutreachLog`):**
- **`CONTACT_CONFIRMED_PHONE` (`channel = "PHONE"`):** Clinician/Nurse (`DOCTOR`, `NURSE`, or med-linked `PHARMACIST`) calls patient or an eligible caregiver, verifies identity (`TWO_IDENTIFIER_VERBAL_DOB_MRN`), communicates result in `spoken_language`, and logs `outcome = "CONTACT_CONFIRMED_PHONE"` + `summary_note`.
- **`CONTACT_CONFIRMED_SUPERVISED_PORTAL` (`channel = "SUPERVISED_PORTAL"`):** Permitted **only** when a live, interactive clinician-supervised portal/telehealth/in-clinic session occurs. Must record:
  1. **Actor:** Authenticated clinical staff (`caller_user_id`, `caller_role in {"DOCTOR", "NURSE", "PHARMACIST"}` — never `ADMIN`, `LAB_TECH`, `PATIENT`, or `CAREGIVER` self-service);
  2. **Patient Identity Verification & Caregiver Eligibility Gate:** Explicit `verification_method` (`AUTHENTICATED_TELEHEALTH_VIDEO_SESSION`, `IN_CLINIC_SUPERVISED_PORTAL_SESSION`, or `VERIFIED_PORTAL_CALLBACK_CHALLENGE`) + `recipient_type` (`PATIENT` or `CAREGIVER`) + `recipient_user_id`. **A caregiver's verified contact counts ONLY when** the caregiver holds an active, unrevoked, non-expired (`expires_at IS NULL OR expires_at > NOW()`) `CaregiverAuthorization` with **`permissions == "FULL_CARE_DELEGATE"`**, `get_effective_consent_state(..., "CAREGIVER_ACCESS")` is `True` at outreach time, **and** the contact is explicitly recorded by clinical staff as a successful interactive supervised session (`APPOINTMENTS_ONLY` / `VIEW_TIMELINE` caregivers or revoked/expired delegations are rejected `HTTP 403 / 422`);
  3. **Outcome:** Explicit `outcome = "CONTACT_CONFIRMED_SUPERVISED_PORTAL"` confirming active two-way review and patient/eligible-delegate receipt of the critical result + `summary_note` (**passive portal `VIEWED` or single-click `ACKNOWLEDGED` never qualifies** and is rejected `HTTP 422`);
  4. **Immutable Audit Evidence:** Append-only `PatientContactOutreachLog` row + immutable `AuditLog` (`CRITICAL_CONTACT_SUPERVISED_PORTAL_CONFIRMED`, capturing `outreach_log_id`, `actor_user_id`, `actor_role`, `patient_id`, `pending_result_followup_id`, `verification_method`, `recipient_type`, `recipient_user_id`, `contacted_at`).

```mermaid
flowchart TD
    Result["PendingResultFollowUp Evaluated"] --> Dim1{"1. Clinical Review == CLINICIAN_REVIEWED?"}
    Dim1 -->|No| KeepOpen1["CLINICAL TASK STAYS OPEN (Even if SMS/Email Delivered)"]
    Dim1 -->|Yes| Dim2{"2. Clinical Disposition Recorded?"}
    Dim2 -->|No| KeepOpen1
    Dim2 -->|Yes| Urgency{"Result Urgency?"}

    Urgency -->|"ROUTINE / Non-Critical URGENT"| RoutineClose["ALLOW Clinical Closure -> FOLLOW_UP_COMPLETED (No Blocking Communication Gate)"]
    RoutineClose --> OutboxSub["Outbox Tracks Communication Subtask Independently (DELIVERED Closes Subtask Only; DEAD_LETTER / OPTED_OUT Logged)"]

    Urgency -->|"CRITICAL"| CritContact{"3. Auditable PatientContactOutreachLog Exists? (CONTACT_CONFIRMED_PHONE or CONTACT_CONFIRMED_SUPERVISED_PORTAL)"}
    CritContact -->|"Carrier DELIVERED or Passive Portal VIEWED/ACKNOWLEDGED Only"| BlockCrit["REJECT CLINICAL CLOSURE (409 Conflict) — Task STAYS OPEN + Escalate Nurse Phone Outreach"]
    CritContact -->|"Verified Actor + 2-ID/Session Verification + Confirmed Outcome + Immutable AuditLog"| CritClose["ALLOW PendingResultFollowUp -> FOLLOW_UP_COMPLETED + Immutable AuditLog"]
```

### 5.2 Medication Routine (`Decision 5`) & Recovery Tracker (`Policy 3`)
- **Medication Reminders (`medication_reminder_schedules`):** Strictly **`PATIENT`-owned** CRUD (`CAREGIVER` / staff write requests -> `HTTP 403`). Official Rx drug, dosage, frequency, and duration remain read-only projections from signed `PrescriptionItem` rows (`422` on mutation attempt).
- **Dose & Concern Logging (`medication_dose_logs`):** `PATIENT` records `PATIENT_CONFIRMED_*`; `FULL_CARE_DELEGATE` records `CAREGIVER_REPORTED_*` + `CaregiverActivityRecord`. Side-effect concerns escalate to `PHARMACIST` / prescribing `DOCTOR`.
- **Recovery Tracker & Configurable `SYNTHETIC_DEMO` Thresholds (`Policy 3`):**
  - Clinical questionnaires (`RecoveryQuestionnaireTemplate`) and thresholds carry explicit **`is_synthetic_demo = True`**, **`approval_status = "SYNTHETIC_DEMO_DEFAULT"`** until approved by specialty department heads.
  - Seeded defaults: **`15 minutes`** unacknowledged urgent staff SLA, **`4 hours`** moderate clinical review (`CLINICAL_REVIEW_NEEDED`), **`24 hours`** routine clarification.
  - **Immediate Emergency Bypass:** Whenever any emergency symptom threshold or Companion acute red-flag keyword triggers, the system executes **immediate synchronous fail-safe handling without waiting for an SLA timer or notification worker**, rendering the organization's configured **`HospitalEmergencyProfile` alert** (or the fail-visible safe ED/EMS directive if unavailable) and generating an immediate `CRITICAL` `SafetySurveillanceAlert` + Sentinel escalation — a 15-minute staff SLA timer measures unacknowledged staff responsiveness and **never delays patient emergency direction**.

---

## 6. Database Evaluation, Zero-Duplication Map & Schema Architecture

### 6.1 Deduplication Audit Against Phase 3.1 (`36` Existing Tables in `all_models.py`)

| Concept | Existing Table(s) | Phase 4 Blueprint Action |
| :--- | :--- | :--- |
| **`CaregiverAuthorization`** | `caregiver_authorizations` (`:548`) | **EXTEND IN-PLACE (`+3` cols):** `expires_at TIMESTAMPTZ NULL`, `granted_by_user_id VARCHAR(36) NULL`, `delegation_notes TEXT NULL`. |
| **Consents** | `patient_consent_records` (`:655`) | **EXTEND IN-PLACE (`+4` cols, Strictly Append-Only):** `effective_seq BIGINT NOT NULL` (nullable during backfill), `event_action VARCHAR(20) NOT NULL`, `created_by_user_id VARCHAR(36) NULL`, `revocation_reason VARCHAR(255) NULL`; add `UNIQUE (organization_id, patient_id, consent_type, effective_seq)` + derivation index `(organization_id, patient_id, consent_type, effective_seq DESC)` + `DIGITAL_COMMUNICATION`, `LANGUAGE_TRANSLATION_ASSISTANCE`, `RECOVERY_TRACKING_REMINDERS`. |
| **Pending Result Follow-Ups** | `pending_result_follow_ups` (`:585`) | **EXTEND IN-PLACE (`+8` cols):** Add the independent dimension columns (`clinical_review_status`, `reviewed_by_user_id`, `reviewed_at`, `clinical_disposition_status`, `disposition_by_user_id`, `disposition_at`, `communication_status`, `patient_understanding_state`) while preserving existing Phase 3 columns for compatibility. |
| **Legacy Discharge Plans** | `patient_discharge_instructions` (`:565`) | **EXTEND IN-PLACE (`+1` col) & PRESERVE:** `+ understanding_status`; add versioned **`patient_instructions`** & **`patient_instruction_items`** bridged via optional unique FK `legacy_discharge_instruction_id`. |
| **Escalations** | `workflow_tasks` (`:416`), `patient_service_tickets` (`:632`) | **REUSE IN-PLACE** via bridge table **`care_escalations`** (`linked_workflow_task_id`, `linked_service_ticket_id`). |
| **Clinician Alerts / Audit** | `alert_notifications`, `audit_logs`, `hospital_events` | Keep `AlertNotification` for clinician UI, `AuditLog` for security audit; add **`caregiver_activity_records`** for caregiver provenance, **`patient_contact_outreach_logs`** for auditable phone resolution, and **`notification_outbox`** / **`notification_delivery_attempts`** for reliable delivery. |
| **Governance & Emergency Config** | None | **NEW TABLES:** **`clinical_governance_policies`**, **`hospital_emergency_profiles`** (tenant/department scoped). |

### 6.2 Entity Relationship Diagram (`4` Extended Tables + `18` New Phase 4 Tables)

```mermaid
erDiagram
    organizations ||--o{ hospital_emergency_profiles : "jurisdiction ER config"
    organizations ||--o{ clinical_governance_policies : "nurse scope & demo SLAs"

    patients ||--o| patient_communication_preferences : "patient-owned prefs & verification"
    patients ||--o{ patient_consent_records : "latest-event consent derivation"
    patients ||--o{ caregiver_authorizations : "explicit capability & expires_at"
    caregiver_authorizations ||--o{ caregiver_activity_records : "CAREGIVER_REPORTED log"

    patients ||--o{ patient_instructions : "immutable v1..vN series"
    patient_instructions ||--o| patient_instructions : "previous_version_id"
    patient_discharge_instructions ||--o| patient_instructions : "optional legacy bridge"
    patient_instructions ||--o{ patient_instruction_items : "action items"
    patient_instructions ||--o{ instruction_translations : "Author != Approver i18n"
    clinical_governance_policies ||--o{ instruction_translations : "governs nurse scope"
    patient_instructions ||--o{ patient_understanding_checks : "applicable vs N/A domains"

    patient_understanding_checks ||--o{ care_escalations : "confusion route"
    care_escalations }o--o| workflow_tasks : "Sentinel SLA task"
    care_escalations }o--o| patient_service_tickets : "Patient voice ticket"

    pending_result_follow_ups ||--o{ notification_outbox : "communication dimension"
    pending_result_follow_ups ||--o{ patient_contact_outreach_logs : "critical phone verification"
    patient_instructions ||--o{ notification_outbox : "min-PHI revision notice"
    notification_outbox ||--o{ notification_delivery_attempts : "attempts & msg IDs"
    notification_outbox ||--o{ patient_contact_outreach_logs : "DLQ manual outreach"

    prescription_items ||--o{ medication_reminder_schedules : "PATIENT-only reminders"
    prescription_items ||--o{ medication_dose_logs : "confirmed vs caregiver_reported"
    recovery_questionnaire_templates ||--o{ recovery_checkin_assignments : "SYNTHETIC_DEMO protocol"
    recovery_checkin_assignments ||--o{ recovery_checkin_submissions : "immediate ER or triage"
```

### 6.3 Core Phase 4 Schema Additions (All Timestamp Columns `DateTime(timezone=True)`)
- **Total Existing Table Extensions:** **16 columns across 4 existing tables** (`caregiver_authorizations` `+3`, `patient_consent_records` `+4` [with `effective_seq` & `event_action` backfilled before `NOT NULL`], `pending_result_follow_ups` `+8`, `patient_discharge_instructions` `+1`).
- **Total New Tables:** **18 new tables**:
  1. `patient_instructions` (`id`, `organization_id`, `patient_id`, `encounter_id`, `legacy_discharge_instruction_id` UNIQUE NULLABLE FK, `instruction_series_id`, `version_number`, `previous_version_id`, `instruction_scope`, `template_category`, `clinical_content_classification`, `status`, `applicable_domains_json`, `emergency_profile_id` FK, `responsible_department_id`, `author_user_id`, `approved_by_user_id`, `approved_by_role`, `condition_summary_plain`, `follow_up_summary`, `warning_signs_json`, `source_content_hash`, `revision_reason`, `created_at`, `effective_at`, `superseded_at`, `latest_notification_outbox_id`).
  2. `patient_instruction_items`
  3. `instruction_translations` (`authored_by_user_id`, `template_classification_status`, `target_language`, `instruction_version_number`, `source_content_hash`, `translated_content_hash`, `clinically_approved_by_user_id`, `clinically_approved_role`, `clinically_approved_at`, `dual_meaning_review_confirmed`, `reviewer_language_attestation`, `governance_policy_id`, `governance_policy_ref`, `content_validation_passed`, `preserved_tokens_json`, `review_status`, `published_by_user_id`, `published_at`; **`CHECK (clinically_approved_by_user_id IS NULL OR clinically_approved_by_user_id <> authored_by_user_id)`**).
  4. `clinical_governance_policies` (`organization_id`, `policy_code`, `nurse_allowed_categories_json`, `wound_care_requires_competency`, `nurse_competency_user_ids_json`, `urgent_sla_minutes`, `moderate_sla_hours`, `routine_sla_hours`, `is_synthetic_demo`, `clinical_board_approved_by`, `approved_at`).
  5. `hospital_emergency_profiles` (`organization_id`, `department_id`, `jurisdiction_code`, `primary_emergency_number`, `ambulance_dispatch_number`, `hospital_ed_hotline`, `er_routing_path`, `localized_emergency_banners_json`, `emergency_trigger_keywords_json`, `is_active`).
  6. `patient_understanding_checks` (tracks `VIEWED`, `ACKNOWLEDGED`, `UNDERSTANDING_CONFIRMED`, `ASSISTANCE_REQUESTED`, `CLARIFICATION_PROVIDED` + `domain_applicability_json` & `domain_responses_json` supporting `CONFIRMED_UNDERSTOOD`, `NEEDS_CLARIFICATION`, `NOT_APPLICABLE`).
  7. `care_escalations`
  8. `care_companion_interactions`
  9. `patient_communication_preferences` (`preferred_language`, `sms_enabled`, `email_enabled`, `push_enabled`, `in_app_enabled`, `quiet_hours_start`, `quiet_hours_end`, `phone_verified_at`, `email_verified_at`).
  10. `notification_outbox` (`idempotency_key` UNIQUE, `provider_idempotency_key`, `event_type`, `source_entity_type`, `source_entity_id`, `channel`, `recipient_user_id`, `deep_link_ref` [opaque UUID/path only, zero PHI/tokens], `status` [`QUEUED`, `CLAIMED`, `UNCERTAIN_RECONCILIATION_REQUIRED`, `SENT_UNCONFIRMED`, `DELIVERED`, `FAILED_RETRYABLE`, `DEAD_LETTER`, `OPTED_OUT_BLOCKED`], `subtask_status` [`OPEN`, `DELIVERY_COMPLETED`, `MANUAL_OUTREACH_COMPLETED`], `claimed_by_worker_id`, `claimed_at`, `lease_expires_at`, `attempt_count`, `max_attempts`, `next_attempt_at`, `provider_message_id`, `duplicate_risk_acknowledged`, `redacted_preview_text`, `payload_contains_phi = False`, `delivered_at`, `retention_expires_at`).
  11. `notification_delivery_attempts` (`outbox_id`, `attempt_no`, `provider_name`, `provider_message_id`, `provider_webhook_event_id` UNIQUE NULLABLE, `http_status`, `reconciliation_checked`, `reconciliation_outcome`, `outcome`, `error_code`, `redacted_response_meta`, `attempted_at`, `retention_purge_at`).
  12. `patient_contact_outreach_logs` (`organization_id`, `patient_id`, `pending_result_followup_id`, `outbox_id`, `care_escalation_id`, `channel` [`PHONE`, `SUPERVISED_PORTAL`], `caller_user_id`, `caller_role`, `recipient_type`, `recipient_user_id`, `verification_method`, `spoken_language`, `outcome` [`CONTACT_CONFIRMED_PHONE`, `CONTACT_CONFIRMED_SUPERVISED_PORTAL`, `VOICEMAIL_LEFT_DOES_NOT_CLOSE`, `NO_ANSWER`, `CALL_FAILED`, `WRONG_NUMBER`], `summary_note`, `contacted_at`).
  13. `caregiver_activity_records`
  14. `medication_reminder_schedules`
  15. `medication_dose_logs`
  16. `recovery_questionnaire_templates` (`is_synthetic_demo = True`, `approval_status = "SYNTHETIC_DEMO_DEFAULT"`, `escalations_config_json`).
  17. `recovery_checkin_assignments`
  18. `recovery_checkin_submissions`

---

## 7. API Contracts (`/api/v1/care-companion/*`)

All endpoints authenticate via `get_current_user`, verify tenant `organization_id`, validate caregiver capability sets + expiry + `get_effective_consent_state()` on every request, and write immutable `AuditLog` entries.

| Endpoint | Explicit Allowed Roles / Caregiver Enum Scope | Enforced Behavior & Safety Contracts | Codes |
| :--- | :--- | :--- | :--- |
| `POST /api/v1/care-companion/instructions` | `DOCTOR` (publish), `NURSE`/`PHARMACIST` (`DRAFT`) | Creates `v1` in `instruction_series_id`; resolves `emergency_profile_id` and validates `applicable_domains_json` against active Rx/labs; optional `legacy_discharge_instruction_id` bridge. | `201`, `403`, `422` |
| `POST /api/v1/care-companion/instructions/{series_id}/revise` | `DOCTOR` only | Requires `revision_reason`; locks active version (`FOR UPDATE`), marks `SUPERSEDED`, writes `v+1`, invalidates prior translations (`NEEDS_RE_REVIEW`), enqueues min-PHI revision notice. | `201`, `403`, `404`, `422` |
| `GET /api/v1/care-companion/patients/{patient_id}/instructions` | `PATIENT`, `CAREGIVER` (`["VIEW_TIMELINE", "FULL_CARE_DELEGATE"]` only), Staff (not `LAB_TECH`) | **Canonical Read Path:** `?lang=en&include_superseded=false`. Zero duplicate legacy cards; returns `applicable_domains_json`, `understanding_safety_state`, `previous_version_summary`, `official_english_source`, and `translated_content` only when `PUBLISHED` + hash-matched. | `200`, `403`, `404` |
| `POST /api/v1/care-companion/translations/{id}/clinical-approve` | `DOCTOR`, `PHARMACIST` (med scope), `NURSE` (verified static logistics template / policy+competency wound care only) — **`ADMIN` -> `403`** | **Enforces `current_user.id != authored_by_user_id` (`403`/`409`)**; requires qualified human review of both meanings (`dual_meaning_review_confirmed == True` + `reviewer_language_attestation`) bound to `(clinically_approved_by_user_id, instruction_version_number, target_language, source_content_hash, translated_content_hash)`; **blocks `NURSE` (`403`/`422`)** on any `UNCERTAIN_OR_UNCLASSIFIED` text or clinical/med content (scanner is blocking safeguard only, escalating uncertain text to `DOCTOR`/`PHARMACIST`); enforces `preserved_tokens_json` (`422`). | `200`, `403`, `409`, `422` |
| `POST /api/v1/care-companion/translations/{id}/publish` | `ADMIN` or non-author approving clinician | Publishes strictly `CLINICALLY_REVIEWED` rows where bound `dual_meaning_review_confirmed == True`, `clinically_approved_by_user_id` is present (`!= authored_by_user_id`), and `instruction_version_number`, `source_content_hash`, and `translated_content_hash` match the current instruction & translation (`409` on unapproved, unbound, or stale hash/version). | `200`, `403`, `409` |
| `POST /api/v1/care-companion/instructions/{id}/understanding-check` | `PATIENT` (own) or `CAREGIVER` (`VIEW_TIMELINE` clarification, `FULL_CARE_DELEGATE` `CAREGIVER_REPORTED`) | Accepts `CONFIRMED_UNDERSTOOD`, `NEEDS_CLARIFICATION`, or `NOT_APPLICABLE` per domain; validates `NOT_APPLICABLE` against clinical objects (`422`); `NEEDS_CLARIFICATION` opens `CareEscalation`. | `201`, `403`, `422` |
| `POST /api/v1/care-companion/pending-results/{id}/clinical-disposition` | `DOCTOR` only | Records `clinical_review_status = CLINICIAN_REVIEWED` and `clinical_disposition_status`. For **`ROUTINE` (and non-critical `URGENT`)**, transitions to `FOLLOW_UP_COMPLETED` immediately when clinical review + disposition are complete (communication runs asynchronously with **no blocking gate**). For **`CRITICAL`**, additionally requires auditable `PatientContactOutreachLog` (`CONTACT_CONFIRMED_PHONE` or `CONTACT_CONFIRMED_SUPERVISED_PORTAL`); otherwise returns **`409 Conflict`** and keeps clinical task open. | `200`, `403`, `409`, `422` |
| `POST /api/v1/care-companion/pending-results/{id}/outreach-log` | `DOCTOR`, `NURSE`, `PHARMACIST` (meds) | Creates append-only `PatientContactOutreachLog` capturing actor, `channel` (`PHONE` \| `SUPERVISED_PORTAL`), `recipient_type`, `recipient_user_id`, two-identifier/session `verification_method`, `spoken_language`, `outcome`, and immutable `AuditLog`. When `recipient_type == "CAREGIVER"`, verifies active, unrevoked, non-expired `FULL_CARE_DELEGATE` authorization + active `CAREGIVER_ACCESS` consent (`403`/`422` otherwise). Only `CONTACT_CONFIRMED_PHONE` or `CONTACT_CONFIRMED_SUPERVISED_PORTAL` satisfies critical contact resolution (voicemail/no-answer/passive portal `VIEWED` keeps task open). | `201`, `403`, `422` |
| `PUT/DELETE /api/v1/care-companion/patients/{id}/medications/{item_id}/reminders` | **`PATIENT` ONLY** (`403` ALL `CAREGIVER`s & staff) | Updates reminder schedules only (`422` if touching Rx dose/frequency/duration). | `200`, `403`, `422` |
| `POST /api/v1/care-companion/patients/{id}/medications/{item_id}/dose-log` | `PATIENT` (`PATIENT_CONFIRMED`) or `CAREGIVER` (`["FULL_CARE_DELEGATE"]` -> `CAREGIVER_REPORTED`) | Writes `MedicationDoseLog` + `CaregiverActivityRecord` (if caregiver); concerns open `CareEscalation`. | `201`, `403`, `422` |
| `POST /api/v1/care-companion/recovery/*` | Templates: `DOCTOR`/`NURSE`; Submit: `PATIENT` or `CAREGIVER` (`["FULL_CARE_DELEGATE"]`) | Evaluates deterministic rules; triggers **immediate synchronous fail-safe ER routing & banner** on acute symptoms without waiting for an SLA timer or notification worker (`SYNTHETIC_DEMO` SLA flags preserved; zero outbox dependency; fail-visible directive if ER profile unavailable). | `201`, `403`, `422` |
| `POST /api/v1/care-companion/patients/{id}/consents` & `/consents/revoke` | **`PATIENT` ONLY** (`403` ALL `CAREGIVER`s) | Acquires `Patient` `FOR UPDATE` lock, allocates monotonic `effective_seq`, and **inserts** one immutable `GRANT` or `REVOKE` event row (zero mutation of historical `patient_consent_records` rows); cascades `CAREGIVER_ACCESS` deactivation onto `caregiver_authorizations` on revocation. | `201`, `403` |
| `GET/PUT /api/v1/care-companion/patients/{id}/communication-preferences` | GET: `PATIENT`, `CAREGIVER` (`["VIEW_TIMELINE", "FULL_CARE_DELEGATE"]`), Staff; **PUT: `PATIENT` ONLY** (`403` ALL `CAREGIVER`s) | Enforces `DIGITAL_COMMUNICATION` derived opt-in consent and verified contact channel checks. | `200`, `403`, `422` |
| `GET/PUT /api/v1/care-companion/emergency-profile` & `/governance/policies` | Read: Authenticated Org Scope; **PUT: `ADMIN` ONLY** | Configures jurisdiction/hospital ER numbers, banners, and governance policy defaults. Missing/unavailable runtime profile emits `CRITICAL` admin alert + `CONFIGURATION_ERROR_UNAVAILABLE` (never invents numbers). | `200`, `403`, `422`, `503` |
| `POST /api/v1/care-companion/notifications/dispatch-pending`, `/dead-letter`, `/webhooks/{provider}` | Dispatch: **`ADMIN` / Service Role ONLY**; DLQ: `ADMIN`/`DOCTOR`/`NURSE`; Webhook: HMAC-verified | Claims via `SKIP LOCKED` + lease; reconciles ambiguous attempts; enforces idempotent webhook handling via unique `provider_webhook_event_id`. | `200`, `403`, `409` |

---

## 8. At-Least-Once Notification Worker Architecture & Data Protection (`Change A` + `Safeguard S6`)

```mermaid
flowchart LR
    ClinicalEvent["PendingResult / Escalation / Instruction v+1"] --> MinPhi["Build Non-PHI Generic Alert Prompt + Portal Ref (Pre-Check Derived Consent & Contact Verified)"]
    MinPhi --> Enqueue["Insert notification_outbox (Status = QUEUED, Unique idempotency_key) in DB Tx"]

    subgraph Dispatcher ["In-Process Dispatcher (Asyncio Lifecycle + Admin /dispatch-pending)"]
        Claim["Claim Transaction: FOR UPDATE SKIP LOCKED Set CLAIMED + lease_expires_at"] --> PreSend{"Re-Check Consent Opt-In & Caregiver Active?"}
        PreSend -->|Revoked / Opted Out| OptOut["Mark OPTED_OUT_BLOCKED -> Task STAYS OPEN"]
        PreSend -->|Valid| Adapter["Call Provider Adapter w/ Bounded Timeout <=10s + provider_idempotency_key"]
        Adapter --> RecordAttempt["Persist notification_delivery_attempts + provider_message_id"]
        RecordAttempt -->|"Crash Before Commit / Timeout"| StaleSweep["Lease Expires -> UNCERTAIN_RECONCILIATION_REQUIRED"]
        StaleSweep --> Reconcile{"Adapter Supports Status Lookup?"}
        Reconcile -->|"Yes & Provider Shows Accepted/Delivered"| Reconciled["Sync DELIVERED / SENT_UNCONFIRMED (No Duplicate Resend)"]
        Reconcile -->|"Not Found or Provider Lacks Lookup"| Retry["At-Least-Once Retry w/ Bounded Backoff (Log duplicate_risk_acknowledged if No Provider Lookup)"]
        RecordAttempt -->|"Transient Fail < Max"| Retry
        RecordAttempt -->|"Max Retries / Hard Bounce"| DeadLetter["Mark DEAD_LETTER -> Task STAYS OPEN + Escalate Nurse Outreach"]
        Webhook["Idempotent HMAC Webhook (Unique provider_webhook_event_id)"] -->|"DELIVERED"| Delivered["Mark Outbox DELIVERED (Closes ROUTINE Comm Subtask ONLY; Never Closes Clinical Task)"]
    end
```

### 8.1 Corrected Delivery Guarantees & Recovery Semantics (`Change A`)
1. **Explicit At-Least-Once Semantics (Zero False Exactly-Once Claims):** PostgreSQL `FOR UPDATE SKIP LOCKED` prevents simultaneous database worker claims within MediVora, **not** duplicate external transmission if a worker crashes after an SMS/Push HTTP call succeeds externally and before committing in Postgres. MediVora guarantees **at-least-once external delivery with duplicate reduction**.
2. **Duplicate Reduction Controls:**
   - **Provider-Side Idempotency Keys:** Generate and pass deterministic `provider_idempotency_key` (`sha256` per logical outbox item) to SMS/Email/Push providers wherever supported; document `duplicate_risk_acknowledged = True` for fallback adapters lacking provider idempotency APIs.
   - **Persist Provider Message IDs & Attempt Logs:** Every attempt records `notification_delivery_attempts` (`attempt_no`, `provider_message_id`, normalized outcome, timestamp).
   - **Lease Renewal, Bounded Timeouts & Reconcile-Before-Retry:** Claims use short lock commits (`lease_expires_at = NOW() + 60s`), renew leases for sustained operations, enforce `<= 10s` network timeouts, and transition timed-out claims to `UNCERTAIN_RECONCILIATION_REQUIRED`. Before scheduling another external send, workers invoke `adapter.reconcile_status(provider_message_id, provider_idempotency_key)` where supported.
   - **Idempotent Monotonic Webhooks:** Deduplicate webhooks by unique `(provider_name, provider_webhook_event_id)` and forbid backwards state transitions (`DELIVERED` never regresses).
   - **Worker Extraction Path:** Disabling the in-process loop flag lets dedicated Celery/ARQ/Cloud Run workers drain `NotificationOutboxDispatcher` directly without schema changes.

### 8.2 Notification Privacy, Deep-Link Security, Encryption & Retention Controls (`Safeguard S6`)
- **Zero PHI in SMS & Web Push Payloads:** SMS/Push messages **never** contain diagnoses, lab analyte names/values, medication names, dosages, or encounter specifics; they send only a generic hospital identifier and an opaque portal reference (e.g., `"MediVora Hospital: Important care team update available. Review in your portal or contact reception."`).
- **Deep-Link Security (Zero PHI, Zero Auth Tokens, Mandatory Server Authorization):**
  - Notification links use **opaque, PHI-free, token-free URLs** (e.g., `https://<hospital-domain>/my-journey?notice_ref=<opaque_uuid>` or `/caregiver?notice_ref=<opaque_uuid>`).
  - Links must **never** embed patient names, MRNs, diagnoses, medications, lab names/values, bearer JWTs, refresh tokens, API keys, or auto-login / magic-login credentials in URL paths or query strings.
  - Opening any deep link **always** requires normal session authentication (`/login` redirect if unauthenticated) followed by full server-side `get_current_user`, tenant `organization_id`, caregiver capability/expiry, and `get_effective_consent_state()` authorization before returning any data.
- **Transport & Secret Encryption:** TLS 1.2+ required for provider calls and HMAC webhooks; provider tokens/keys stored outside source in environment/KMS secrets; `redacted_preview_text` strips sensitive references before audit logging.
- **Recipient Verification & Pre-Dispatch Re-Check:** Verify phone/email (`phone_verified_at` / `email_verified_at`) before SMS/Email channel enablement, check `get_effective_consent_state(..., "DIGITAL_COMMUNICATION")` + caregiver revocation inside pre-send guard so revoked users/caregivers are blocked immediately prior to network dispatch.
- **Retention:** Transient provider delivery logs purge sensitive transport metadata on a configurable schedule (`SYNTHETIC_DEMO` default: 90 days) while preserving clinical follow-up and audit records permanently per hospital policy.

---

## 9. Screen-by-Screen UI Route Boundaries (`Decision 3`)

| Route | Exclusive UI & API Guard | Phase 4 UI Elements & Safety Controls |
| :--- | :--- | :--- |
| **`/my-journey`** | **`PATIENT` ONLY** | Canonical Care Plan (`Updated vN — Revision Reason` + archived `SUPERSEDED` drawer); Official English + `PUBLISHED` Translation cards; 5-state comprehension timeline supporting `NOT_APPLICABLE` domains; **patient-exclusive** Medication Reminders, Consents, Communication Preferences, and Caregiver Delegation controls; configured Hospital Emergency Banner. |
| **`/caregiver`** | **`CAREGIVER` ONLY** | Delegated Patient Selector with exact permission scope badge (`APPOINTMENTS_ONLY` / `VIEW_TIMELINE` / `FULL_CARE_DELEGATE`) & expiry timer; allowed capability views only (`FULL_CARE_DELEGATE` clearly labeled `Caregiver-Reported Assistance`); disabled/locked patient-only controls cleanly annotated. |
| **`/patients/:id`** | **Clinical Staff (`DOCTOR`, `NURSE`, `PHARMACIST`, `ADMIN` scoped)** | **"Phase 4 Care Companion & Safe Patient Preview"** tab: versioned instruction author/reviser, live Patient Portal Preview (replaces staff visits to `/my-journey`), Translation Governance Queue enforcing `Author != Approver` & content-scope badge (`Admin Publish Only`), separate **Clinical Review + Disposition** vs **Communication Outreach Status** panel for `PendingResultFollowUp`. |
| **`/sentinel/operations`** | **Ops Staff (`ADMIN`, `DOCTOR`, `NURSE`)** | Dead-Letter & `CRITICAL` Unreached Patient Outreach Queue featuring mandatory **`PatientContactOutreachLog`** phone-resolution workflow (identity verification + spoken language + verified outcome), SLA operational monitors (`SYNTHETIC_DEMO` tagged), and immediate synchronous acute ER escalation banners. |

---

## 10. Failure, Fallback & Emergency Scenarios

| Scenario | Trigger | Enforced System Behavior |
| :--- | :--- | :--- |
| **1. Worker Crashes After External SMS Succeeds Before DB Commit** | Process killed mid-attempt; `lease_expires_at < NOW()` | Stale sweep moves claim -> `UNCERTAIN_RECONCILIATION_REQUIRED`; worker calls provider lookup by `provider_idempotency_key`/`provider_message_id` before retry (`reconcile_status` syncs delivery without resend if supported; otherwise retries under documented at-least-once policy). |
| **2. Routine Lab SMS Webhook Marks `DELIVERED` Before/After Doctor Reviews** | Carrier returns `DELIVERED` on a `ROUTINE` result | `notification_outbox.subtask_status = DELIVERY_COMPLETED` and `communication_status = CHANNEL_DELIVERED`. While `clinical_review_status == RESULT_RECEIVED_UNREVIEWED`, `PendingResultFollowUp` stays OPEN; once Doctor records `CLINICIAN_REVIEWED` + disposition, `PendingResultFollowUp` closes cleanly with **zero blocking communication gate** even if outbox delivery is still pending or `DEAD_LETTER`. |
| **3. Critical Lab SMS `DELIVERED` + Patient Clicks `VIEWED`/`ACKNOWLEDGED`** | Critical abnormal lab opened in portal (`VIEWED`) without clinical disposition & verified contact resolution | `PendingResultFollowUp` clinical closure returns **`409 Conflict`** unless Doctor recorded `CLINICIAN_REVIEWED` + disposition **AND** auditable `PatientContactOutreachLog` (`CONTACT_CONFIRMED_PHONE` or `CONTACT_CONFIRMED_SUPERVISED_PORTAL` with verified staff actor, 2-ID/session verification, active `FULL_CARE_DELEGATE` + `CAREGIVER_ACCESS` consent if caregiver-contacted, outcome, and immutable `AuditLog`) exists. |
| **4. Translation Author Self-Approval / Nurse Approves Clinical or Uncertain Text** | Same clinician calls `/clinical-approve`, OR `NURSE` approves `"Take Metformin 500 mg"` under `FOLLOW_UP_LOGISTICS`, OR text is `UNCERTAIN_OR_UNCLASSIFIED` / custom free-text | Rejected **`HTTP 403 / 422`** (`Conflict of duty: author cannot self-approve` / `Clinical, medication, or uncertain/unclassified content requires DOCTOR or PHARMACIST`). Scanner acts as blocking safeguard only; bound qualified human dual-meaning review required. |
| **5. Patient Has Zero Prescriptions During Routine OPD Visit** | `PatientInstruction` has `prescription_items == []` | `MEDICATIONS` marked `NOT_APPLICABLE` cleanly; patient confirms all `REQUIRED` domains and reaches `UNDERSTANDING_CONFIRMED` without false failure. |
| **6. Caregiver / Digital Consent Revoked After Earlier Historical Grant** | Patient granted `CAREGIVER_ACCESS` at `seq=1`, revoked at `seq=2` under `Patient` `FOR UPDATE` lock | Revocation **appends** a new immutable `REVOKE` row (`seq=2`, `granted=False, revoked_at=T1`) **without mutating** the `seq=1` historical grant row; `get_effective_consent_state()` inspects `ORDER BY effective_seq DESC LIMIT 1` -> `DENIED` (`403`), so `seq=1` can never reactivate consent. |
| **7. Acute Chest Pain Reported (Normal Profile vs Missing/Unavailable Profile)** | Red-flag keyword or acute recovery answer submitted in any locale (e.g., Tamil) | **Immediate synchronous fail-safe emergency intercept without waiting for an SLA timer or notification worker** executes with **zero dependency on SMS, push, or `notification_outbox`**, opening an immediate `CRITICAL` `SafetySurveillanceAlert`. If `HospitalEmergencyProfile` is active, displays configured org/dept numbers & ER path; if missing or unavailable at runtime, **never invents fallback numbers**, emits `CRITICAL` admin alert (`EMERGENCY_PROFILE_UNAVAILABLE`), and displays a static local ED/EMS care directive. |

---

## 11. Implementation Roadmap & Mandatory Acceptance Test Matrix

### 11.1 Phased Execution Plan (On Authorization Only)
- **Phase 4A — Schema, Migrations & Core Guarantees:** Add `16` columns across `4` existing tables (`patient_consent_records` `+4` with deterministic `effective_seq` backfill using `id ASC` tie-breaker before `NOT NULL` + `UNIQUE`) + `18` new tables (`TIMESTAMPTZ` across 100% columns; `alembic upgrade head` x2 + `alembic check` `exit 0`); strictly append-only consent ledger under `Patient` `FOR UPDATE` lock; configurable `HospitalEmergencyProfile` (with fail-visible runtime fallback & zero invented numbers) & `ClinicalGovernancePolicy`; `FOR UPDATE SKIP LOCKED` + lease + reconcile-before-retry + idempotent webhook outbox worker; min-PHI notification templates and PHI-free/token-free deep links.
- **Phase 4B — Instruction Versioning, Split Translation & 4-Dimension Closure:** Canonical legacy bridge read path; versioned `v+1` revisions; `Author != Approver` + verified-template/uncertainty escalation + bound qualified human dual-meaning review; `NOT_APPLICABLE` understanding domain check; 4-dimension `PendingResultFollowUp` closure gate (no routine blocking gate; strict `CRITICAL` contact evidence) + `PatientContactOutreachLog`.
- **Phase 4C — Medication Routine, Caregiver Capability Matrix & Recovery:** Explicit `CAREGIVER_CAPABILITY_MATRIX` (`APPOINTMENTS_ONLY`, `VIEW_TIMELINE`, `FULL_CARE_DELEGATE`), `PATIENT`-only reminder CRUD, attributed dose/recovery logs, immediate synchronous fail-safe emergency escalation + `SYNTHETIC_DEMO` threshold flags.
- **Phase 4D — Controlled Multilingual Companion:** 7-locale reviewed static templates + glossaries, configured jurisdiction emergency banners, unreviewed escalation, zero SOAP leakage.
- **Phase 4E — UI Routes, Bundle Split & Full Regression:** React `/my-journey`, `/caregiver`, `/patients/:id`, `/sentinel/operations`, `npm run build` (`< 150 kB` entry), full pytest regression, Playwright desktop + mobile `375x812` E2E verification.

### 11.2 Mandatory Phase 4 Verification Tests
1. **At-Least-Once Crash & Reconciliation Test:** Simulated post-send crash expires lease -> stale recovery triggers reconcile-before-retry; idempotent duplicate webhooks (`provider_webhook_event_id`) process once cleanly; duplicate-risk fallback logged when lookup unavailable.
2. **4-Dimension Follow-Up Closure Tests (Routine vs Critical + Evidence):** `ROUTINE` `DELIVERED` completes delivery subtask while leaving `PendingResultFollowUp` open without clinical disposition, and once `CLINICIAN_REVIEWED` + disposition are recorded, `ROUTINE` closes cleanly **even without** carrier `DELIVERED`; `CRITICAL` task blocks closure (`409`) on `DELIVERED`/`VIEWED`/`ACKNOWLEDGED` alone and closes only after clinician review + disposition + `CONTACT_CONFIRMED_PHONE` or `CONTACT_CONFIRMED_SUPERVISED_PORTAL` (verifying staff actor, identity verification method, active `FULL_CARE_DELEGATE` + `CAREGIVER_ACCESS` consent if caregiver-contacted, explicit interactive outcome, and immutable `AuditLog`; passive caregiver/patient portal `VIEWED` rejected).
3. **Translation Author/Approver, Uncertainty & Bound Dual-Review Tests:** Self-approval returns `403/409`; `ADMIN` clinical approval returns `403`; `NURSE` blocked (`403/422`) on clinical/med content OR `UNCERTAIN_OR_UNCLASSIFIED`/free-text edits (confirming scanner is blocking only and uncertain text escalates to `DOCTOR`/`PHARMACIST`); `STANDARDIZED_WOUND_CARE` requires active policy + competency scope; approval requires bound `(clinically_approved_by_user_id, instruction_version_number, target_language, source_content_hash, translated_content_hash)` + `reviewer_language_attestation`, and editing instruction or translation invalidates approval (`409` on `/publish`); altered `500 mg` token raises `422`.
4. **Explicit Caregiver, Append-Only Consent, Concurrency & Backfill Tests:** `APPOINTMENTS_ONLY`, `VIEW_TIMELINE`, and `FULL_CARE_DELEGATE` match exact table capabilities without `+` leakage; revocation appends a new `REVOKE` event **with zero mutation of prior `GRANT` rows**; concurrent `GRANT`/`REVOKE` calls serialize via `Patient` `FOR UPDATE` lock with strictly monotonic `effective_seq` (including first-event phantom-race prevention); migration backfill uses `id ASC` tie-breaker on identical timestamps and preserves legacy revoked-grant meaning (`granted=True, revoked_at!=NULL` -> `REVOKE` / `False`); unconsented `DIGITAL_COMMUNICATION` fails closed; expired `expires_at` returns `403` on the very next call.
5. **Understanding Applicability & Legacy Bridge Tests:** Bridged discharge record renders once (0 duplicates); `NOT_APPLICABLE` domain allowed when Rx/labs absent and blocked (`422`) when active; `UNDERSTANDING_CONFIRMED` succeeds cleanly.
6. **Configurable Emergency Resilience, Zero Outbox Dependency & Deep-Link Security Tests:** Organization-configured ER numbers render dynamically (0 hardcoded/invented numbers); missing/unavailable runtime `HospitalEmergencyProfile` produces visible admin alert (`EMERGENCY_PROFILE_UNAVAILABLE`) + safe number-free ED/EMS directive; emergency triggers execute via immediate synchronous fail-safe handling without waiting for an SLA timer or notification worker even when outbox/SMS/push is disabled or failing; SMS/Push payloads and deep-link URLs contain zero PHI and zero bearer/auth tokens and enforce normal auth + server-side RBAC on click.
7. **Full Regression & Route Separation E2E:** Zero regressions across existing `57` backend pytest tests and updated desktop/mobile `375x812` Playwright tests.

---

## 12. Approval Status & Pre-Implementation Checklist

- **Architecture Review Status:** **CORRECTIVE REVISION `v1.3.1-final-implementation-review` — AWAITING FINAL GO/NO-GO REVIEW FOR PHASE 4A**
- **Implementation Hold:** **ACTIVE** until explicit user authorization for **Phase 4A**. Zero application files, ORM models, tests, or Alembic migrations have been altered in this revision.
- **Clinical Governance Boundary Reminder:** All seeded recovery protocols (`RecoveryQuestionnaireTemplate`) and default SLA timers (`15m` / `4h` / `24h`) remain explicitly tagged **`SYNTHETIC_DEMO`** and require specialty hospital board sign-off before live clinical deployment.
