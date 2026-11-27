
# MediVora AI — Phase 5 Model Governance Database Migration Plan
## Staged Schema Specification & Safety Verification Plan

**Document Version:** `v1.11.0-gate1-security-remediation`  
**Identity:** `PHASE 5 — PREDICTIVE & PROACTIVE CARE INTELLIGENCE`  
**Target Migration Revision:** `8d2e1c9b3a4f_phase5_model_governance_schema.py`  
**Down Revision:** `7c5d9e3f2a1b` (`7c5d9e3f2a1b_phase4a_care_companion_schema.py`)  
**Target Database Core:** PostgreSQL 17.4 (`TIMESTAMPTZ`, Column-Specific `SET NULL`, Pl/pgSQL Triggers, Regex Checks, Shared Row Locks)  
**Execution Status:** **STAGED FOR REVIEW ONLY — ZERO MIGRATIONS APPLIED TO LIVE DATABASE**  
**Data Safety Boundary:** All Phase 1–4 tables (54 tables total), data records, and the 1,000-patient Synthea cohort remain strictly untouched.

---

## 1. Migration Overview & Core Integrity Resolutions

This release completes the final lifecycle enforcement hardening across all eight tables:

1. **Pre-Insert Event-to-Current-State Compatibility & NULL-Safe Rejection Authority:** Trigger `trg_ml_model_approvals_validate_actor` validates that every event is legal for the parent model version's current state before accepting it into the audit ledger (`SUBMITTED_FOR_REVIEW` only in `CANDIDATE`; `TECHNICAL_APPROVAL` only in `TECHNICAL_REVIEW`; `CLINICAL_APPROVAL` only in `CLINICAL_REVIEW`; `SUPERSEDED` only in `APPROVED`; `REVOKED` only in `APPROVED` or `DEPRECATED`; no events permitted on `RETIRED` models). Furthermore, it strictly enforces stage-specific rejection authority and role verification using NULL-safe `IS DISTINCT FROM` comparisons: `REJECTED` during `TECHNICAL_REVIEW` requires `actor_role` not distinct from `ADMIN`, while `REJECTED` during `CLINICAL_REVIEW` requires `actor_role` not distinct from `DOCTOR`. Column `actor_role` is declared `NOT NULL`. Duplicate approvals are blocked at the engine level.
2. **Automatic Lifecycle State Transitions via Approval Events:** Trigger `trg_ml_model_approvals_handle_lifecycle_events` automatically advances the model version on every lifecycle event (`SUBMITTED_FOR_REVIEW` -> `TECHNICAL_REVIEW`; `TECHNICAL_APPROVAL` -> `CLINICAL_REVIEW`; `CLINICAL_APPROVAL` -> `APPROVED`; `SUPERSEDED` -> `DEPRECATED`; `REVOKED` -> `RETIRED`; `REJECTED` -> `REJECTED`). Each automated update invokes `trg_ml_model_versions_lifecycle_guard` BEFORE UPDATE, which rigorously validates monotonic sequence (`clin_seq > tech_seq`), distinct approvers, author exclusion, and uninvalidated status before permitting promotion.
3. **Strict Retirement Semantics (Revocation Exclusivity):** `SUPERSEDED` authorises `APPROVED -> DEPRECATED` only. Retirement (`-> RETIRED`) strictly requires a `REVOKED` event. `SUPERSEDED` cannot authorize model retirement. `RETIRED` is an immutable, permanent terminal state with zero transitions out.
4. **Separation of Author Submission from Approval Authority:** Model author/creator (`created_by_user_id`) is explicitly permitted to submit their model (`SUBMITTED_FOR_REVIEW`), but is strictly barred from approving it (`TECHNICAL_APPROVAL`, `CLINICAL_APPROVAL`). Dual approvals require distinct `ADMIN` and `DOCTOR` reviewers.
5. **Trusted Authentication Context Binding (Anti-Identity Spoofing):** Trigger `trg_ml_model_approvals_validate_actor` extracts `medivora.current_user_id` and `medivora.current_organization_id` from trusted session/transaction settings. If the transaction context is missing, the insert is rejected. If `NEW.actor_user_id` does not match the authenticated session user, the insert is rejected as an identity spoofing violation.
6. **Statement-Level TRUNCATE Protection:** Dedicated statement-level triggers on `ml_model_approvals`, `ml_prediction_logs`, and `clinical_prediction_reviews` block `TRUNCATE` unconditionally at the engine level, neutralizing the PostgreSQL table-owner privilege loophole.
7. **Strict Event Type, Decision & Actor Triad Binding:** Constraint `ck_ml_approvals_event_decision_pair` binds `(event_type, review_decision, actor_role)` tuples into exactly six valid combinations. Ambiguous `FULL_APPROVAL` and unsupported `SYSTEM` roles are eliminated.
8. **Database-Controlled Per-Model Event Sequencing:** Eliminated `BIGSERIAL` in favor of a parent-locked, trigger-assigned integer sequence (`event_sequence INT NOT NULL`), guaranteeing commit-order sequence alignment and preventing caller overrides.
9. **Null-Safe Model Immutability:** Uses `IS DISTINCT FROM` across all 16 protected fields in `trg_ml_model_versions_lifecycle_guard`.
10. **Explicit Ledger Retention Policy:** Foreign keys enforce `ON DELETE RESTRICT` on approvals and reviews, preventing cascade deletion of audit evidence.
11. **Strict JSONB Envelope Typing:** Constraint `ck_ml_predictions_snapshot_envelope` verifies 6 permitted string keys, rejecting JSON nulls, numbers, arrays, and extra plaintext keys.
12. **Inference Concurrency Row Locking:** Trigger `trg_ml_prediction_logs_validate_model` acquires a `FOR SHARE` lock on `ml_model_versions`, conflicting with concurrent model retirement (`RowExclusiveLock`).

---

## 2. Complete Corrected Eight-Table DDL Specification

