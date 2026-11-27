# MediVora AI — Phase 4 Caregiver and Family Access Ecosystem Implementation Report
## Complete Care Companion Ecosystem — Task 3 Final Verification & Security Acceptance

**Document Version:** `v1.3.0-phase4-task3-final-verification-accepted`  
**Identity:** `PHASE 4 — COMPLETE CARE COMPANION ECOSYSTEM`  
**Task Identifier:** `TASK 3 — CAREGIVER AND FAMILY ACCESS ECOSYSTEM (FINAL VERIFICATION & ACCEPTANCE)`  
**Date:** November 15, 2026  
**Status:** **TASK 3 FINAL ACCEPTANCE VERIFIED (STRICT STOP POINT REACHED — DO NOT COMMENCE TASK 4)**  

---

## 1. Executive Summary & Verification Scorecard

Under the single unified **Phase 4: Complete Care Companion Ecosystem** project identity (with strictly zero phase subdivisions), **Task 3: Caregiver and Family Access Ecosystem** has completed an exhaustive, rigorous verification and hardening pass addressing all clinical governance and security review directives:

1. **Real Email Delivery Verification:** Differentiated outbox queueing from mailbox delivery. Added an explicit `EMAIL_PROVIDER` setting (`unconfigured` default, `mock`, `console`, `smtp`). An unconfigured provider fails safely with `503 Service Unavailable` (`EMAIL_PROVIDER_UNCONFIGURED`) without falsely claiming delivery. Challenge payloads contain zero PHI, and plaintext codes are never logged to application logs.
2. **Fail-Safe Response Schema Defaults:** Removed unsafe `True` defaults from `CaregiverAuthorizationResponse`, `CaregiverClaimInvitationResponse`, and `CaregiverResendVerificationResponse`. Models now default `verification_challenge_dispatched: False` and `email_ownership_verified: False`, deriving their values strictly from persisted, verified server state.
3. **Hardened Verification-Code Storage:** Replaced plain SHA-256 with a server-secret keyed HMAC (`hmac.new(SECRET_KEY, f"caregiver_challenge:{auth_id}:{code}", sha256)`). Comparison is strictly constant-time via `hmac.compare_digest()`. Enforced a strict 5-attempt limit per challenge code, a 10-attempt cumulative limit across all resends, a maximum of 3 resends, and permanent lockout on breach.
4. **Transactional & Concurrency Verification:** Eliminated race conditions using database transactions, PostgreSQL row locks (`with_for_update()`), `session.expire_all()`, and `.execution_options(populate_existing=True)`. Verified under concurrent conditions: simultaneous claims (exactly one succeeds, one rejected with 400), simultaneous claims using the same challenge, concurrent resends (strictly serialized, `resend_count=2`), claim racing against patient revocation (fails closed with 403), and challenge expiration during claim (rejected with 400).

### Security Acceptance Scorecard

