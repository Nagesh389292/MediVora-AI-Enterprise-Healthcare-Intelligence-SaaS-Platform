# MediVora AI — Phase 6E Healthcare Interoperability Architecture

> [!IMPORTANT]
> **Scope, Licensing & Certification Boundaries:**
> 1. **Non-Live Gateway Scope:** All FHIR R4, HL7 v2, SMART on FHIR, and ABDM readiness endpoints operate in **`SYNTHETIC_WORKFLOW_VALIDATION_ONLY`** (`ABDM_MODE=SYNTHETIC_READINESS_ONLY`). Zero live hospital MLLP connections, external HIE feeds, or NHA ABDM sandbox/production gateways are connected.
> 2. **Authoritative ORM Projection:** FHIR R4 resources project directly from existing PostgreSQL clinical & governance tables (`patients`, `encounters`, `vital_signs`, `lab_orders`, `lab_results`, `conditions`, `prescriptions`, `allergies`, `appointments`, `surgical_cases`, `patient_instructions`, `patient_consent_records`, `clinical_followup_evidence_records`, `audit_logs`) — zero duplicate EHR clinical databases are created.
> 3. **Terminology License Boundary:** MediVora ships a bounded, curated subset of LOINC, SNOMED CT, and ICD-10 reference codes for validation only. Bulk SNOMED CT distribution requires an institutional SNOMED International affiliate / NRC India license.

---

## 1. Interoperability Architecture & Data Flow

```mermaid
flowchart LR
    Ext["External EMR / SMART App / HL7 Feed"] -->|"HTTPS + SMART OIDC (RS256/ES256)"| Smart["SMART Scope & Tenant Guard<br/>(auth/smart.py)"]
    Ext -->|"HL7 v2 ER7 (ADT / ORU)"| HL7P["HL7 v2 Parser & Validator<br/>(hl7/parser.py)"]
    Smart -->|"Tenant RLS + Consent Check"| FHIR["FHIR R4 Facade & Bundle Engine<br/>(api/v1/fhir.py, fhir/bundle_service.py)"]
    HL7P -->|"MSH-10 Idempotency + DLQ"| HL7S["HL7 Ingestion & Replay Service<br/>(hl7/ingestion_service.py)"]
    FHIR -->|"Mappers + Crosswalk"| Term["Curated Terminology Service<br/>(terminology/catalog.py, service.py)"]
    HL7S --> Term
    FHIR -->|"Read/Write"| PG["Authoritative PostgreSQL Clinical Tables<br/>+ fhir_resource_versions + interoperability_message_events"]
    HL7S -->|"Upsert + ACK/NACK"| PG
```

---

## 2. Implemented Subsystems & Capabilities

### 2.1 FHIR R4 Facade & Supported Resource Projections (`15` Resource Types)
- **Modules:** [`api/v1/fhir.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/api/v1/fhir.py), [`fhir/mappers.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/interoperability/fhir/mappers.py), [`fhir/bundle_service.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/interoperability/fhir/bundle_service.py)
- **Discovery:** `GET /api/v1/fhir/metadata` returns an unauthenticated FHIR R4 `CapabilityStatement` (`4.0.1`) declaring supported resources, search parameters, SMART OAuth URIs, and honest ORM mapping limitations.
- **Supported Read / Search / History Projections (`15`):** `Patient`, `Practitioner`, `Organization`, `Encounter`, `Observation` (vital signs & lab results), `Condition`, `DiagnosticReport`, `MedicationRequest`, `AllergyIntolerance`, `Appointment`, `Procedure` (strictly projected from `surgical_cases`), `CarePlan` (from `patient_instructions`), `Consent` (from `patient_consent_records`), `Provenance` (from `clinical_followup_evidence_records` and `audit_logs`), and `AuditEvent` (from `audit_logs`).
- **Versioning & Optimistic Locking:** `ETag: W/"<version>"` headers backed by `fhir_resource_versions`, `If-Match` concurrency checks returning HTTP `412` `OperationOutcome` on stale writes, and `/_history` Bundles.
- **Bundles:** `POST /api/v1/fhir` and `POST /api/v1/fhir/Bundle` support atomic `transaction` Bundles (nested savepoint rollback on any failure) and `batch` Bundles (per-entry `OperationOutcome` isolation).

### 2.2 SMART on FHIR & Consent Enforcement
- **Module:** [`auth/smart.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/interoperability/auth/smart.py)
- **Dual Authentication Modes:**
  1. Internal MediVora HS256 bearer JWT deriving conservative SMART scopes from `User.role`.
  2. External SMART OAuth2/OIDC asymmetric bearer JWT (`RS256..ES384` with `kid`) validated fail-closed via `InstitutionalIdPValidator`, requiring active tenant `organization_id` membership and explicit SMART scopes (`system|user|patient/<Resource>.<read|write|*>`).
- **Consent & Delegation:** `PATIENT` and `CAREGIVER` access honors `CaregiverAuthorization` scopes; external `SMART_OIDC` reads fail closed (`403 OperationOutcome`) when `DATA_SHARING_PASSPORT` is revoked.

### 2.3 HL7 v2 ER7 Ingestion, Idempotency & DLQ Replay
- **Modules:** [`hl7/parser.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/interoperability/hl7/parser.py), [`hl7/ingestion_service.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/interoperability/hl7/ingestion_service.py), [`api/v1/interoperability.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/api/v1/interoperability.py)
- **Supported Messages:** `ADT^A01`, `ADT^A02`, `ADT^A03`, `ADT^A04`, `ADT^A08`, and `ORU^R01` with `MSA|AA` ACK and `MSA|AE`/`AR` NACK responses.
- **Idempotency & DLQ:** `(organization_id, protocol, external_message_id)` uniqueness prevents duplicate ingestion (`DUPLICATE_SKIPPED`). Repeated failures reaching `HL7_MAX_RETRIES` (`3`) transition to `DEAD_LETTER` and support audited operator replay via `POST /api/v1/interoperability/events/{event_id}/replay`.

### 2.4 Curated Clinical Terminology & ABDM Readiness
- **Modules:** [`terminology/catalog.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/interoperability/terminology/catalog.py), [`terminology/service.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/interoperability/terminology/service.py)
- **Crosswalk Provenance:** Curated LOINC, SNOMED CT, and ICD-10 subset preserving `original_code` and `original_text`, returning `UNMAPPED` on unknown concepts and `AMBIGUOUS` (with candidate alternatives) on underspecified terms.
- **Governance Schema:** [`c3d4e5f6a7b8_phase6e_healthcare_interoperability.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/migrations/versions/c3d4e5f6a7b8_phase6e_healthcare_interoperability.py) creates 5 tenant-isolated tables with PostgreSQL `RESTRICTIVE` RLS policies (`integration_endpoints`, `external_identifier_mappings`, `interoperability_message_events`, `fhir_resource_versions`, `terminology_mapping_records`).