```sql
-- =============================================================================
-- REVISION TARGET: 8d2e1c9b3a4f_phase5_model_governance_schema.py
-- DOWN REVISION:   7c5d9e3f2a1b (Frozen Phase 4 Care Companion Head)
-- TARGET ENGINE:   PostgreSQL 17.4
-- EXECUTION STATUS: STAGED FOR REVIEW ONLY — ZERO LIVE EXECUTION
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 1. ml_models: Canonical Machine Learning Task & Domain Catalog
-- -----------------------------------------------------------------------------
CREATE TABLE ml_models (
    id VARCHAR(36) PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL,
    model_name VARCHAR(64) NOT NULL,
    task_type VARCHAR(64) NOT NULL,
    clinical_domain VARCHAR(64) NOT NULL,
    description TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_ml_models_org FOREIGN KEY (organization_id) 
        REFERENCES organizations(id) ON DELETE RESTRICT,
    CONSTRAINT uq_ml_models_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_ml_models_org_name UNIQUE (organization_id, model_name),
    CONSTRAINT ck_ml_models_task_type CHECK (
        task_type IN ('BINARY_CLASSIFICATION', 'SURVIVAL_ANALYSIS', 'TIME_SERIES_FORECAST', 'REGRESSION')
    ),
    CONSTRAINT ck_ml_models_domain CHECK (
        clinical_domain IN ('READMISSION', 'DETERIORATION', 'CARE_GAP', 'CAPACITY_FORECAST', 'MORTALITY')
    )
);

-- -----------------------------------------------------------------------------
-- 2. ml_model_versions: Versioned Artifact Registry & Training Provenance
-- -----------------------------------------------------------------------------
CREATE TABLE ml_model_versions (
    id VARCHAR(36) PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL,
    model_id VARCHAR(36) NOT NULL,
    version VARCHAR(32) NOT NULL,
    artifact_uri VARCHAR(255) NOT NULL,
    artifact_sha256 VARCHAR(64) NOT NULL,
    feature_set_version VARCHAR(32) NOT NULL,
    hyperparameters JSONB NOT NULL DEFAULT '{}'::jsonb,
    training_dataset_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    evaluation_metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    training_code_repository VARCHAR(255) NOT NULL,
    training_code_commit_hash VARCHAR(40) NOT NULL,
    training_environment_spec JSONB NOT NULL DEFAULT '{}'::jsonb,
    training_dataset_uri VARCHAR(255) NOT NULL,
    training_dataset_sha256 VARCHAR(64) NOT NULL,
    intended_use_specification TEXT NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'DRAFT',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_ml_model_versions_org FOREIGN KEY (organization_id) 
        REFERENCES organizations(id) ON DELETE RESTRICT,
    CONSTRAINT fk_ml_model_versions_model FOREIGN KEY (organization_id, model_id) 
        REFERENCES ml_models(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_ml_model_versions_creator FOREIGN KEY (organization_id, created_by_user_id) 
        REFERENCES users(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_ml_model_versions_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_ml_model_versions_model_ver UNIQUE (organization_id, model_id, version),
    CONSTRAINT ck_ml_model_versions_status CHECK (
        status IN (
            'DRAFT', 
            'EVALUATED', 
            'CANDIDATE', 
            'TECHNICAL_REVIEW', 
            'CLINICAL_REVIEW', 
            'APPROVED', 
            'REJECTED', 
            'DEPRECATED', 
            'RETIRED'
        )
    ),
    CONSTRAINT ck_ml_model_versions_sha256_fmt CHECK (
        artifact_sha256 ~ '^[0-9a-f]{64}$'
    ),
    CONSTRAINT ck_ml_model_versions_data_sha_fmt CHECK (
        training_dataset_sha256 ~ '^[0-9a-f]{64}$'
    ),
    CONSTRAINT ck_ml_model_versions_commit_fmt CHECK (
        training_code_commit_hash ~ '^[0-9a-f]{40}$'
    )
);

-- Trigger Function: Enforce Complete Lifecycle Transitions & Permanent Immutability
CREATE OR REPLACE FUNCTION trg_ml_model_versions_lifecycle_guard()
RETURNS TRIGGER AS 
DECLARE
    v_tech_approver VARCHAR(36);
    v_tech_seq INT;
    v_clin_approver VARCHAR(36);
    v_clin_seq INT;
BEGIN
    -- 1. Enforce Allowed Lifecycle Transitions when status changes
    IF NEW.status != OLD.status THEN
        IF (OLD.status = 'DRAFT' AND NEW.status != 'EVALUATED') OR
           (OLD.status = 'EVALUATED' AND NEW.status NOT IN ('CANDIDATE', 'DRAFT')) OR
           (OLD.status = 'CANDIDATE' AND NEW.status NOT IN ('TECHNICAL_REVIEW', 'DRAFT')) OR
           (OLD.status = 'TECHNICAL_REVIEW' AND NEW.status NOT IN ('CLINICAL_REVIEW', 'REJECTED')) OR
           (OLD.status = 'CLINICAL_REVIEW' AND NEW.status NOT IN ('APPROVED', 'REJECTED')) OR
           (OLD.status = 'REJECTED' AND NEW.status != 'DRAFT') OR
           (OLD.status = 'APPROVED' AND NEW.status NOT IN ('DEPRECATED', 'RETIRED')) OR
           (OLD.status = 'DEPRECATED' AND NEW.status != 'RETIRED') OR
           (OLD.status = 'RETIRED') THEN
            RAISE EXCEPTION 'Illegal lifecycle transition from % to % for model version %.', OLD.status, NEW.status, OLD.id;
        END IF;

        -- 2. Enforce Submission Event Before Entering TECHNICAL_REVIEW
        IF OLD.status = 'CANDIDATE' AND NEW.status = 'TECHNICAL_REVIEW' THEN
            IF NOT EXISTS (
                SELECT 1 FROM ml_model_approvals
                WHERE organization_id = NEW.organization_id 
                  AND model_version_id = NEW.id 
                  AND event_type = 'SUBMITTED_FOR_REVIEW'
            ) THEN
                RAISE EXCEPTION 'Submission bypass: Model version % cannot transition to TECHNICAL_REVIEW without an immutable SUBMITTED_FOR_REVIEW event.', NEW.id;
            END IF;
        END IF;

        -- 3. Enforce Valid Technical Approval Before Entering CLINICAL_REVIEW
        IF OLD.status = 'TECHNICAL_REVIEW' AND NEW.status = 'CLINICAL_REVIEW' THEN
            SELECT actor_user_id, event_sequence INTO v_tech_approver, v_tech_seq
            FROM ml_model_approvals
            WHERE organization_id = NEW.organization_id 
              AND model_version_id = NEW.id 
              AND event_type = 'TECHNICAL_APPROVAL' 
              AND review_decision = 'APPROVED'
            ORDER BY event_sequence DESC LIMIT 1;

            IF v_tech_approver IS NULL THEN
                RAISE EXCEPTION 'Sequence violation: Cannot transition to CLINICAL_REVIEW without an approved TECHNICAL_APPROVAL event.';
            END IF;

            -- Invalidation check: No subsequent REJECTED event
            IF EXISTS (
                SELECT 1 FROM ml_model_approvals
                WHERE organization_id = NEW.organization_id
                  AND model_version_id = NEW.id
                  AND event_type = 'REJECTED'
                  AND event_sequence > v_tech_seq
            ) THEN
                RAISE EXCEPTION 'Sequence violation: Technical approval was subsequently invalidated by a REJECTED event.';
            END IF;
        END IF;

        -- 4. Enforce Rejection Event Before Entering REJECTED from Active Review
        IF OLD.status IN ('TECHNICAL_REVIEW', 'CLINICAL_REVIEW') AND NEW.status = 'REJECTED' THEN
            IF NOT EXISTS (
                SELECT 1 FROM ml_model_approvals
                WHERE organization_id = NEW.organization_id
                  AND model_version_id = NEW.id
                  AND event_type = 'REJECTED'
            ) THEN
                RAISE EXCEPTION 'Rejection bypass: Model version % cannot transition to REJECTED without an immutable REJECTED event.', NEW.id;
            END IF;
        END IF;

        -- 5. Anti-Bypass & Strict Chronological Ordering Before Entering APPROVED
        IF NEW.status = 'APPROVED' THEN
            -- Query latest technical approval
            SELECT actor_user_id, event_sequence INTO v_tech_approver, v_tech_seq
            FROM ml_model_approvals
            WHERE organization_id = NEW.organization_id 
              AND model_version_id = NEW.id 
              AND event_type = 'TECHNICAL_APPROVAL' 
              AND review_decision = 'APPROVED'
            ORDER BY event_sequence DESC LIMIT 1;

            IF v_tech_approver IS NULL THEN
                RAISE EXCEPTION 'Approval bypass: Model version % cannot transition to APPROVED without a valid TECHNICAL_APPROVAL event.', NEW.id;
            END IF;

            -- Query latest clinical approval
            SELECT actor_user_id, event_sequence INTO v_clin_approver, v_clin_seq
            FROM ml_model_approvals
            WHERE organization_id = NEW.organization_id 
              AND model_version_id = NEW.id 
              AND event_type = 'CLINICAL_APPROVAL' 
              AND review_decision = 'APPROVED'
            ORDER BY event_sequence DESC LIMIT 1;

            IF v_clin_approver IS NULL THEN
                RAISE EXCEPTION 'Approval bypass: Model version % cannot transition to APPROVED without a valid CLINICAL_APPROVAL event.', NEW.id;
            END IF;

            -- Enforce chronological ordering: Clinical approval must follow technical approval
            IF v_clin_seq <= v_tech_seq THEN
                RAISE EXCEPTION 'Sequencing violation: CLINICAL_APPROVAL (seq %) must occur strictly after TECHNICAL_APPROVAL (seq %).', v_clin_seq, v_tech_seq;
            END IF;

            -- Invalidation check: Verify no REJECTED or REVOKED event occurred after either approval
            IF EXISTS (
                SELECT 1 FROM ml_model_approvals
                WHERE organization_id = NEW.organization_id
                  AND model_version_id = NEW.id
                  AND event_type IN ('REJECTED', 'REVOKED')
                  AND (event_sequence > v_tech_seq OR event_sequence > v_clin_seq)
            ) THEN
                RAISE EXCEPTION 'Approval invalidation: Prior approvals were invalidated by a subsequent REJECTED or REVOKED event.';
            END IF;

            -- Verify distinct approvers
            IF v_tech_approver = v_clin_approver THEN
                RAISE EXCEPTION 'Approval bypass: Technical approver (%) and clinical approver (%) must be distinct individuals.', v_tech_approver, v_clin_approver;
            END IF;

            -- Verify neither approver is creator
            IF v_tech_approver = NEW.created_by_user_id OR v_clin_approver = NEW.created_by_user_id THEN
                RAISE EXCEPTION 'Approval bypass: Neither approver may be the model version creator (%).', NEW.created_by_user_id;
            END IF;
        END IF;

        -- 6. Governance Audit Event Requirement for DEPRECATED and RETIRED
        IF OLD.status = 'APPROVED' AND NEW.status = 'DEPRECATED' THEN
            IF NOT EXISTS (
                SELECT 1 FROM ml_model_approvals
                WHERE organization_id = NEW.organization_id
                  AND model_version_id = NEW.id
                  AND event_type = 'SUPERSEDED'
            ) THEN
                RAISE EXCEPTION 'Deprecation bypass: Model version % cannot transition to DEPRECATED without an immutable SUPERSEDED event.', NEW.id;
            END IF;
        END IF;

        IF NEW.status = 'RETIRED' THEN
            IF NOT EXISTS (
                SELECT 1 FROM ml_model_approvals
                WHERE organization_id = NEW.organization_id
                  AND model_version_id = NEW.id
                  AND event_type = 'REVOKED'
            ) THEN
                RAISE EXCEPTION 'Retirement bypass: Model version % cannot transition to RETIRED without an immutable REVOKED event (SUPERSEDED authorises deprecation only).', NEW.id;
            END IF;
        END IF;
    END IF;

    -- 5. Null-Safe Permanent Immutability across ALL Governed States (APPROVED, DEPRECATED, RETIRED)
    IF OLD.status IN ('APPROVED', 'DEPRECATED', 'RETIRED') THEN
        IF NEW.artifact_uri IS DISTINCT FROM OLD.artifact_uri OR
           NEW.artifact_sha256 IS DISTINCT FROM OLD.artifact_sha256 OR
           NEW.feature_set_version IS DISTINCT FROM OLD.feature_set_version OR
           NEW.hyperparameters IS DISTINCT FROM OLD.hyperparameters OR
           NEW.training_dataset_summary IS DISTINCT FROM OLD.training_dataset_summary OR
           NEW.evaluation_metrics IS DISTINCT FROM OLD.evaluation_metrics OR
           NEW.training_code_repository IS DISTINCT FROM OLD.training_code_repository OR
           NEW.training_code_commit_hash IS DISTINCT FROM OLD.training_code_commit_hash OR
           NEW.training_environment_spec IS DISTINCT FROM OLD.training_environment_spec OR
           NEW.training_dataset_uri IS DISTINCT FROM OLD.training_dataset_uri OR
           NEW.training_dataset_sha256 IS DISTINCT FROM OLD.training_dataset_sha256 OR
           NEW.intended_use_specification IS DISTINCT FROM OLD.intended_use_specification OR
           NEW.created_by_user_id IS DISTINCT FROM OLD.created_by_user_id OR
           NEW.version IS DISTINCT FROM OLD.version OR
           NEW.model_id IS DISTINCT FROM OLD.model_id OR
           NEW.organization_id IS DISTINCT FROM OLD.organization_id THEN
            RAISE EXCEPTION 'Governed model version (%) metadata, code provenance, and artifact hashes are strictly immutable in status %.', OLD.id, OLD.status;
        END IF;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_protect_governed_model_version
BEFORE UPDATE ON ml_model_versions
FOR EACH ROW
EXECUTE FUNCTION trg_ml_model_versions_lifecycle_guard();

-- Prevent Deletion across ALL Governed States (APPROVED, DEPRECATED, RETIRED)
CREATE OR REPLACE FUNCTION trg_ml_model_versions_prevent_delete()
RETURNS TRIGGER AS $$
BEGIN
    IF OLD.status IN ('APPROVED', 'DEPRECATED', 'RETIRED') THEN
        RAISE EXCEPTION 'Cannot delete governed model version (%) in status %. Governed models must be retained for clinical audit compliance.', OLD.id, OLD.status;
    END IF;
    RETURN OLD;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_prevent_governed_version_delete
BEFORE DELETE ON ml_model_versions
FOR EACH ROW
EXECUTE FUNCTION trg_ml_model_versions_prevent_delete();

-- -----------------------------------------------------------------------------
-- 3. ml_model_approvals: Append-Only Governance Approval & Revocation Event Ledger
-- -----------------------------------------------------------------------------
CREATE TABLE ml_model_approvals (
    id VARCHAR(36) PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL,
    model_version_id VARCHAR(36) NOT NULL,
    event_sequence INT NOT NULL,                           -- Database-computed per-model monotonic sequence
    event_type VARCHAR(32) NOT NULL,
    actor_user_id VARCHAR(36) NOT NULL,
    actor_role VARCHAR(32) NOT NULL,                       -- Verified against users.role
    review_decision VARCHAR(32) NOT NULL,
    review_notes TEXT NOT NULL,
    ethical_bias_attestation TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_ml_model_approvals_version_seq UNIQUE (organization_id, model_version_id, event_sequence),
    CONSTRAINT fk_ml_approvals_org FOREIGN KEY (organization_id) 
        REFERENCES organizations(id) ON DELETE RESTRICT,
    CONSTRAINT fk_ml_approvals_version FOREIGN KEY (organization_id, model_version_id) 
        REFERENCES ml_model_versions(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_ml_approvals_actor FOREIGN KEY (organization_id, actor_user_id) 
        REFERENCES users(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT ck_ml_approvals_event_decision_pair CHECK (
        (event_type = 'SUBMITTED_FOR_REVIEW' AND review_decision = 'SUBMITTED'  AND actor_role = 'ADMIN') OR
        (event_type = 'TECHNICAL_APPROVAL'   AND review_decision = 'APPROVED'   AND actor_role = 'ADMIN') OR
        (event_type = 'CLINICAL_APPROVAL'    AND review_decision = 'APPROVED'   AND actor_role = 'DOCTOR') OR
        (event_type = 'REJECTED'             AND review_decision = 'REJECTED'   AND actor_role IN ('ADMIN', 'DOCTOR')) OR
        (event_type = 'REVOKED'              AND review_decision = 'REVOKED'    AND actor_role IN ('ADMIN', 'DOCTOR')) OR
        (event_type = 'SUPERSEDED'           AND review_decision = 'SUPERSEDED' AND actor_role = 'ADMIN')
    )
);
CREATE INDEX idx_ml_model_approvals_version 
    ON ml_model_approvals (organization_id, model_version_id, event_sequence DESC);

-- Trigger Function: Enforce Append-Only Immutability on Approvals (Row-Level UPDATE/DELETE)
CREATE OR REPLACE FUNCTION trg_ml_model_approvals_immutable()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Table ml_model_approvals is append-only: UPDATE and DELETE operations are strictly prohibited for clinical audit compliance.';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_prevent_approval_mutation
BEFORE UPDATE OR DELETE ON ml_model_approvals
FOR EACH ROW
EXECUTE FUNCTION trg_ml_model_approvals_immutable();

-- Trigger Function: Enforce Statement-Level TRUNCATE Prevention on Approvals
CREATE OR REPLACE FUNCTION trg_ml_model_approvals_prevent_truncate()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Table ml_model_approvals is strictly append-only: TRUNCATE is prohibited for clinical audit compliance.';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_prevent_approval_truncate
BEFORE TRUNCATE ON ml_model_approvals
FOR EACH STATEMENT
EXECUTE FUNCTION trg_ml_model_approvals_prevent_truncate();

-- Trigger Function: Database-Controlled Sequencing, Row Locking, Role Integrity, Anti-Self-Approval & Trusted Context Binding
CREATE OR REPLACE FUNCTION trg_ml_model_approvals_validate_actor()
RETURNS TRIGGER AS $$
DECLARE
    v_creator_id VARCHAR(36);
    v_user_role VARCHAR(32);
    v_model_status VARCHAR(32);
    v_auth_user_id VARCHAR(36);
    v_auth_org_id VARCHAR(36);
BEGIN
    -- 0. Retrieve trusted transaction authentication context
    v_auth_user_id := NULLIF(current_setting('medivora.current_user_id', true), '');
    v_auth_org_id := NULLIF(current_setting('medivora.current_organization_id', true), '');

    IF v_auth_user_id IS NULL THEN
        RAISE EXCEPTION 'Authentication context missing: medivora.current_user_id must be set in trusted transaction context before inserting governance approvals.';
    END IF;

    IF v_auth_org_id IS NOT NULL AND NEW.organization_id IS DISTINCT FROM v_auth_org_id THEN
        RAISE EXCEPTION 'Tenant security violation: Authenticated organization (%) does not match event organization (%).', v_auth_org_id, NEW.organization_id;
    END IF;

    IF NEW.actor_user_id IS DISTINCT FROM v_auth_user_id THEN
        RAISE EXCEPTION 'Identity spoofing violation: Claimed actor_user_id (%) does not match authenticated database session identity (%).', NEW.actor_user_id, v_auth_user_id;
    END IF;

    -- 1. Serialize approval events per model version by acquiring an exclusive row lock on parent model
    SELECT status, created_by_user_id INTO v_model_status, v_creator_id 
    FROM ml_model_versions 
    WHERE id = NEW.model_version_id AND organization_id = NEW.organization_id 
    FOR UPDATE;

    IF v_model_status IS NULL THEN
        RAISE EXCEPTION 'Referenced model version (%) not found in organization (%).', NEW.model_version_id, NEW.organization_id;
    END IF;

    -- 2. Pre-Insert Event-to-Current-State Compatibility Validation
    IF v_model_status = 'RETIRED' THEN
        RAISE EXCEPTION 'State violation: Model version (%) is RETIRED; no new governance events may be recorded on a retired version.', NEW.model_version_id;
    END IF;

    IF NEW.event_type = 'SUBMITTED_FOR_REVIEW' AND v_model_status != 'CANDIDATE' THEN
        RAISE EXCEPTION 'State violation: SUBMITTED_FOR_REVIEW is only permitted when model status is CANDIDATE (current status: %).', v_model_status;
    END IF;

    IF NEW.event_type = 'TECHNICAL_APPROVAL' AND v_model_status != 'TECHNICAL_REVIEW' THEN
        RAISE EXCEPTION 'State violation: TECHNICAL_APPROVAL is only permitted when model status is TECHNICAL_REVIEW (current status: %).', v_model_status;
    END IF;

    IF NEW.event_type = 'CLINICAL_APPROVAL' AND v_model_status != 'CLINICAL_REVIEW' THEN
        RAISE EXCEPTION 'State violation: CLINICAL_APPROVAL is only permitted when model status is CLINICAL_REVIEW (current status: %).', v_model_status;
    END IF;

    -- Stage-Specific Rejection Authority Validation with NULL-Safe IS DISTINCT FROM
    IF NEW.event_type = 'REJECTED' THEN
        IF v_model_status NOT IN ('TECHNICAL_REVIEW', 'CLINICAL_REVIEW') THEN
            RAISE EXCEPTION 'State violation: REJECTED is only permitted during active review states (TECHNICAL_REVIEW or CLINICAL_REVIEW; current status: %).', v_model_status;
        END IF;

        IF v_model_status = 'TECHNICAL_REVIEW' AND NEW.actor_role IS DISTINCT FROM 'ADMIN' THEN
            RAISE EXCEPTION 'Role authority violation: Rejection during TECHNICAL_REVIEW requires actor_role ADMIN (attempted: %).', NEW.actor_role;
        END IF;

        IF v_model_status = 'CLINICAL_REVIEW' AND NEW.actor_role IS DISTINCT FROM 'DOCTOR' THEN
            RAISE EXCEPTION 'Role authority violation: Rejection during CLINICAL_REVIEW requires actor_role DOCTOR (attempted: %).', NEW.actor_role;
        END IF;
    END IF;

    IF NEW.event_type = 'SUPERSEDED' AND v_model_status != 'APPROVED' THEN
        RAISE EXCEPTION 'State violation: SUPERSEDED is only permitted when model status is APPROVED (current status: %).', v_model_status;
    END IF;

    IF NEW.event_type = 'REVOKED' AND v_model_status NOT IN ('APPROVED', 'DEPRECATED') THEN
        RAISE EXCEPTION 'State violation: REVOKED is only permitted on governed models in status APPROVED or DEPRECATED (current status: %).', v_model_status;
    END IF;

    -- 3. Duplicate Approval Event Prevention
    IF NEW.event_type = 'TECHNICAL_APPROVAL' AND EXISTS (
        SELECT 1 FROM ml_model_approvals 
        WHERE model_version_id = NEW.model_version_id AND organization_id = NEW.organization_id
          AND event_type = 'TECHNICAL_APPROVAL'
    ) THEN
        RAISE EXCEPTION 'Duplicate event: TECHNICAL_APPROVAL has already been logged for model version (%).', NEW.model_version_id;
    END IF;

    IF NEW.event_type = 'CLINICAL_APPROVAL' AND EXISTS (
        SELECT 1 FROM ml_model_approvals 
        WHERE model_version_id = NEW.model_version_id AND organization_id = NEW.organization_id
          AND event_type = 'CLINICAL_APPROVAL'
    ) THEN
        RAISE EXCEPTION 'Duplicate event: CLINICAL_APPROVAL has already been logged for model version (%).', NEW.model_version_id;
    END IF;

    -- 4. Anti-Self-Approval Check
    IF NEW.event_type IN ('TECHNICAL_APPROVAL', 'CLINICAL_APPROVAL') 
       AND NEW.actor_user_id = v_creator_id THEN
        RAISE EXCEPTION 'Anti-self-approval violation: Model version creator (%) cannot approve their own model version.', NEW.actor_user_id;
    END IF;

    -- 5. Lock user row FOR SHARE to serialize against concurrent role modifications and verify role
    SELECT role INTO v_user_role
    FROM users
    WHERE id = NEW.actor_user_id AND organization_id = NEW.organization_id
    FOR SHARE;

    IF v_user_role IS NULL THEN
        RAISE EXCEPTION 'Actor user (%) not found in organization (%).', NEW.actor_user_id, NEW.organization_id;
    END IF;

    -- NULL-Safe role verification against users table
    IF NEW.actor_role IS DISTINCT FROM v_user_role THEN
        RAISE EXCEPTION 'Role spoofing violation: Event actor_role (%) does not match verified user role (%) in users table.', NEW.actor_role, v_user_role;
    END IF;

    -- 6. Compute strictly monotonic sequence number, overriding any caller-supplied value
    SELECT COALESCE(MAX(event_sequence), 0) + 1 INTO NEW.event_sequence
    FROM ml_model_approvals
    WHERE model_version_id = NEW.model_version_id AND organization_id = NEW.organization_id;

    -- 7. Enforce trusted database clock timestamp, ignoring caller-supplied created_at
    NEW.created_at := clock_timestamp();

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_validate_approval_actor
BEFORE INSERT ON ml_model_approvals
FOR EACH ROW
EXECUTE FUNCTION trg_ml_model_approvals_validate_actor();

-- Trigger Function: Automated Governance Lifecycle Event Transitions
CREATE OR REPLACE FUNCTION trg_ml_model_approvals_handle_lifecycle_events()
RETURNS TRIGGER AS $$
DECLARE
    v_current_status VARCHAR(32);
BEGIN
    SELECT status INTO v_current_status
    FROM ml_model_versions
    WHERE id = NEW.model_version_id AND organization_id = NEW.organization_id;

    IF NEW.event_type = 'SUBMITTED_FOR_REVIEW' AND v_current_status = 'CANDIDATE' THEN
        UPDATE ml_model_versions SET status = 'TECHNICAL_REVIEW' 
        WHERE id = NEW.model_version_id AND organization_id = NEW.organization_id;
    ELSIF NEW.event_type = 'TECHNICAL_APPROVAL' AND v_current_status = 'TECHNICAL_REVIEW' THEN
        UPDATE ml_model_versions SET status = 'CLINICAL_REVIEW' 
        WHERE id = NEW.model_version_id AND organization_id = NEW.organization_id;
    ELSIF NEW.event_type = 'CLINICAL_APPROVAL' AND v_current_status = 'CLINICAL_REVIEW' THEN
        UPDATE ml_model_versions SET status = 'APPROVED' 
        WHERE id = NEW.model_version_id AND organization_id = NEW.organization_id;
    ELSIF NEW.event_type = 'SUPERSEDED' AND v_current_status = 'APPROVED' THEN
        UPDATE ml_model_versions SET status = 'DEPRECATED' 
        WHERE id = NEW.model_version_id AND organization_id = NEW.organization_id;
    ELSIF NEW.event_type = 'REVOKED' AND v_current_status IN ('APPROVED', 'DEPRECATED') THEN
        UPDATE ml_model_versions SET status = 'RETIRED' 
        WHERE id = NEW.model_version_id AND organization_id = NEW.organization_id;
    ELSIF NEW.event_type = 'REJECTED' AND v_current_status IN ('TECHNICAL_REVIEW', 'CLINICAL_REVIEW') THEN
        UPDATE ml_model_versions SET status = 'REJECTED' 
        WHERE id = NEW.model_version_id AND organization_id = NEW.organization_id;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_handle_approval_lifecycle_events
AFTER INSERT ON ml_model_approvals
FOR EACH ROW
EXECUTE FUNCTION trg_ml_model_approvals_handle_lifecycle_events();

-- -----------------------------------------------------------------------------
-- 4. ml_feature_definitions: Declarative Point-in-Time Feature Catalog
-- -----------------------------------------------------------------------------
CREATE TABLE ml_feature_definitions (
    id VARCHAR(36) PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL,
    feature_name VARCHAR(64) NOT NULL,
    feature_group VARCHAR(64) NOT NULL,
    data_type VARCHAR(32) NOT NULL,
    query_specification TEXT NOT NULL,
    value_constraints JSONB NOT NULL DEFAULT '{}'::jsonb,
    clinical_rationale TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_ml_feature_defs_org FOREIGN KEY (organization_id) 
        REFERENCES organizations(id) ON DELETE RESTRICT,
    CONSTRAINT uq_ml_feature_defs_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_ml_feature_defs_org_name UNIQUE (organization_id, feature_name),
    CONSTRAINT ck_ml_feature_defs_group CHECK (
        feature_group IN ('DEMOGRAPHICS', 'VITALS_DYNAMICS', 'LABORATORY', 'ENCOUNTER_HISTORY', 'CARE_COMPANION')
    ),
    CONSTRAINT ck_ml_feature_defs_data_type CHECK (
        data_type IN ('FLOAT', 'INTEGER', 'BOOLEAN', 'CATEGORICAL')
    )
);

-- -----------------------------------------------------------------------------
-- 5. ml_prediction_logs: Immutable Inference Log & Encrypted Feature Snapshot Storage
-- -----------------------------------------------------------------------------
CREATE TABLE ml_prediction_logs (
    id VARCHAR(36) PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL,
    patient_id VARCHAR(36) NOT NULL,
    encounter_id VARCHAR(36) NOT NULL,
    model_version_id VARCHAR(36) NOT NULL,
    prediction_index_timestamp TIMESTAMPTZ NOT NULL,
    feature_availability_timestamp TIMESTAMPTZ NOT NULL,
    feature_extraction_timestamp TIMESTAMPTZ NOT NULL,
    inference_timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    feature_snapshot_payload JSONB NOT NULL,
    input_snapshot_digest VARCHAR(64) NOT NULL,
    canonicalization_algorithm VARCHAR(64) NOT NULL DEFAULT 'RFC_8785_CANONICAL_JSON_V1',
    feature_set_version VARCHAR(32) NOT NULL,
    extraction_code_version VARCHAR(40) NOT NULL,
    model_artifact_sha256 VARCHAR(64) NOT NULL,
    raw_score FLOAT,
    calibrated_probability FLOAT,
    risk_tier VARCHAR(32),
    feature_completeness_score FLOAT NOT NULL,
    top_shap_factors JSONB NOT NULL DEFAULT '[]'::jsonb,
    status VARCHAR(32) NOT NULL DEFAULT 'SUCCESS',
    error_code VARCHAR(64),
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_ml_predictions_org FOREIGN KEY (organization_id) 
        REFERENCES organizations(id) ON DELETE RESTRICT,
    CONSTRAINT fk_ml_predictions_patient FOREIGN KEY (organization_id, patient_id) 
        REFERENCES patients(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_ml_predictions_encounter FOREIGN KEY (organization_id, patient_id, encounter_id) 
        REFERENCES encounters(organization_id, patient_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_ml_predictions_model_version FOREIGN KEY (organization_id, model_version_id) 
        REFERENCES ml_model_versions(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT uq_ml_predictions_org_id UNIQUE (organization_id, id),
    CONSTRAINT ck_ml_predictions_completeness CHECK (
        feature_completeness_score >= 0.0 AND feature_completeness_score <= 1.0
    ),
    CONSTRAINT ck_ml_predictions_digest_fmt CHECK (
        input_snapshot_digest ~ '^[0-9a-f]{64}$'
    ),
    CONSTRAINT ck_ml_predictions_artifact_hash_fmt CHECK (
        model_artifact_sha256 ~ '^[0-9a-f]{64}$'
    ),
    CONSTRAINT ck_ml_predictions_extraction_commit_fmt CHECK (
        extraction_code_version ~ '^[0-9a-f]{40}$'
    ),
    CONSTRAINT ck_ml_predictions_temporal_order CHECK (
        feature_availability_timestamp <= prediction_index_timestamp 
        AND feature_extraction_timestamp >= prediction_index_timestamp
        AND inference_timestamp >= feature_extraction_timestamp
    ),
    CONSTRAINT ck_ml_predictions_snapshot_envelope CHECK (
        -- 1. Top-level must be a JSON object
        jsonb_typeof(feature_snapshot_payload) = 'object'
        -- 2. Explicit key presence verification (fails immediately if any required key is omitted)
        AND feature_snapshot_payload ? 'key_id'
        AND feature_snapshot_payload ? 'key_version'
        AND feature_snapshot_payload ? 'algorithm'
        AND feature_snapshot_payload ? 'nonce'
        AND feature_snapshot_payload ? 'ciphertext'
        AND feature_snapshot_payload ? 'auth_tag'
        -- 3. Reject ANY additional or unexpected keys (Anti-Plaintext Leakage Guard)
        AND (feature_snapshot_payload - 'key_id' - 'key_version' - 'algorithm' - 'nonce' - 'ciphertext' - 'auth_tag' = '{}'::jsonb)
        -- 4. Strict string type checks (rejects JSON null, number, boolean, array, object)
        AND jsonb_typeof(feature_snapshot_payload->'key_id') = 'string'
        AND jsonb_typeof(feature_snapshot_payload->'key_version') = 'string'
        AND jsonb_typeof(feature_snapshot_payload->'algorithm') = 'string'
        AND jsonb_typeof(feature_snapshot_payload->'nonce') = 'string'
        AND jsonb_typeof(feature_snapshot_payload->'ciphertext') = 'string'
        AND jsonb_typeof(feature_snapshot_payload->'auth_tag') = 'string'
        -- 4. Cryptographic format and encoding validations
        AND feature_snapshot_payload->>'algorithm' = 'AES-256-GCM'
        AND length(feature_snapshot_payload->>'key_id') >= 4
        AND length(feature_snapshot_payload->>'key_version') >= 1
        AND (feature_snapshot_payload->>'nonce') ~ '^[A-Za-z0-9+/]{16}$'
        AND length(feature_snapshot_payload->>'ciphertext') >= 16
        AND (feature_snapshot_payload->>'ciphertext') ~ '^[A-Za-z0-9+/=]+$'
        AND (feature_snapshot_payload->>'auth_tag') ~ '^[A-Za-z0-9+/]{22}==$'
    ),
    CONSTRAINT ck_ml_predictions_status_consistency CHECK (
        (
            status = 'SUCCESS'
            AND raw_score IS NOT NULL AND raw_score >= 0.0 AND raw_score <= 1.0
            AND calibrated_probability IS NOT NULL AND calibrated_probability >= 0.0 AND calibrated_probability <= 1.0
            AND risk_tier IS NOT NULL AND risk_tier IN ('LOW', 'MODERATE', 'HIGH', 'CRITICAL')
            AND feature_completeness_score >= 0.70
            AND error_code IS NULL
            AND error_message IS NULL
            AND jsonb_typeof(top_shap_factors) = 'array'
            AND jsonb_array_length(top_shap_factors) >= 1
        ) OR (
            status = 'DEGRADED_FALLBACK'
            AND raw_score IS NOT NULL AND raw_score >= 0.0 AND raw_score <= 1.0
            AND calibrated_probability IS NOT NULL AND calibrated_probability >= 0.0 AND calibrated_probability <= 1.0
            AND risk_tier IS NOT NULL AND risk_tier IN ('LOW', 'MODERATE', 'HIGH', 'CRITICAL')
            AND feature_completeness_score >= 0.50
            AND error_code IS NULL
            AND error_message IS NULL
            AND jsonb_typeof(top_shap_factors) = 'array'
        ) OR (
            status = 'INSUFFICIENT_DATA'
            AND raw_score IS NULL
            AND calibrated_probability IS NULL
            AND risk_tier IS NOT NULL AND risk_tier = 'UNASSESSED_INSUFFICIENT_DATA'
            AND feature_completeness_score < 0.70
            AND error_code IS NOT NULL
            AND error_message IS NOT NULL
            AND jsonb_typeof(top_shap_factors) = 'array'
            AND jsonb_array_length(top_shap_factors) = 0
        ) OR (
            status = 'FAILED'
            AND raw_score IS NULL
            AND calibrated_probability IS NULL
            AND risk_tier IS NULL
            AND error_code IS NOT NULL
            AND error_message IS NOT NULL
            AND jsonb_typeof(top_shap_factors) = 'array'
            AND jsonb_array_length(top_shap_factors) = 0
        )
    )
);
CREATE INDEX idx_ml_prediction_logs_patient_lookup 
    ON ml_prediction_logs (organization_id, patient_id, inference_timestamp DESC);
CREATE INDEX idx_ml_prediction_logs_encounter_lookup 
    ON ml_prediction_logs (organization_id, encounter_id);

-- Trigger Function: Enforce Inference Strictly on APPROVED Models with Concurrency Lock (FOR SHARE)
CREATE OR REPLACE FUNCTION trg_ml_prediction_logs_validate_model()
RETURNS TRIGGER AS $$
DECLARE
    v_status VARCHAR(32);
    v_artifact_sha256 VARCHAR(64);
BEGIN
    -- Acquire shared row lock on referenced model version row to prevent race conditions with concurrent retirement
    SELECT status, artifact_sha256 INTO v_status, v_artifact_sha256
    FROM ml_model_versions
    WHERE id = NEW.model_version_id AND organization_id = NEW.organization_id
    FOR SHARE;

    IF v_status IS NULL THEN
        RAISE EXCEPTION 'Referenced model version (%) does not exist for organization (%).', NEW.model_version_id, NEW.organization_id;
    END IF;

    -- Predictions can ONLY be generated using an APPROVED model version
    IF v_status != 'APPROVED' THEN
        RAISE EXCEPTION 'Inference forbidden: Model version (%) has status (%), but only APPROVED model versions may generate predictions.', NEW.model_version_id, v_status;
    END IF;

    -- Ensure prediction records the exact approved artifact digest
    IF NEW.model_artifact_sha256 != v_artifact_sha256 THEN
        RAISE EXCEPTION 'Model artifact digest mismatch: Prediction records (%) but approved model version has (%).', NEW.model_artifact_sha256, v_artifact_sha256;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_validate_prediction_model
BEFORE INSERT ON ml_prediction_logs
FOR EACH ROW
EXECUTE FUNCTION trg_ml_prediction_logs_validate_model();

-- Trigger Function: Enforce Append-Only Immutability on Prediction Logs (Row-Level UPDATE/DELETE)
CREATE OR REPLACE FUNCTION trg_ml_prediction_logs_immutable()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Table ml_prediction_logs is an immutable audit log: UPDATE and DELETE operations are strictly prohibited for clinical safety and audit compliance.';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_prevent_prediction_mutation
BEFORE UPDATE OR DELETE ON ml_prediction_logs
FOR EACH ROW
EXECUTE FUNCTION trg_ml_prediction_logs_immutable();

-- Trigger Function: Enforce Statement-Level TRUNCATE Prevention on Prediction Logs
CREATE OR REPLACE FUNCTION trg_ml_prediction_logs_prevent_truncate()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Table ml_prediction_logs is an immutable audit log: TRUNCATE is prohibited for clinical safety and audit compliance.';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_prevent_prediction_truncate
BEFORE TRUNCATE ON ml_prediction_logs
FOR EACH STATEMENT
EXECUTE FUNCTION trg_ml_prediction_logs_prevent_truncate();

-- -----------------------------------------------------------------------------
-- 6. clinical_prediction_reviews: Multi-Event Clinician Review Disposition Log
-- -----------------------------------------------------------------------------
CREATE TABLE clinical_prediction_reviews (
    id VARCHAR(36) PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL,
    prediction_id VARCHAR(36) NOT NULL,
    reviewing_user_id VARCHAR(36) NOT NULL,
    reviewed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    disposition VARCHAR(64) NOT NULL,
    clinical_notes TEXT,
    override_rationale TEXT,
    CONSTRAINT uq_clinical_prediction_reviews_org_id UNIQUE (organization_id, id),
    CONSTRAINT fk_ml_reviews_org FOREIGN KEY (organization_id) 
        REFERENCES organizations(id) ON DELETE RESTRICT,
    CONSTRAINT fk_ml_reviews_prediction FOREIGN KEY (organization_id, prediction_id) 
        REFERENCES ml_prediction_logs(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_ml_reviews_user FOREIGN KEY (organization_id, reviewing_user_id) 
        REFERENCES users(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT ck_ml_reviews_disposition CHECK (
        disposition IN (
            'AGREED_HIGH_RISK_INTERVENTION_PLANNED',
            'AGREED_MONITORING_INTENSIFIED',
            'DISMISSED_CLINICALLY_INAPPROPRIATE',
            'DISMISSED_FALSE_POSITIVE',
            'DEFERRED_FURTHER_ASSESSMENT_REQUIRED',
            'REASSESSED_DISPOSITION_UPDATED'
        )
    ),
    CONSTRAINT ck_ml_reviews_override_rationale CHECK (
        disposition NOT LIKE 'DISMISSED%' OR (override_rationale IS NOT NULL AND LENGTH(override_rationale) >= 10)
    )
);
CREATE INDEX idx_clinical_reviews_prediction_time 
    ON clinical_prediction_reviews (organization_id, prediction_id, reviewed_at DESC);

-- Trigger Function: Enforce Append-Only Immutability on Clinical Reviews (Row-Level UPDATE/DELETE)
CREATE OR REPLACE FUNCTION trg_clinical_prediction_reviews_immutable()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Table clinical_prediction_reviews is append-only: UPDATE and DELETE operations are strictly prohibited for clinical audit compliance.';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_prevent_review_mutation
BEFORE UPDATE OR DELETE ON clinical_prediction_reviews
FOR EACH ROW
EXECUTE FUNCTION trg_clinical_prediction_reviews_immutable();

-- Trigger Function: Enforce Statement-Level TRUNCATE Prevention on Clinical Reviews
CREATE OR REPLACE FUNCTION trg_clinical_reviews_prevent_truncate()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Table clinical_prediction_reviews is append-only: TRUNCATE is prohibited for clinical audit compliance.';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_prevent_review_truncate
BEFORE TRUNCATE ON clinical_prediction_reviews
FOR EACH STATEMENT
EXECUTE FUNCTION trg_clinical_reviews_prevent_truncate();

-- -----------------------------------------------------------------------------
-- 7. ml_ground_truth_outcomes: Verified Longitudinal Clinical Outcome Ascertainment
-- -----------------------------------------------------------------------------
CREATE TABLE ml_ground_truth_outcomes (
    id VARCHAR(36) PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL,
    patient_id VARCHAR(36) NOT NULL,
    index_encounter_id VARCHAR(36) NOT NULL,
    prediction_id VARCHAR(36),
    target_endpoint VARCHAR(64) NOT NULL,
    outcome_state VARCHAR(32) NOT NULL,
    event_timestamp TIMESTAMPTZ,
    observation_window_days INTEGER NOT NULL DEFAULT 30,
    ascertainment_source VARCHAR(64) NOT NULL,
    component_mortality BOOLEAN NOT NULL DEFAULT FALSE,
    component_icu_admission BOOLEAN NOT NULL DEFAULT FALSE,
    component_ed_visit BOOLEAN NOT NULL DEFAULT FALSE,
    is_censored BOOLEAN NOT NULL DEFAULT FALSE,
    censoring_timestamp TIMESTAMPTZ,
    censoring_reason VARCHAR(64),
    exclusion_reason VARCHAR(64),
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_ml_outcomes_org FOREIGN KEY (organization_id) 
        REFERENCES organizations(id) ON DELETE RESTRICT,
    CONSTRAINT fk_ml_outcomes_patient FOREIGN KEY (organization_id, patient_id) 
        REFERENCES patients(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_ml_outcomes_encounter FOREIGN KEY (organization_id, patient_id, index_encounter_id) 
        REFERENCES encounters(organization_id, patient_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_ml_outcomes_prediction FOREIGN KEY (organization_id, prediction_id) 
        REFERENCES ml_prediction_logs(organization_id, id) ON DELETE SET NULL (prediction_id),
    CONSTRAINT uq_ml_outcomes_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_ml_outcomes_enc_endpoint UNIQUE (organization_id, index_encounter_id, target_endpoint),
    CONSTRAINT ck_ml_outcomes_endpoint CHECK (
        target_endpoint IN (
            '30D_UNPLANNED_READMISSION',
            '30D_SEVERE_DETERIORATION',
            '30D_POST_DISCHARGE_MORTALITY',
            '30D_DIRECT_ICU_READMISSION',
            '30D_ED_REPRESENTATION'
        )
    ),
    CONSTRAINT ck_ml_outcomes_state CHECK (
        outcome_state IN ('EVENT_OBSERVED', 'NO_EVENT_FULL_FOLLOWUP', 'CENSORED', 'EXCLUDED')
    ),
    CONSTRAINT ck_ml_outcomes_source CHECK (
        ascertainment_source IN (
            'INPATIENT_ADMISSION_REGISTRY',
            'ICU_TRANSFER_LOG',
            'VITAL_STATISTICS_DEATH_RECORD',
            'EMERGENCY_DEPARTMENT_LOG',
            'MANUAL_CHART_ABSTRACTION'
        )
    ),
    CONSTRAINT ck_ml_outcomes_obs_window CHECK (
        observation_window_days > 0
    ),
    CONSTRAINT ck_ml_outcomes_state_consistency CHECK (
        (
            outcome_state = 'EVENT_OBSERVED' 
            AND event_timestamp IS NOT NULL 
            AND is_censored = FALSE 
            AND censoring_timestamp IS NULL 
            AND censoring_reason IS NULL 
            AND exclusion_reason IS NULL
        ) OR (
            outcome_state = 'NO_EVENT_FULL_FOLLOWUP' 
            AND event_timestamp IS NULL 
            AND is_censored = FALSE 
            AND censoring_timestamp IS NULL 
            AND censoring_reason IS NULL 
            AND exclusion_reason IS NULL
            AND component_mortality = FALSE
            AND component_icu_admission = FALSE
            AND component_ed_visit = FALSE
        ) OR (
            outcome_state = 'CENSORED' 
            AND event_timestamp IS NULL 
            AND is_censored = TRUE 
            AND censoring_timestamp IS NOT NULL 
            AND censoring_reason IS NOT NULL 
            AND exclusion_reason IS NULL
            AND component_mortality = FALSE
            AND component_icu_admission = FALSE
            AND component_ed_visit = FALSE
        ) OR (
            outcome_state = 'EXCLUDED' 
            AND event_timestamp IS NULL 
            AND is_censored = FALSE 
            AND censoring_timestamp IS NULL 
            AND censoring_reason IS NULL 
            AND exclusion_reason IS NOT NULL
            AND component_mortality = FALSE
            AND component_icu_admission = FALSE
            AND component_ed_visit = FALSE
        )
    ),
    CONSTRAINT ck_ml_outcomes_component_consistency CHECK (
        (target_endpoint != '30D_SEVERE_DETERIORATION' OR outcome_state != 'EVENT_OBSERVED' OR (component_mortality = TRUE OR component_icu_admission = TRUE))
        AND (target_endpoint != '30D_POST_DISCHARGE_MORTALITY' OR outcome_state != 'EVENT_OBSERVED' OR component_mortality = TRUE)
        AND (target_endpoint != '30D_DIRECT_ICU_READMISSION' OR outcome_state != 'EVENT_OBSERVED' OR component_icu_admission = TRUE)
        AND (target_endpoint != '30D_ED_REPRESENTATION' OR outcome_state != 'EVENT_OBSERVED' OR component_ed_visit = TRUE)
    )
);
CREATE INDEX idx_ml_ground_truth_patient_time 
    ON ml_ground_truth_outcomes (organization_id, patient_id, recorded_at DESC);

-- -----------------------------------------------------------------------------
-- 8. ml_drift_metrics: Aggregated Observability & Distribution Tracking (Zero PHI)
-- -----------------------------------------------------------------------------
CREATE TABLE ml_drift_metrics (
    id VARCHAR(36) PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL,
    model_version_id VARCHAR(36) NOT NULL,
    window_start TIMESTAMPTZ NOT NULL,
    window_end TIMESTAMPTZ NOT NULL,
    population_stability_index FLOAT NOT NULL,
    feature_drift_details JSONB NOT NULL DEFAULT '{}'::jsonb,
    expected_calibration_error FLOAT,
    missingness_rates JSONB NOT NULL DEFAULT '{}'::jsonb,
    computed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_ml_drift_metrics_org_id UNIQUE (organization_id, id),
    CONSTRAINT fk_ml_drift_org FOREIGN KEY (organization_id) 
        REFERENCES organizations(id) ON DELETE RESTRICT,
    CONSTRAINT fk_ml_drift_version FOREIGN KEY (organization_id, model_version_id) 
        REFERENCES ml_model_versions(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT ck_ml_drift_window CHECK (
        window_end > window_start
    ),
    CONSTRAINT ck_ml_drift_psi_nonneg CHECK (
        population_stability_index >= 0.0
    )
);
CREATE INDEX idx_ml_drift_metrics_version_time 
    ON ml_drift_metrics (organization_id, model_version_id, computed_at DESC);

-- -----------------------------------------------------------------------------
-- 9. Role Permissions & Grant Management (Defence-in-Depth)
-- -----------------------------------------------------------------------------
REVOKE UPDATE, DELETE, TRUNCATE ON ml_model_approvals FROM medivora_app;
REVOKE UPDATE, DELETE, TRUNCATE ON clinical_prediction_reviews FROM medivora_app;
REVOKE UPDATE, DELETE, TRUNCATE ON ml_prediction_logs FROM medivora_app;
GRANT SELECT, INSERT ON ml_model_approvals TO medivora_app;
GRANT SELECT, INSERT ON clinical_prediction_reviews TO medivora_app;
GRANT SELECT, INSERT ON ml_prediction_logs TO medivora_app;
```