| Security Review Area | Threat Vector / Directives Addressed | Architectural & Technical Implementation | Test Evidence | Acceptance Status |
| :--- | :--- | :--- | :---: | :---: |
| **1. Real Email Delivery Verification** | Conflating outbox records with mailbox ownership; missing provider claiming successful delivery; PHI or credential leaks in logs. | `NotificationAdapter` abstraction with `UnconfiguredNotificationAdapter`, `MockNotificationAdapter`, and `SMTPNotificationAdapter`. Default `EMAIL_PROVIDER="unconfigured"` records delivery failure safely (`503`, `EMAIL_PROVIDER_UNCONFIGURED`). Zero PHI in notification payload; plaintext OTP codes strictly omitted from standard logs. Production delivery status honestly documented. | `test_email_delivery_unconfigured_provider_records_accurate_failure`, `test_email_delivery_configured_mock_provider_records_accurate_delivered_attempt` | **VERIFIED & ACCEPTED** |
| **2. Response Schema Fail-Safe Defaults** | Pydantic response models defaulting security flags (`verification_challenge_dispatched`, `email_ownership_verified`) to `True`. | Pydantic schemas updated in `care_companion.py` to default `False`. Values are populated strictly from verified database state or live provider dispatch status. | `test_response_schema_defaults_fail_safe_on_omitted_values` | **VERIFIED & ACCEPTED** |
| **3. Hardened Keyed HMAC Storage** | Rainbow-table / dictionary precomputation attacks against 6-digit PIN hashes; resetting failed attempts via resend. | Verification code hashed via server-secret keyed HMAC-SHA256 (`caregiver_challenge:{auth_id}:{code}`) using `settings.SECRET_KEY`. Evaluated via `hmac.compare_digest()`. Enforced max 3 resends, max 5 attempts per code, max 10 cumulative attempts across resends, and permanent lockout. | `test_hmac_protection_and_resend_rate_limit_lockout` | **VERIFIED & ACCEPTED** |
| **4. Concurrency & Transactional Atomicity** | Two simultaneous claims consuming the same invitation; simultaneous claims using the same challenge; concurrent resends; claim racing against patient revocation. | Row-level locking (`with_for_update()`) with `session.expire_all()` and `.execution_options(populate_existing=True)`. Guarantees exactly one claim succeeds (`[200, 400]`), concurrent resends serialize (`resend_count=2`), and revocation in-flight fails closed. | 5 dedicated concurrency tests (`test_concurrency_1` through `test_concurrency_5`) passed | **VERIFIED & ACCEPTED** |
| **5. Cryptographic Invitation Lifecycle** | Token forgery, replay attacks, stale/expired invitations, patient self-invitation. | 32-byte URL-safe cryptographic token (`secrets.token_urlsafe(32)`), SHA-256 hashed in database metadata; 48-hour hard expiration; single-use token consumption; revocation lockout (403); non-self-invitation and non-self-claim enforced on server. | 10 dedicated invitation lifecycle tests (Tests 1–10) passed | **VERIFIED & ACCEPTED** |
| **6. Relationship Label vs Legal Authority** | Mistaking descriptive familial labels (`GUARDIAN`) for legal decision-making authority or power of attorney. | Relationship label strictly descriptive metadata; returns `legal_authority_verified=False` across all APIs; caregivers (including `GUARDIAN`) forbidden from modifying patient consent (403), creating/modifying prescriptions (403), or approving instructions (403). | `test_relationship_label_metadata_boundary_and_guardian_non_authority` passed | **VERIFIED & ACCEPTED** |
| **7. Backend Capability Enforcement** | Direct API bypass of UI controls by low-privilege caregivers. | Capability scoping enforced on every protected endpoint: `APPOINTMENTS_ONLY` cannot retrieve instructions, reminders, or adherence/doses (403); `VIEW_TIMELINE` cannot log doses (403); revoked caregivers blocked everywhere with 403; cross-patient IDOR and cross-tenant access blocked. | `test_backend_capability_enforcement_direct_api_calls` passed | **VERIFIED & ACCEPTED** |
| **8. Audit Trail Integrity** | Client fabrication of transactional audit events via `/activity` endpoint. | `POST /caregivers/{patient_id}/activity` strictly whitelists client telemetry (`UI_NAVIGATION`, `UI_TAB_SWITCH`, `PORTAL_SESSION_HEARTBEAT`); transactional events rejected with HTTP 422; server automatically generates audit logs from actual operations (`VIEW_PATIENT_SUMMARY`, `LOG_MEDICATION_DOSE`, `CLAIM_INVITATION`) with `event_origin="SERVER_AUTOMATIC"`. | `test_caregiver_audit_trail_server_generation_and_client_restriction` passed | **VERIFIED & ACCEPTED** |
| **9. Revocation & Session Consistency** | Stale session access via existing JWTs, multiple tabs, cached responses. | Live database check on every request against latest sequence in `patient_consent_records` and `caregiver_authorizations.is_active`; immediate revocation takes effect on the next millisecond API call; frontend catches 403 and clears all dependent data, rendering safe fail-closed banner. | `test_revocation_session_consistency_and_consent_suspension` passed | **VERIFIED & ACCEPTED** |
| **10. Medication Assistance Integrity** | Overwriting patient-confirmed medication adherence, clinical ingestion claims. | Server-derived `attribution_source="CAREGIVER_REPORTED"`; Patient-Confirmed Supremacy prevents caregiver reports from overwriting patient-confirmed records (400); 5-minute idempotency deduplication; zero order alteration; observational disclaimer prominent. | `test_medication_assistance_integrity_and_patient_supremacy` passed | **VERIFIED & ACCEPTED** |

---

## 2. Technical Implementation of Final Verifications

### 2.1 Real Email Delivery Provider & Safe Failure Handling
1. **Provider Configuration:**  
   In `backend/app/core/config.py`, added:
   ```python
   EMAIL_PROVIDER: str = "unconfigured"  # Options: unconfigured, mock, console, smtp
   SMTP_HOST: Optional[str] = None
   SMTP_PORT: int = 587
   SMTP_USER: Optional[str] = None
   SMTP_PASSWORD: Optional[str] = None
   SMTP_USE_TLS: bool = True
   EMAIL_FROM_ADDRESS: str = "no-reply@medivora.ai"
   ```