---

## 3. Authoritative Lifecycle State Machine & Transition Rules

```mermaid
stateDiagram-v2
    [*] --> DRAFT: Model Registration (ADMIN)
    DRAFT --> EVALUATED: Benchmark Runner validation
    EVALUATED --> CANDIDATE: Superiority verified (ADMIN)
    EVALUATED --> DRAFT: Suboptimal performance (ADMIN)
    
    CANDIDATE --> TECHNICAL_REVIEW: SUBMITTED_FOR_REVIEW event (ADMIN)
    CANDIDATE --> DRAFT: Author withdraws (ADMIN)
    
    TECHNICAL_REVIEW --> CLINICAL_REVIEW: TECHNICAL_APPROVAL event (ADMIN)
    TECHNICAL_REVIEW --> REJECTED: REJECTED event (ADMIN only)
    
    CLINICAL_REVIEW --> APPROVED: CLINICAL_APPROVAL event (DOCTOR)
    CLINICAL_REVIEW --> REJECTED: REJECTED event (DOCTOR only)
    
    REJECTED --> DRAFT: Author reopens iteration (ADMIN)
    
    APPROVED --> DEPRECATED: SUPERSEDED event (ADMIN)
    APPROVED --> RETIRED: REVOKED event (ADMIN / DOCTOR)
    
    DEPRECATED --> RETIRED: REVOKED event (ADMIN / DOCTOR)
    
    RETIRED --> [*]: Permanent Terminal State
```

### 3.1 Transition Specification Matrix

| Source Status | Permitted Target Status | Permitted Actor Role | Triggering Event / Mechanism | Database Guard & Automatic Transition Enforcement |
| :--- | :--- | :--- | :--- | :--- |
| **`DRAFT`** | `EVALUATED` | `ADMIN` | Benchmark Runner completes validation pass. | `trg_ml_model_versions_lifecycle_guard` permits. |
| **`EVALUATED`** | `CANDIDATE` | `ADMIN` | Benchmark superiority demonstrated. | `trg_ml_model_versions_lifecycle_guard` permits. |
| **`EVALUATED`** | `DRAFT` | `ADMIN` | Benchmarks suboptimal; returned for tuning. | `trg_ml_model_versions_lifecycle_guard` permits. |
| **`CANDIDATE`** | `TECHNICAL_REVIEW` | `ADMIN` | `SUBMITTED_FOR_REVIEW` logged in approvals. | **AUTOMATIC TRANSITION:** `trg_handle_approval_lifecycle_events` automatically advances model to `TECHNICAL_REVIEW`. Direct update without event blocked. |
| **`CANDIDATE`** | `DRAFT` | `ADMIN` | Author withdraws submission before review. | `trg_ml_model_versions_lifecycle_guard` permits. |
| **`TECHNICAL_REVIEW`** | `CLINICAL_REVIEW` | `ADMIN` | `TECHNICAL_APPROVAL` logged in approvals. | **AUTOMATIC TRANSITION & GUARD:** `trg_handle_approval_lifecycle_events` automatically advances model to `CLINICAL_REVIEW`. `trg_ml_model_versions_lifecycle_guard` verifies active validity and absence of subsequent rejections. |
| **`TECHNICAL_REVIEW`** | `REJECTED` | `ADMIN` *(DOCTOR barred)* | `REJECTED` logged in approvals. | **STAGE-SPECIFIC REJECTION & AUTO-TRANSITION:** `trg_validate_approval_actor` strictly requires `ADMIN`; `trg_handle_approval_lifecycle_events` automatically sets status to `REJECTED`. |
| **`CLINICAL_REVIEW`** | `APPROVED` | `DOCTOR` | `CLINICAL_APPROVAL` logged in approvals. | **AUTOMATIC TRANSITION & DUAL-APPROVAL GUARD:** `trg_handle_approval_lifecycle_events` automatically advances model to `APPROVED`. `trg_ml_model_versions_lifecycle_guard` validates sequence (`clin_seq > tech_seq`), distinct approvers (`ADMIN` and `DOCTOR`), non-author status, and absence of subsequent rejections. |
| **`CLINICAL_REVIEW`** | `REJECTED` | `DOCTOR` *(ADMIN barred)* | `REJECTED` logged in approvals. | **STAGE-SPECIFIC REJECTION & AUTO-TRANSITION:** `trg_validate_approval_actor` strictly requires `DOCTOR`; `trg_handle_approval_lifecycle_events` automatically sets status to `REJECTED`. |
| **`REJECTED`** | `DRAFT` | `ADMIN` | Author reopens iteration for code fixes. | `trg_ml_model_versions_lifecycle_guard` permits. |
| **`APPROVED`** | `DEPRECATED` | `ADMIN` | `SUPERSEDED` logged when newer model deploys. | **AUTOMATIC TRANSITION & IMMUTABILITY:** `trg_handle_approval_lifecycle_events` advances model to `DEPRECATED`. Metadata locked via `IS DISTINCT FROM`. Deletion blocked. |
| **`APPROVED`** | `RETIRED` | `ADMIN`, `DOCTOR` | `REVOKED` logged for safety recall / drift. | **AUTOMATIC TRANSITION & RETIREMENT EXCLUSIVITY:** `trg_handle_approval_lifecycle_events` decommissions model to `RETIRED`. `trg_ml_model_versions_lifecycle_guard` strictly requires `REVOKED` (exclusively; `SUPERSEDED` cannot retire). Subsequent inferences blocked. |
| **`DEPRECATED`** | `RETIRED` | `ADMIN`, `DOCTOR` | Final decommission via `REVOKED` logged. | **AUTOMATIC TRANSITION:** `trg_handle_approval_lifecycle_events` decommissions model to `RETIRED`. `trg_ml_model_versions_lifecycle_guard` strictly requires `REVOKED` event. Metadata locked. Deletion blocked. |
| **`RETIRED`** | *None* | *None* | *Terminal state.* No transitions permitted out. | **TRIGGER ENFORCED:** All transitions out are rejected. Permanent audit retention. All event insertions blocked. |