2. **Notification Adapter Abstraction:**  
   In `backend/app/services/notification_worker.py`:
   - `UnconfiguredNotificationAdapter`: When `EMAIL_PROVIDER="unconfigured"` (the default), attempts to dispatch return `NotificationDispatchResult(success=False, error_code="EMAIL_PROVIDER_UNCONFIGURED", provider_status_code=503)`. The outbox record transitions to `FAILED`, recording an honest failure attempt.
   - `MockNotificationAdapter`: Used in integration testing; simulates successful delivery without external network requests (`success=True, provider_status_code=200`).
   - `SMTPNotificationAdapter`: Dispatches actual RFC 5322 emails over TLS when SMTP host/credentials are supplied in production.
3. **Challenge Payload Security & Privacy:**  
   - Payloads contain zero PHI: recipient address, 6-digit code, generic instructions, and expiration.
   - Plaintext verification codes and tokens are strictly suppressed from standard application loggers (`logger.info`). Logs record only `authorization_id`, event type, and dispatch status.

### 2.2 Response Schema Fail-Safe Defaults
In `backend/app/schemas/care_companion.py`:
- `CaregiverAuthorizationResponse`: Changed `verification_challenge_dispatched: bool = False` (was `True`).
- `CaregiverClaimInvitationResponse`: Changed `email_ownership_verified: bool = False` (was `True`).
- `CaregiverResendVerificationResponse`: Changed `verification_challenge_dispatched: bool = False` (was `True`).
When an object is instantiated without explicit dispatch evidence, it safely defaults to `False`. When an invitation is created, `verification_challenge_dispatched` is populated from `CareCompanionService.is_email_provider_configured()`.

### 2.3 Hardened Verification-Code Storage (Server-Secret Keyed HMAC)
1. **Cryptographic Algorithm:**  
   Plain SHA-256 of 6-digit codes ($10^6$ combinations) is vulnerable to offline precomputation. MediVora now computes a server-secret keyed HMAC-SHA256 salt-bound to the authorization record ID:
   ```python
   @classmethod
   def _compute_challenge_hmac(cls, code: str, authorization_id: str) -> str:
       secret = settings.SECRET_KEY.encode("utf-8")
       message = f"caregiver_challenge:{authorization_id}:{code.strip()}".encode("utf-8")
       return hmac.new(secret, message, hashlib.sha256).hexdigest()
   ```
2. **Constant-Time Verification:**  
   Evaluated using `hmac.compare_digest(provided_hmac, stored_hmac)` to eliminate timing side-channels.
3. **Resend and Brute-Force Rate Limiting:**  
   - Maximum 5 failed attempts per challenge code.
   - Maximum 10 cumulative failed attempts across all resends for that invitation.
   - Maximum 3 resend operations per invitation.
   - Exceeding any threshold sets `is_locked = True` and rejects further attempts with HTTP 400 Bad Request.

### 2.4 Transactional Concurrency & Row Locking
1. **Row Lock with Cache Invalidation:**  
   In `claim_caregiver_invitation`, `resend_caregiver_verification_challenge`, and `revoke_caregiver_authorization`, PostgreSQL row-level locks are acquired:
   ```python
   session.expire_all()
   lock_stmt = (
       select(CaregiverAuthorization)
       .where(CaregiverAuthorization.id == candidate_id)
       .with_for_update()
       .execution_options(populate_existing=True)
   )
   target_auth = (await session.execute(lock_stmt)).scalars().first()
   ```
   `session.expire_all()` and `populate_existing=True` guarantee that when Request 2 unblocks after Request 1 commits, SQLAlchemy reads the freshly committed row from PostgreSQL rather than returning stale cached in-memory attributes.
2. **Single-Use Enforcement:**  
   Upon successful claim, `verification_code_hmac = None`, `verification_expires_at = None`, and `claimed_at = now.isoformat()` are written atomically in the same transaction. Any concurrent or subsequent claim attempt immediately detects `claimed_at is not None` and returns HTTP 400 Bad Request.

---

## 3. Comprehensive Test Ledger & Accounting

### 3.1 Backend Test Accounting (125 Tests — 100% Passed)