---

## 4. Database-Enforced vs Service-Enforced Governance Guarantees

| Governance Guarantee | Database Engine Level Enforcement | Service Layer Application Enforcement | Administrative / Operational Boundary |
| :--- | :--- | :--- | :--- |
| **Automatic Lifecycle Transitions** | Trigger `trg_handle_approval_lifecycle_events` automatically updates model status upon every valid approval ledger insertion (`SUBMITTED_FOR_REVIEW`, `TECHNICAL_APPROVAL`, `CLINICAL_APPROVAL`, `SUPERSEDED`, `REVOKED`, `REJECTED`). | Application services insert approval events; database engine automatically advances lifecycle state machine in the same atomic transaction. | Eliminates desynchronization between approval ledger rows and model version status. |
| **Stage-Specific Rejection Authority & NULL-Safe Roles** | Trigger `trg_validate_approval_actor` enforces that rejection during `TECHNICAL_REVIEW` requires `actor_role IS NOT DISTINCT FROM 'ADMIN'`, while rejection during `CLINICAL_REVIEW` requires `actor_role IS NOT DISTINCT FROM 'DOCTOR'`. Role verification against `users.role` uses NULL-safe `IS DISTINCT FROM`. Column `actor_role` is declared `NOT NULL`. | UI routes rejection actions to appropriate clinical or technical review workflows. | Prevents clinical users from rejecting technical builds prematurely and administrative users from overriding clinical reviews. |
| **Permanent Immutability (`APPROVED`, `DEPRECATED`, `RETIRED`)** | Pl/pgSQL trigger `trg_protect_governed_model_version` checks old status and blocks update of all 16 artifact/metadata fields using `IS DISTINCT FROM`. Trigger `trg_prevent_governed_version_delete` blocks deletion. | Application exposes no update routes for governed models. Status changes routed through lifecycle controller. | DBA hard-delete requires bypass credentials under dual-control DPO/CMO supervision. |
| **Approval Sequence & Anti-Bypass Guard** | Trigger `trg_ml_model_versions_lifecycle_guard` verifies `SUBMITTED_FOR_REVIEW` before `TECHNICAL_REVIEW`, `TECHNICAL_APPROVAL` before `CLINICAL_REVIEW`, `clin_seq > tech_seq` before `APPROVED`, `REJECTED` before `REJECTED`, `SUPERSEDED` before `DEPRECATED`, and `REVOKED` before `RETIRED`. | Service coordinates approval ledger insertion and status transition within a single atomic transaction. | Prevents out-of-order, stale, or direct SQL updates from promoting models. |
| **Approval Actor Role Integrity** | Trigger `trg_validate_approval_actor` verifies `actor_role` matches `users.role` at event time via `FOR SHARE` lock, checks permissions per event, forces `clock_timestamp()`, and blocks creator self-approval. | Session token extracted from authenticated JWT; caller cannot supply arbitrary `actor_role` or `actor_user_id`. | Privilege separation between model training engineers and clinical governance officers. |
| **Snapshot Anti-Plaintext Envelope** | Constraint `ck_ml_predictions_snapshot_envelope` requires exact 6 string keys and subtracts them (`payload - ... = '{}'::jsonb`), strictly rejecting extra plaintext keys, nulls, and numbers. | In-memory AES-256-GCM encryption before SQL insert; plaintext is never written to disk or logs. | Cloud KMS key management; decryption permission `READ_ML_SNAPSHOT` restricted to CMO/Admin. |
| **Inference Concurrency & Lock (`FOR SHARE`)** | Trigger `trg_validate_prediction_model` runs `SELECT status, artifact_sha256 ... FOR SHARE`, serializing with concurrent retirement (`FOR UPDATE`). Blocks non-approved models. | Inference service locks model version (`FOR SHARE`) and computes `hashlib.sha256(raw_bytes)` before loading artifact into memory. | Historical predictions remain permanently valid while concurrent retirement serializes cleanly. |
| **Prediction Log Immutability** | Trigger `trg_prevent_prediction_mutation` blocks `UPDATE` and `DELETE`. `REVOKE TRUNCATE` blocks truncation. | Service exposes only append/create endpoints; `PUT`/`PATCH`/`DELETE` routes do not exist. | Prevents silent overwriting of scores, risk tiers, model references, or timestamps. |

### 4.1 Automated Actor Attribution & Service Governance Architecture

In strict alignment with clinical AI safety regulations (EU AI Act High-Risk Health Systems, FDA SaMD AI/ML Action Plan), MediVora Phase 5 enforces a rigid boundary between **authorizing human actors** and **automated background execution**:

1. **Human Authorization Exclusivity:** All governance lifecycle status transitions (`SUBMITTED_FOR_REVIEW`, `TECHNICAL_APPROVAL`, `CLINICAL_APPROVAL`, `REJECTED`, `SUPERSEDED`, `REVOKED`) require authenticated human authorization with database-enforced identity and role verification (`ADMIN` or `DOCTOR`). The platform contains **zero autonomous model promotion** and **zero silent autonomous deprecation**.
2. **Explicit Deferral of Autonomous System Actions:** Background services (such as automated drift monitors, cron evaluation daemons, benchmark pipelines, and data quality watchers) are strictly barred from inserting rows into `ml_model_approvals`. The constraint `ck_ml_approvals_event_decision_pair` explicitly omits any `SYSTEM` or automated service account.
3. **Background Service Capabilities:** Automated background agents are permitted to:
   - Compute population drift and record metrics into `ml_drift_metrics`.
   - Log automated evaluation benchmarks into `ml_model_evaluations`.
   - Fire alerts and notifications into clinical administrative queues when drift or performance metrics breach predefined safety thresholds.