```
============================== Complete Backend Test Accounting ==============================
1. Core Regression Test Suites (Phase 1–3.1):                     57 PASSED (223.90s)
   - tests/test_phase1.py (11 tests)
   - tests/test_phase2.py (12 tests)
   - tests/test_phase3_1_hardening.py (7 tests)
   - tests/test_phase3_intelligence.py (7 tests)
   - tests/test_patient_journey.py (10 tests)
   - tests/test_sentinel_hospital_operations.py (10 tests)

2. Phase 4 Care Companion Backend Suites:                         68 PASSED (295.46s)
   - tests/test_emergency_profile_safety_verification.py           6 PASSED
   - tests/test_phase4b1_governance_api.py                          4 PASSED
   - tests/test_phase4a2_1_security_and_workflow_gate.py           11 PASSED
   - tests/test_phase4a2_runtime_integration.py                     7 PASSED
   - tests/test_phase4_patient_portal_api.py                        5 PASSED
   - tests/test_phase4_caregiver_ecosystem_api.py                  35 PASSED

TOTAL BACKEND TEST SUITE:                                         125 PASSED (100%)
==============================================================================================
```

### 3.2 Breakdown of Task 3 Caregiver Verification Suite (35/35 Passed)

#### A. Core Delegation, Scoping & Attribution Tests (16 Tests — Passed)
1. `test_caregiver_invitation_registration_and_consent_grant` — Patient-authorized invitation provisions CAREGIVER user; appends `CAREGIVER_ACCESS` consent; prevents patient self-invite. (PASSED)
2. `test_multi_dependent_caregiver_patient_switcher` — Switcher displays multiple relatives; summary data filtered strictly by capability (`FULL_CARE_DELEGATE` vs `APPOINTMENTS_ONLY`). (PASSED)
3. `test_caregiver_dose_logging_attribution_and_scoping` — Dose log attributed strictly as `CAREGIVER_REPORTED`; `APPOINTMENTS_ONLY` blocked from logging doses (403). (PASSED)
4. `test_caregiver_cannot_modify_prescriptions_or_reminders` — Caregiver attempts to create or mutate reminder schedules blocked with 403 Forbidden. (PASSED)
5. `test_caregiver_cannot_modify_patient_consent` — Caregiver attempts to grant, revoke, or self-delegate consent blocked with 403 Forbidden. (PASSED)
6. `test_immediate_revocation_and_expiry_fail_closed` — Patient revocation immediately cuts off caregiver access (403); expired delegation fails closed (403). (PASSED)
7. `test_cross_tenant_and_cross_patient_bola_idor` — Cross-tenant access blocked (403); un-delegated patient access blocked (403). (PASSED)
8. `test_caregiver_activity_audit_logging` — Valid client telemetry (`UI_NAVIGATION`) logged with composite 4-column FK and `event_origin="CLIENT_TELEMETRY"`. (PASSED)
9. `test_caregiver_audit_trail_server_generation_and_client_restriction` — Transactional events rejected on client post (422); server automatically records `VIEW_PATIENT_SUMMARY` and `LOG_MEDICATION_DOSE` (`SERVER_AUTOMATIC`). (PASSED)
10. `test_caregiver_invitation_cryptographic_lifecycle_and_single_use` — 32-byte cryptographic token; single-use acceptance; replay attack rejected with HTTP 400. (PASSED)
11. `test_caregiver_invitation_expiry_and_revocation_lockout` — Expired token (>48h) rejected (400); revoked invitation rejected (403); fresh token on re-invitation. (PASSED)
12. `test_caregiver_invitation_wrong_email_and_self_invite_denial` — Email identity mismatch rejected (403); caregiver inviting others rejected (403). (PASSED)
13. `test_relationship_label_metadata_boundary_and_guardian_non_authority` — Selecting `GUARDIAN` returns `legal_authority_verified=False`; caregiver cannot alter consent or orders. (PASSED)
14. `test_backend_capability_enforcement_direct_api_calls` — Direct API calls by `APPOINTMENTS_ONLY` to instructions, reminders, adherence blocked (403); `VIEW_TIMELINE` blocked on doses (403). (PASSED)
15. `test_medication_assistance_integrity_and_patient_supremacy` — Patient-confirmed supremacy prevents caregiver from overwriting patient dose (400); 5-minute idempotency verified. (PASSED)
16. `test_revocation_session_consistency_and_consent_suspension` — Patient suspends `CAREGIVER_ACCESS` consent; existing caregiver JWT token immediately blocked across all routes (403). (PASSED)