4. **Future Service Identity Standard:** Any future automated governance capability (e.g., emergency circuit-breaker auto-quarantine upon catastrophic data corruption) is deferred to subsequent program milestones. Implementation will require a dedicated service identity standard (e.g., mutual-TLS service principals with verifiable system credentials) and mandatory dual-human co-signing.

---

## 5. Targeted Pre-Migration Verification Test Specification

> [!NOTE]
> In strict accordance with Task 1A execution boundaries, zero DDL has been executed on the live development database (`medivora_db`). The following test cases are prepared verification specifications for post-authorization execution. Isolated unit verification has been confirmed in a temporary PostgreSQL scratch session (`test_v190_trigger_chain.py` and `test_v190_concurrent_approval_rejection.py`) with 100% pass rates across all 11 lifecycle and concurrency test cases.

### 5.1 Approval Sequencing, Anti-Bypass, Invalidation & Immutability Suite
```sql
-- Test 1.1 (Positive): Complete Automatic Governance Lifecycle Promotion via Ledger Events
-- Step A: Register model in DRAFT, benchmark to EVALUATED, set CANDIDATE
INSERT INTO ml_models (id, organization_id, model_name, model_family, task_type) VALUES ('m-e2e', 'org-1', 'Readmission_XGB', 'XGBOOST', 'BINARY_CLASSIFICATION');
INSERT INTO ml_model_versions (id, organization_id, model_id, version, created_by_user_id, status, artifact_uri, artifact_sha256, runtime_environment_version) 
VALUES ('ver-e2e', 'org-1', 'm-e2e', '1.0.0', 'usr-author-1', 'DRAFT', 's3://artifacts/m1.joblib', 'a1b2c3d4e5f60123456789abcdef0123456789abcdef0123456789abcdef0123', 'py313-v1');
UPDATE ml_model_versions SET status = 'EVALUATED' WHERE id = 'ver-e2e';
UPDATE ml_model_versions SET status = 'CANDIDATE' WHERE id = 'ver-e2e';

-- Step B: Author submits for review -> Trigger trg_handle_approval_lifecycle_events automatically transitions to TECHNICAL_REVIEW
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-sub-1', 'org-1', 'ver-e2e', 'SUBMITTED_FOR_REVIEW', 'usr-author-1', 'ADMIN', 'SUBMITTED', 'Candidate model submission');
-- VERIFY: SELECT status FROM ml_model_versions WHERE id = 'ver-e2e' -> 'TECHNICAL_REVIEW' (Automated transition verified)

-- Step C: Distinct Technical Approver (Admin) logs TECHNICAL_APPROVAL -> Automatically transitions to CLINICAL_REVIEW
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-tech-1', 'org-1', 'ver-e2e', 'TECHNICAL_APPROVAL', 'usr-admin-tech', 'ADMIN', 'APPROVED', 'Technical metrics verified');
-- VERIFY: SELECT status FROM ml_model_versions WHERE id = 'ver-e2e' -> 'CLINICAL_REVIEW' (Automated transition verified; trg_ml_model_versions_lifecycle_guard validated)

-- Step D: Clinical Approver (Doctor) logs CLINICAL_APPROVAL -> Automatically transitions to APPROVED
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-clin-1', 'org-1', 'ver-e2e', 'CLINICAL_APPROVAL', 'usr-doctor-clin', 'DOCTOR', 'APPROVED', 'Clinical safety and net benefit approved');
-- VERIFY: SELECT status FROM ml_model_versions WHERE id = 'ver-e2e' -> 'APPROVED' (Automated transition verified; clin_seq 3 > tech_seq 2, distinct approvers, author separated)

-- Test 1.2 (Negative): Stage-Specific Rejection Authority & NULL-Safe Role Violations must FAIL
-- Sub-case A: DOCTOR attempting to reject during TECHNICAL_REVIEW (must be ADMIN via IS DISTINCT FROM)
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-rej-doc-fail', 'org-1', 'ver-tech-stage', 'REJECTED', 'usr-doctor-clin', 'DOCTOR', 'REJECTED', 'Doctor premature reject');
-- EXPECT: ERROR P0001 (Role authority violation: Rejection during TECHNICAL_REVIEW requires actor_role ADMIN (attempted: DOCTOR))

-- Sub-case B: ADMIN attempting to reject during CLINICAL_REVIEW (must be DOCTOR via IS DISTINCT FROM)
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-rej-adm-fail', 'org-1', 'ver-clin-stage', 'REJECTED', 'usr-admin-tech', 'ADMIN', 'REJECTED', 'Admin late reject');
-- EXPECT: ERROR P0001 (Role authority violation: Rejection during CLINICAL_REVIEW requires actor_role DOCTOR (attempted: ADMIN))

-- Sub-case C: NULL actor_role rejected by NOT NULL column constraint and IS DISTINCT FROM check
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-null-role', 'org-1', 'ver-tech-stage', 'TECHNICAL_APPROVAL', 'usr-admin-tech', NULL, 'APPROVED', 'Null role test');
-- EXPECT: ERROR 23502 (not_null_violation) / ERROR P0001 (Role spoofing violation: Event actor_role (<NULL>) does not match verified user role (ADMIN))

-- Sub-case D: Role spoofing / mismatch rejected by IS DISTINCT FROM check
-- User usr-doctor-clin is DOCTOR, but attempts to claim actor_role = 'ADMIN' during TECHNICAL_REVIEW
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-spoof-role', 'org-1', 'ver-tech-stage', 'REJECTED', 'usr-doctor-clin', 'ADMIN', 'REJECTED', 'Spoof admin');
-- EXPECT: ERROR P0001 (Role spoofing violation: Event actor_role (ADMIN) does not match verified user role (DOCTOR) in users table)

-- Test 1.3 (Negative): Invalid Event-Decision-Role Triad Combinations must FAIL (CHECK Constraint)
-- Sub-case A: Technical approval with REJECTED
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-inv-1', 'org-1', 'ver-e2e', 'TECHNICAL_APPROVAL', 'usr-admin-tech', 'ADMIN', 'REJECTED', 'Invalid combo');
-- EXPECT: ERROR 23514 (check_violation: ck_ml_approvals_event_decision_pair)

-- Sub-case B: Clinical approval with REVOKED
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-inv-2', 'org-1', 'ver-e2e', 'CLINICAL_APPROVAL', 'usr-doctor-clin', 'DOCTOR', 'REVOKED', 'Invalid combo');
-- EXPECT: ERROR 23514 (check_violation: ck_ml_approvals_event_decision_pair)

-- Test 1.4 (Negative): Pre-Insert Event-to-Current-State Compatibility Violations must FAIL
-- Sub-case A: SUBMITTED_FOR_REVIEW in DRAFT state
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-st-1', 'org-1', 'ver-draft', 'SUBMITTED_FOR_REVIEW', 'usr-author-1', 'ADMIN', 'SUBMITTED', 'Early sub');
-- EXPECT: ERROR P0001 (State violation: SUBMITTED_FOR_REVIEW is only permitted when model status is CANDIDATE)

-- Sub-case B: TECHNICAL_APPROVAL in CANDIDATE state
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-st-2', 'org-1', 'ver-cand', 'TECHNICAL_APPROVAL', 'usr-admin-tech', 'ADMIN', 'APPROVED', 'Premature approval');
-- EXPECT: ERROR P0001 (State violation: TECHNICAL_APPROVAL is only permitted when model status is TECHNICAL_REVIEW)

-- Sub-case C: CLINICAL_APPROVAL in TECHNICAL_REVIEW state
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-st-3', 'org-1', 'ver-tech', 'CLINICAL_APPROVAL', 'usr-doctor-clin', 'DOCTOR', 'APPROVED', 'Premature approval');
-- EXPECT: ERROR P0001 (State violation: CLINICAL_APPROVAL is only permitted when model status is CLINICAL_REVIEW)

-- Sub-case D: REVOKED event on DRAFT or CANDIDATE model
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-st-4', 'org-1', 'ver-draft', 'REVOKED', 'usr-admin-tech', 'ADMIN', 'REVOKED', 'Premature recall');
-- EXPECT: ERROR P0001 (State violation: REVOKED is only permitted on governed models in status APPROVED or DEPRECATED)

-- Sub-case E: Event insertion on RETIRED model
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-st-5', 'org-1', 'ver-retired', 'REVOKED', 'usr-doctor-clin', 'DOCTOR', 'REVOKED', 'Post-retirement attempt');
-- EXPECT: ERROR P0001 (State violation: Model version ... is RETIRED; no new governance events may be recorded on a retired version)

-- Test 1.5 (Negative): Duplicate Approval Event Prevention must FAIL
-- Setup: ver-e2e already has TECHNICAL_APPROVAL (seq 2). Attempt duplicate insertion:
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-dup-tech', 'org-1', 'ver-e2e', 'TECHNICAL_APPROVAL', 'usr-admin-tech', 'ADMIN', 'APPROVED', 'Duplicate attempt');
-- EXPECT: ERROR P0001 (Duplicate event: TECHNICAL_APPROVAL has already been logged for model version)

-- Test 1.6 (Negative): Author Self-Approval must FAIL
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-self-1', 'org-1', 'ver-e2e', 'TECHNICAL_APPROVAL', 'usr-author-1', 'ADMIN', 'APPROVED', 'Self check');
-- EXPECT: ERROR P0001 (Anti-self-approval violation: Model version creator cannot approve their own model version)

-- Test 1.7 (Positive): Atomic Rollback on Failed Event leaves Zero Partial State
BEGIN;
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-fail-atomic', 'org-1', 'ver-tech', 'CLINICAL_APPROVAL', 'usr-author-1', 'DOCTOR', 'APPROVED', 'Author self approval fail');
-- Throws anti-self-approval exception
ROLLBACK;
-- VERIFY: Model version status remains unchanged, and zero approval records are committed.

-- Test 1.8 (Positive): Post-Approval Revocation automatically decommissions model to RETIRED
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-rev-e2e', 'org-1', 'ver-e2e', 'REVOKED', 'usr-doctor-clin', 'DOCTOR', 'REVOKED', 'Safety recall due to unexpected cohort shift');
-- VERIFY: SELECT status FROM ml_model_versions WHERE id = 'ver-e2e' -> 'RETIRED'
-- Subsequent inference attempt:
INSERT INTO ml_prediction_logs (id, organization_id, patient_id, encounter_id, model_version_id, model_artifact_sha256, feature_set_version, raw_score, risk_tier, calibration_version, execution_duration_ms, inference_engine, feature_snapshot_payload)
VALUES ('p-post-rev', 'org-1', 'p-1', 'enc-1', 'ver-e2e', 'a1b2c3d4e5f60123456789abcdef0123456789abcdef0123456789abcdef0123', 'v1', 0.85, 'HIGH', 'platt-v1', 12, 'ONNX', '{"key_id":"k1","key_version":"1","algorithm":"AES-256-GCM","nonce":"n123456789012345","ciphertext":"c123456789012345","auth_tag":"t123456789012345678901=="}'::jsonb);
-- EXPECT: ERROR P0001 (Inference forbidden: Model version (ver-e2e) has status (RETIRED), but only APPROVED model versions may generate predictions)

-- Test 1.9 (Negative): Reactivation of RETIRED model must FAIL (Permanent Terminal State)
UPDATE ml_model_versions SET status = 'APPROVED' WHERE id = 'ver-e2e';
-- EXPECT: ERROR P0001 (Illegal lifecycle transition from RETIRED to APPROVED)
UPDATE ml_model_versions SET status = 'DRAFT' WHERE id = 'ver-e2e';
-- EXPECT: ERROR P0001 (Illegal lifecycle transition from RETIRED to DRAFT)

-- Test 1.10 (Negative): Retirement Exclusivity - SUPERSEDED Cannot Retire Model
-- Attempting direct UPDATE to RETIRED using only a SUPERSEDED event:
UPDATE ml_model_versions SET status = 'RETIRED' WHERE id = 'ver-dep-with-super-only';
-- EXPECT: ERROR P0001 (Retirement bypass: Model version ... cannot transition to RETIRED without an immutable REVOKED event (SUPERSEDED authorises deprecation only))

-- Test 1.11 (Negative): Null-Safe Immutability (NULL-to-value and value-to-NULL changes) must FAIL
UPDATE ml_model_versions SET artifact_uri = 's3://new-bucket/weights.joblib' WHERE id = 'ver-e2e';
-- EXPECT: ERROR P0001 (Governed model version (ver-e2e) metadata, code provenance, and artifact hashes are strictly immutable in status RETIRED)

-- Test 1.12 (Negative): Foreign Key Retention (ON DELETE RESTRICT) prevents deletion
DELETE FROM ml_model_versions WHERE id = 'ver-e2e';
-- EXPECT: ERROR 23503 (foreign_key_violation: update or delete on table "ml_model_versions" violates foreign key constraint "fk_ml_approvals_version")

-- Test 1.13 (Positive): Transaction Rollback Reverts Sequence Allocation Cleanly
BEGIN;
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-roll', 'org-1', 'ver-other', 'TECHNICAL_APPROVAL', 'usr-admin-tech', 'ADMIN', 'APPROVED', 'Tentative');
ROLLBACK;
-- Next insert receives exact next unpolluted sequence number:
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('ev-next', 'org-1', 'ver-other', 'TECHNICAL_APPROVAL', 'usr-admin-tech', 'ADMIN', 'APPROVED', 'Real');
-- VERIFY: event_sequence is 1 (clean rollback, zero gap)
```

### 5.2 Concurrency & Race-Condition Test Suite

```sql
-- Scenario 2.1: Concurrent Approvals on the Same Model Version (Serialization Test)
-- Session 1:
BEGIN;
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('appr-s1', 'org-1', 'ver-conc', 'TECHNICAL_APPROVAL', 'usr-admin-1', 'ADMIN', 'APPROVED', 'Tech check');
-- Holds RowExclusiveLock on ver-conc row via FOR UPDATE

-- Session 2 (Submitted simultaneously):
BEGIN;
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('appr-s2', 'org-1', 'ver-conc', 'CLINICAL_APPROVAL', 'usr-doc-1', 'DOCTOR', 'APPROVED', 'Clin check');
-- BLOCKS: Session 2 waits for Session 1's FOR UPDATE lock to release.

-- Session 1 commits:
COMMIT; -- [Sequence 1 committed, model status advanced to CLINICAL_REVIEW]

-- Session 2 unblocks:
-- [Reads status = CLINICAL_REVIEW under FOR UPDATE lock; computes Sequence 2 strictly after Session 1]
COMMIT; -- [Sequence 2 committed, model status advanced to APPROVED]
-- VERIFY: Session 1 has seq 1, Session 2 has seq 2. Zero sequence collision. Final status is APPROVED.

-- ----------------------------------------------------------------------------

-- Scenario 2.2: Concurrent Rejection vs. Approval
-- Session 1 (Technical Reviewer Rejects in TECHNICAL_REVIEW):
BEGIN;
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('appr-rej', 'org-1', 'ver-race', 'REJECTED', 'usr-admin-1', 'ADMIN', 'REJECTED', 'Flawed methodology');
-- Model status updated to REJECTED via trg_handle_approval_lifecycle_events.

-- Session 2 (Concurrent attempt to submit TECHNICAL_APPROVAL):
BEGIN;
INSERT INTO ml_model_approvals (id, organization_id, model_version_id, event_type, actor_user_id, actor_role, review_decision, review_notes)
VALUES ('appr-race-tech', 'org-1', 'ver-race', 'TECHNICAL_APPROVAL', 'usr-admin-2', 'ADMIN', 'APPROVED', 'Approve attempt');
-- BLOCKS waiting for Session 1's FOR UPDATE lock.

-- Session 1 commits:
COMMIT;

-- Session 2 unblocks:
-- Reads committed status = 'REJECTED' under parent FOR UPDATE lock.
-- Triggers trg_ml_model_approvals_validate_actor which throws:
-- EXPECT: ERROR P0001 (State violation: TECHNICAL_APPROVAL is only permitted when model status is TECHNICAL_REVIEW (current status: REJECTED))
ROLLBACK;
-- VERIFY: Model remains REJECTED; exactly 1 event row exists (the rejection). Zero invalid state.
```

### 5.3 Snapshot Envelope Strict Typing & Plaintext Rejection Tests
```sql
-- Test 3.1 (Positive): Valid encrypted envelope with exact 6 string keys must PASS
INSERT INTO ml_prediction_logs (id, organization_id, patient_id, encounter_id, model_version_id, model_artifact_sha256, feature_set_version, raw_score, risk_tier, calibration_version, execution_duration_ms, inference_engine, feature_snapshot_payload)
VALUES ('pred-pos-1', 'org-1', 'p-1', 'enc-1', 'ver-active', 'a1b2c3d4e5f60123456789abcdef0123456789abcdef0123456789abcdef0123', 'v1', 0.85, 'HIGH', 'platt-v1', 12, 'ONNX', '{"key_id":"k123","key_version":"1","algorithm":"AES-256-GCM","nonce":"n123456789012345","ciphertext":"c123456789012345","auth_tag":"t123456789012345678901=="}'::jsonb);
-- EXPECT: SUCCESS

-- Test 3.2 (Negative): Encrypted envelope containing EXTRA PLAINTEXT KEYS must FAIL
INSERT INTO ml_prediction_logs (id, organization_id, patient_id, encounter_id, model_version_id, model_artifact_sha256, feature_set_version, raw_score, risk_tier, calibration_version, execution_duration_ms, inference_engine, feature_snapshot_payload)
VALUES ('pred-neg-1', 'org-1', 'p-1', 'enc-1', 'ver-active', 'a1b2c3d4e5f60123456789abcdef0123456789abcdef0123456789abcdef0123', 'v1', 0.85, 'HIGH', 'platt-v1', 12, 'ONNX', '{"key_id":"k123","key_version":"1","algorithm":"AES-256-GCM","nonce":"n123456789012345","ciphertext":"c123456789012345","auth_tag":"t123456789012345678901==","patient_name":"John Doe"}'::jsonb);
-- EXPECT: ERROR 23514 (check_violation: ck_ml_predictions_snapshot_envelope)

-- Test 3.3 (Negative): Envelope key with JSON null must FAIL
INSERT INTO ml_prediction_logs (id, organization_id, patient_id, encounter_id, model_version_id, model_artifact_sha256, feature_set_version, raw_score, risk_tier, calibration_version, execution_duration_ms, inference_engine, feature_snapshot_payload)
VALUES ('pred-neg-2', 'org-1', 'p-1', 'enc-1', 'ver-active', 'a1b2c3d4e5f60123456789abcdef0123456789abcdef0123456789abcdef0123', 'v1', 0.85, 'HIGH', 'platt-v1', 12, 'ONNX', '{"key_id":"k123","key_version":"1","algorithm":"AES-256-GCM","nonce":"n123456789012345","ciphertext":"c123456789012345","auth_tag":null}'::jsonb);
-- EXPECT: ERROR 23514 (check_violation: ck_ml_predictions_snapshot_envelope)

-- Test 3.4 (Negative): Envelope key with JSON number must FAIL
INSERT INTO ml_prediction_logs (id, organization_id, patient_id, encounter_id, model_version_id, model_artifact_sha256, feature_set_version, raw_score, risk_tier, calibration_version, execution_duration_ms, inference_engine, feature_snapshot_payload)
VALUES ('pred-neg-3', 'org-1', 'p-1', 'enc-1', 'ver-active', 'a1b2c3d4e5f60123456789abcdef0123456789abcdef0123456789abcdef0123', 'v1', 0.85, 'HIGH', 'platt-v1', 12, 'ONNX', '{"key_id":"k123","key_version":1,"algorithm":"AES-256-GCM","nonce":"n123456789012345","ciphertext":"c123456789012345","auth_tag":"t123456789012345678901=="}'::jsonb);
-- EXPECT: ERROR 23514 (check_violation: ck_ml_predictions_snapshot_envelope)
```

### 5.4 Prediction Log Immutability Tests
```sql
-- Test 4.1 (Negative): Attempting to alter risk_tier on ml_prediction_logs must FAIL
UPDATE ml_prediction_logs SET risk_tier = 'LOW' WHERE id = 'pred-pos-1';
-- EXPECT: ERROR P0001 (Table ml_prediction_logs is an immutable audit log: UPDATE and DELETE operations are strictly prohibited)

-- Test 4.2 (Negative): Attempting to DELETE ml_prediction_logs must FAIL
DELETE FROM ml_prediction_logs WHERE id = 'pred-pos-1';
-- EXPECT: ERROR P0001 (Table ml_prediction_logs is an immutable audit log: UPDATE and DELETE operations are strictly prohibited)
```