#### B. Invitation Lifecycle & Email Ownership Verification Tests (10 Tests — Passed)
17. `test_invitation_1_correct_email_with_valid_verification` — Claimant provides correct invited email and authentic 6-digit challenge code; user activated, status becomes `CLAIMED`. (PASSED)
18. `test_invitation_2_correct_email_without_verification` — Claimant omits verification code or provides incorrect 6-digit code; access remains unactivated (400). (PASSED)
19. `test_invitation_3_wrong_email_identity_mismatch` — Claimant submits valid token and code but different email address; access rejected (403). (PASSED)
20. `test_invitation_4_expired_invitation` — Claimant attempts to claim invitation expired > 48h; rejected (400). (PASSED)
21. `test_invitation_5_replayed_invitation_token` — Claimant attempts to reuse already claimed token; rejected (400). (PASSED)
22. `test_invitation_6_replayed_verification_challenge` — Replay of old challenge code rejected (400); resend endpoint generates fresh valid code that succeeds. (PASSED)
23. `test_invitation_7_revoked_invitation` — Patient revokes invitation before claim; claim attempt immediately blocked by revocation lockout (403). (PASSED)
24. `test_invitation_8_reinvitation_after_revocation` — Re-inviting patient produces fresh cryptographic token and distinct authorization UUID; old remains revoked. (PASSED)
25. `test_invitation_9_cross_patient_cross_organization_claim_denial` — Claimant attempts to bind invitation token to a different patient ID; rejected (403). (PASSED)
26. `test_invitation_10_verification_challenge_mismatch_different_invitation` — Submitting valid OTP code generated for a different invitation rejected (400). (PASSED)

#### C. Targeted Hardening, Schema Defaults & Concurrency Tests (9 Tests — Passed)
27. `test_response_schema_defaults_fail_safe_on_omitted_values` — Verifies schemas safely default `verification_challenge_dispatched: False` and `email_ownership_verified: False`. (PASSED)
28. `test_email_delivery_unconfigured_provider_records_accurate_failure` — Verifies `EMAIL_PROVIDER="unconfigured"` records delivery failure safely (503) without claiming success. (PASSED)
29. `test_email_delivery_configured_mock_provider_records_accurate_delivered_attempt` — Verifies mock provider logs successful dispatch attempt. (PASSED)
30. `test_hmac_protection_and_resend_rate_limit_lockout` — Keyed HMAC validation, constant-time compare, max 3 resends, and lockout at 10 cumulative failed attempts. (PASSED)
31. `test_concurrency_1_two_simultaneous_claims_same_invitation` — Two concurrent claim requests under row lock: exactly ONE succeeds (200), one fails (400). (PASSED)
32. `test_concurrency_2_two_simultaneous_claims_same_challenge` — Two concurrent claims racing on the same challenge code: exactly one succeeds (200), one fails (400). (PASSED)
33. `test_concurrency_3_concurrent_resend_operations` — Concurrent resend requests serialized under row lock; `resend_count` cleanly reaches 2. (PASSED)
34. `test_concurrency_4_claim_racing_against_patient_revocation` — Claim racing against patient revocation: fails closed; final database state is `is_active=False` and `revoked_at` is set. (PASSED)
35. `test_concurrency_5_challenge_expiry_during_claim` — Challenge expires during claim attempt; server rejects claim with 400 Bad Request; delegation remains unactivated. (PASSED)

### 3.3 Playwright End-to-End Browser Test Results (13/13 Passed)

1. **Caregiver Portal Suite (`caregiver-portal.spec.ts` — 7/7 Passed in 46.1s):**
   - Test 1: Caregiver Login & Multi-Dependent Switcher (PASSED - 4.0s)
   - Test 2: Relative Switching & Care Instructions View (PASSED - 4.1s)
   - Test 3: Medication Assistance & Dose Logging with Attribution (PASSED - 3.9s)
   - Test 4: Scoped Permission Guard for APPOINTMENTS_ONLY Dependent (PASSED - 4.5s)
   - Test 5: Patient Portal Caregiver Delegation Tab & Invitation (PASSED - 4.9s)
   - Test 6: Immediate Fail-Closed Revocation Lockout (PASSED - 9.6s)
   - Test 7: Caregiver Mobile Responsive View (375px Viewport) (PASSED - 2.8s)

2. **Patient Portal Suite (`patient-portal.spec.ts` — 6/6 Passed in 29.1s):**
   - Test 1: Patient Login & Health Dashboard Overview (PASSED - 4.8s)
   - Test 2: Emergency Guidance Operating Mode & Language Fallback (PASSED - 3.0s)
   - Test 3: Instructions & Teach-Back Confirmation Modal (PASSED - 3.5s)
   - Test 4: Medication Reminders & One-Tap Dose Logging (PASSED - 3.2s)
   - Test 5: Recovery Check-In & Service Recovery Questions (PASSED - 3.0s)
   - Test 6: Mobile Responsive View (375px Viewport) (PASSED - 2.5s)

### 3.4 Production Build & Database Baseline Preservation
- **Frontend Production Build:** `npm run build` (`tsc && vite build`) completed in **20.86s** with **0 TypeScript errors** and **0 bundle warnings**.
- **Synthetic Cohort Integrity (`medivora_db`):**
  - Patients: Exactly **1,001** patients (1,000 baseline Synthea patients + 1 isolated test fixture patient)
  - Encounters: Exactly **18,744** encounters
  - Prescriptions: Exactly **472** prescriptions

---

## 4. Verification Evidence & Artifact Links

All screenshots captured during Playwright browser execution are verified, responsive, and saved to the permanent artifacts directory:

- [Caregiver Dashboard](file:///C:/Users/NAGESH%20REDDY/.gemini/antigravity/brain/8a5403b5-4b7b-4dfa-8e79-fe592fd6038e/screenshots/screen-caregiver-dashboard.png) — Dependent switcher, emergency protocol card, and Rajesh Mehta summary.
- [Care Instructions Tab](file:///C:/Users/NAGESH%20REDDY/.gemini/antigravity/brain/8a5403b5-4b7b-4dfa-8e79-fe592fd6038e/screenshots/screen-caregiver-instructions.png) — Itemized discharge care plan and follow-up guidance.
- [Medication Assistance Tab](file:///C:/Users/NAGESH%20REDDY/.gemini/antigravity/brain/8a5403b5-4b7b-4dfa-8e79-fe592fd6038e/screenshots/screen-caregiver-medications.png) — Schedule table, dose logging modal, and `CAREGIVER_REPORTED` attribution.
- [Scoped Permission Guard](file:///C:/Users/NAGESH%20REDDY/.gemini/antigravity/brain/8a5403b5-4b7b-4dfa-8e79-fe592fd6038e/screenshots/screen-caregiver-scoped-guard.png) — Yellow restricted access notice for `APPOINTMENTS_ONLY` dependent.
- [Patient Delegation Tab](file:///C:/Users/NAGESH%20REDDY/.gemini/antigravity/brain/8a5403b5-4b7b-4dfa-8e79-fe592fd6038e/screenshots/screen-patient-caregivers-tab.png) — Patient Portal Tab 6 showing Caregivers & Delegation table, active scopes, and invite button.
- [Fail-Closed Lockout](file:///C:/Users/NAGESH%20REDDY/.gemini/antigravity/brain/8a5403b5-4b7b-4dfa-8e79-fe592fd6038e/screenshots/screen-caregiver-fail-closed.png) — Immediate fail-closed lockout banner after patient suspends access.
- [Caregiver Mobile View](file:///C:/Users/NAGESH%20REDDY/.gemini/antigravity/brain/8a5403b5-4b7b-4dfa-8e79-fe592fd6038e/screenshots/screen-caregiver-mobile.png) — Mobile responsive view (375px viewport) showing mobile switcher and stacked cards.

---

## 5. Deployment Limitations & Operational Requirements

1. **Email Provider Configuration:**  
   In the development and test environment, `EMAIL_PROVIDER="unconfigured"` by default. Challenge codes are enqueued in `notification_outbox` for verification inspection. In production deployments, `EMAIL_PROVIDER="smtp"` or an external provider adapter (SendGrid/Amazon SES) must be configured in environment variables along with `SMTP_HOST`, `SMTP_PORT`, and credentials to deliver OTP codes directly to user mailboxes.
2. **Keyed HMAC Secret Management:**  
   The HMAC storage relies on `settings.SECRET_KEY`. If `SECRET_KEY` is rotated in production, pending (unclaimed) caregiver invitations will fail HMAC comparison and must be re-issued by the patient. Active, already-claimed delegations are unaffected since `verification_code_hmac` is cleared upon claim.

---

## 6. Explicit Stop Point

In strict compliance with user instructions:
> *"Stop after completing Task 3 final acceptance verification and presenting evidence; do NOT start Task 4."*

Work on Task 3 is complete and verified. The agent has paused and will wait for explicit user review and authorization before beginning **Task 4: Sentinel and Operational Intelligence Unification**.
