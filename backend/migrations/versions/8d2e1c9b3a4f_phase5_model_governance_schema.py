"""phase5_model_governance_schema

Revision ID: 8d2e1c9b3a4f
Revises: 7c5d9e3f2a1b
Create Date: 2026-11-24 23:58:00.000000

Reconciled Phase 5 Task 1A Governance Schema Candidate (Items 1-5 Reconciled).
Single-statement op.execute() calls for strict SQLAlchemy asyncpg compatibility.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8d2e1c9b3a4f"
down_revision: Union[str, Sequence[str], None] = "7c5d9e3f2a1b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _exec(*stmts: str) -> None:
    """Execute each SQL statement individually for asyncpg prepared-statement safety."""
    for s in stmts:
        stmt = s.strip()
        if stmt:
            op.execute(sa.text(stmt))


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError(
            f"Phase 5 governance schema requires PostgreSQL 17.4. Current dialect: {bind.dialect.name}"
        )

    # =========================================================================
    # 0. Pre-flight Role Provisioning & NOLOGIN Security-Definer Roles
    # =========================================================================
    _exec("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'medivora_app') THEN
                RAISE EXCEPTION 'Required runtime role medivora_app must be provisioned before applying Phase 5 migration.';
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'medivora_deployer') THEN
                RAISE EXCEPTION 'Required deployment role medivora_deployer must be provisioned before applying Phase 5 migration.';
            END IF;

            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'medivora_auth_guardian') THEN
                CREATE ROLE medivora_auth_guardian NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'medivora_evidence_verifier') THEN
                CREATE ROLE medivora_evidence_verifier NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'medivora_evidence_superseder') THEN
                CREATE ROLE medivora_evidence_superseder NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'medivora_model_approver') THEN
                CREATE ROLE medivora_model_approver NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'medivora_ground_truth_cascader') THEN
                CREATE ROLE medivora_ground_truth_cascader NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
            END IF;

            IF EXISTS (
                SELECT 1 FROM pg_auth_members m
                JOIN pg_roles r ON m.member = r.oid
                JOIN pg_roles g ON m.roleid = g.oid
                WHERE r.rolname = 'medivora_deployer' AND g.rolname = 'medivora_auth_guardian'
            ) THEN
                REVOKE medivora_auth_guardian FROM medivora_deployer;
            END IF;
        END $$;
    """)

    # =========================================================================
    # 1. Supporting Schemas: auth_governance, clinical_evidence, model_governance
    # =========================================================================
    _exec(
        "CREATE SCHEMA auth_governance AUTHORIZATION medivora_auth_guardian;",
        "CREATE SCHEMA clinical_evidence AUTHORIZATION medivora_deployer;",
        "CREATE SCHEMA model_governance AUTHORIZATION medivora_deployer;",
        "REVOKE ALL ON SCHEMA auth_governance FROM PUBLIC, medivora_app;",
        "REVOKE CREATE ON SCHEMA public FROM PUBLIC, medivora_app;",
        """
        CREATE TABLE auth_governance.signing_keys (
            key_id VARCHAR(32) PRIMARY KEY,
            secret_key BYTEA NOT NULL,
            algorithm VARCHAR(16) NOT NULL DEFAULT 'HS256',
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            retired_at TIMESTAMPTZ,
            CONSTRAINT ck_signing_keys_alg CHECK (algorithm = 'HS256'),
            CONSTRAINT ck_signing_keys_len CHECK (octet_length(secret_key) >= 32)
        );
        """,
        "ALTER TABLE auth_governance.signing_keys OWNER TO medivora_auth_guardian;",
        "REVOKE ALL ON TABLE auth_governance.signing_keys FROM PUBLIC, medivora_app;",
        """
        CREATE TABLE auth_governance.consumed_assertion_jtis (
            jti VARCHAR(64) PRIMARY KEY,
            user_id VARCHAR(36) NOT NULL,
            organization_id VARCHAR(36) NOT NULL,
            target_id VARCHAR(36) NOT NULL,
            action VARCHAR(32) NOT NULL,
            consumed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            expires_at TIMESTAMPTZ NOT NULL
        );
        """,
        "CREATE INDEX idx_consumed_jtis_expiry ON auth_governance.consumed_assertion_jtis (expires_at);",
        "ALTER TABLE auth_governance.consumed_assertion_jtis OWNER TO medivora_auth_guardian;",
        "REVOKE ALL ON TABLE auth_governance.consumed_assertion_jtis FROM PUBLIC, medivora_app;",
        """
        CREATE FUNCTION auth_governance.constant_time_equals(a BYTEA, b BYTEA)
        RETURNS BOOLEAN
        LANGUAGE plpgsql
        IMMUTABLE
        SET search_path = auth_governance, pg_catalog, pg_temp
        AS $$
        DECLARE
            v_diff INT := 0;
            v_i INT;
        BEGIN
            IF a IS NULL OR b IS NULL OR pg_catalog.octet_length(a) <> pg_catalog.octet_length(b) THEN
                RETURN FALSE;
            END IF;
            FOR v_i IN 0 .. (pg_catalog.octet_length(a) - 1) LOOP
                v_diff := v_diff | (pg_catalog.get_byte(a, v_i) # pg_catalog.get_byte(b, v_i));
            END LOOP;
            RETURN v_diff = 0;
        END;
        $$;
        """,
        "ALTER FUNCTION auth_governance.constant_time_equals(BYTEA, BYTEA) OWNER TO medivora_auth_guardian;",
        "REVOKE ALL ON FUNCTION auth_governance.constant_time_equals(BYTEA, BYTEA) FROM PUBLIC;",
        """
        CREATE FUNCTION auth_governance.hmac_sha256_bytes(p_key BYTEA, p_msg BYTEA)
        RETURNS BYTEA
        LANGUAGE plpgsql
        IMMUTABLE
        STRICT
        SET search_path = auth_governance, pg_catalog, pg_temp
        AS $$
        DECLARE
            v_key BYTEA;
            v_ipad BYTEA := '';
            v_opad BYTEA := '';
            v_i INT;
            v_b INT;
        BEGIN
            IF pg_catalog.octet_length(p_key) > 64 THEN
                v_key := pg_catalog.sha256(p_key);
            ELSE
                v_key := p_key;
            END IF;
            WHILE pg_catalog.octet_length(v_key) < 64 LOOP
                v_key := v_key || E'\\\\x00'::bytea;
            END LOOP;
            FOR v_i IN 0..63 LOOP
                v_b := pg_catalog.get_byte(v_key, v_i);
                v_ipad := v_ipad || pg_catalog.set_byte(E'\\\\x00'::bytea, 0, v_b # 54);
                v_opad := v_opad || pg_catalog.set_byte(E'\\\\x00'::bytea, 0, v_b # 92);
            END LOOP;
            RETURN pg_catalog.sha256(v_opad || pg_catalog.sha256(v_ipad || p_msg));
        END;
        $$;
        """,
        "ALTER FUNCTION auth_governance.hmac_sha256_bytes(BYTEA, BYTEA) OWNER TO medivora_auth_guardian;",
        "REVOKE ALL ON FUNCTION auth_governance.hmac_sha256_bytes(BYTEA, BYTEA) FROM PUBLIC;",
    )

    # =========================================================================
    # 2. Evidence Ledger: public.clinical_followup_evidence_records
    # =========================================================================
    _exec(
        """
        CREATE TABLE public.clinical_followup_evidence_records (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL,
            patient_id VARCHAR(36) NOT NULL,
            index_encounter_id VARCHAR(36) NOT NULL,
            target_endpoint VARCHAR(64) NOT NULL,
            evidence_source_type VARCHAR(64) NOT NULL,
            source_feed_identifier VARCHAR(128) NOT NULL,
            source_receipt_identifier VARCHAR(128),
            raw_payload_sha256 VARCHAR(64) NOT NULL,
            surveillance_start_timestamp TIMESTAMPTZ NOT NULL,
            surveillance_end_timestamp TIMESTAMPTZ NOT NULL,
            coverage_days INTEGER NOT NULL,
            verification_status VARCHAR(32) NOT NULL DEFAULT 'UNVERIFIED',
            verified_by_user_id VARCHAR(36),
            verified_at TIMESTAMPTZ,
            superseded_by_evidence_id VARCHAR(36),
            superseded_at TIMESTAMPTZ,
            supersede_reason VARCHAR(255),
            ingested_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            provenance_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
            CONSTRAINT uq_evidence_org_id UNIQUE (organization_id, id),
            CONSTRAINT uq_evidence_unique_feed UNIQUE (organization_id, patient_id, index_encounter_id, target_endpoint, source_feed_identifier),
            CONSTRAINT fk_evidence_org FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT,
            CONSTRAINT fk_evidence_patient FOREIGN KEY (organization_id, patient_id) REFERENCES public.patients(organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_evidence_encounter FOREIGN KEY (organization_id, patient_id, index_encounter_id) REFERENCES public.encounters(organization_id, patient_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_evidence_user FOREIGN KEY (organization_id, verified_by_user_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_evidence_supersede FOREIGN KEY (organization_id, superseded_by_evidence_id) REFERENCES public.clinical_followup_evidence_records(organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT ck_evidence_status CHECK (verification_status IN ('UNVERIFIED', 'VERIFIED', 'AUDIT_FAILED', 'SUPERSEDED')),
            CONSTRAINT ck_evidence_coverage_valid CHECK (
                surveillance_end_timestamp > surveillance_start_timestamp
                AND coverage_days = (EXTRACT(DAY FROM (surveillance_end_timestamp - surveillance_start_timestamp)))::integer
                AND coverage_days >= 30
            ),
            CONSTRAINT ck_evidence_endpoint_source_valid CHECK (
                (target_endpoint = '30D_POST_DISCHARGE_MORTALITY' AND evidence_source_type IN ('STATE_DEATH_REGISTRY', 'MUNICIPAL_VITAL_RECORDS', 'PROSPECTIVE_TRIAL_SURVEILLANCE'))
                OR (target_endpoint = '30D_UNPLANNED_READMISSION' AND evidence_source_type IN ('REGIONAL_HIE_ADT_FEED', 'INTEGRATED_EHR_SYSTEM', 'ADJUDICATED_CLAIMS_POST_RUNOUT'))
                OR (target_endpoint = '30D_SEVERE_DETERIORATION' AND evidence_source_type IN ('REGIONAL_HIE_ADT_FEED', 'INTEGRATED_EHR_SYSTEM', 'STATE_DEATH_REGISTRY'))
            ),
            CONSTRAINT ck_evidence_verified_consistency CHECK (
                (verification_status = 'VERIFIED' AND verified_by_user_id IS NOT NULL AND verified_at IS NOT NULL AND source_receipt_identifier IS NOT NULL AND raw_payload_sha256 IS NOT NULL AND length(raw_payload_sha256) = 64)
                OR verification_status IN ('UNVERIFIED', 'AUDIT_FAILED', 'SUPERSEDED')
            )
        );
        """,
        "ALTER TABLE public.clinical_followup_evidence_records OWNER TO medivora_deployer;",
        """
        CREATE FUNCTION public.trg_fn_enforce_evidence_lifecycle()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        SET search_path = public, pg_catalog, pg_temp
        AS $fn$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.verification_status <> 'UNVERIFIED' THEN
                    RAISE EXCEPTION 'Privilege violation: Evidence records must be inserted with status UNVERIFIED.';
                END IF;
                IF NEW.verified_by_user_id IS NOT NULL OR NEW.verified_at IS NOT NULL OR NEW.source_receipt_identifier IS NOT NULL THEN
                    RAISE EXCEPTION 'Privilege violation: verification columns must be NULL on initial insertion.';
                END IF;
                IF NEW.superseded_by_evidence_id IS NOT NULL OR NEW.superseded_at IS NOT NULL OR NEW.supersede_reason IS NOT NULL THEN
                    RAISE EXCEPTION 'Privilege violation: superseding columns must be NULL on initial insertion.';
                END IF;
            ELSIF TG_OP = 'UPDATE' THEN
                IF OLD.verification_status = 'UNVERIFIED' AND NEW.verification_status = 'VERIFIED' THEN
                    IF current_user <> 'medivora_evidence_verifier' THEN
                        RAISE EXCEPTION 'Privilege violation: Promotion requires clinical_evidence.promote_evidence_to_verified() (current_user: %).', current_user;
                    END IF;
                    IF NEW.id <> OLD.id OR NEW.organization_id <> OLD.organization_id OR NEW.patient_id <> OLD.patient_id
                       OR NEW.index_encounter_id <> OLD.index_encounter_id OR NEW.target_endpoint <> OLD.target_endpoint
                       OR NEW.evidence_source_type <> OLD.evidence_source_type OR NEW.source_feed_identifier <> OLD.source_feed_identifier
                       OR NEW.raw_payload_sha256 <> OLD.raw_payload_sha256 OR NEW.surveillance_start_timestamp <> OLD.surveillance_start_timestamp
                       OR NEW.surveillance_end_timestamp <> OLD.surveillance_end_timestamp OR NEW.coverage_days <> OLD.coverage_days
                       OR NEW.provenance_metadata IS DISTINCT FROM OLD.provenance_metadata THEN
                        RAISE EXCEPTION 'Immutability violation: Ingestion fields cannot be altered during verification promotion.';
                    END IF;
                ELSIF OLD.verification_status = 'VERIFIED' AND NEW.verification_status = 'SUPERSEDED' THEN
                    IF current_user <> 'medivora_evidence_superseder' THEN
                        RAISE EXCEPTION 'Privilege violation: Superseding requires clinical_evidence.supersede_verified_evidence() (current_user: %).', current_user;
                    END IF;
                    IF NEW.id <> OLD.id OR NEW.organization_id <> OLD.organization_id OR NEW.patient_id <> OLD.patient_id
                       OR NEW.index_encounter_id <> OLD.index_encounter_id OR NEW.target_endpoint <> OLD.target_endpoint
                       OR NEW.evidence_source_type <> OLD.evidence_source_type OR NEW.source_feed_identifier <> OLD.source_feed_identifier
                       OR NEW.source_receipt_identifier IS DISTINCT FROM OLD.source_receipt_identifier
                       OR NEW.raw_payload_sha256 <> OLD.raw_payload_sha256 OR NEW.surveillance_start_timestamp <> OLD.surveillance_start_timestamp
                       OR NEW.surveillance_end_timestamp <> OLD.surveillance_end_timestamp OR NEW.coverage_days <> OLD.coverage_days
                       OR NEW.verified_by_user_id IS DISTINCT FROM OLD.verified_by_user_id OR NEW.verified_at IS DISTINCT FROM OLD.verified_at
                       OR NEW.ingested_at <> OLD.ingested_at OR NEW.provenance_metadata IS DISTINCT FROM OLD.provenance_metadata THEN
                        RAISE EXCEPTION 'Immutability violation: Historical fields cannot be altered during superseding transition.';
                    END IF;
                ELSIF OLD.verification_status IN ('VERIFIED', 'SUPERSEDED') THEN
                    RAISE EXCEPTION 'Immutability violation: Evidence record (%) in status (%) cannot be modified.', OLD.id, OLD.verification_status;
                ELSE
                    RAISE EXCEPTION 'Privilege violation: Unauthorized status transition from % to %.', OLD.verification_status, NEW.verification_status;
                END IF;
            ELSIF TG_OP = 'DELETE' THEN
                IF OLD.verification_status IN ('VERIFIED', 'SUPERSEDED') THEN
                    RAISE EXCEPTION 'Immutability violation: Evidence record (%) in status (%) cannot be deleted.', OLD.id, OLD.verification_status;
                END IF;
            END IF;
            RETURN NEW;
        END;
        $fn$;
        """,
        "ALTER FUNCTION public.trg_fn_enforce_evidence_lifecycle() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_fn_enforce_evidence_lifecycle() FROM PUBLIC;",
        """
        CREATE TRIGGER trg_enforce_evidence_lifecycle
        BEFORE INSERT OR UPDATE OR DELETE ON public.clinical_followup_evidence_records
        FOR EACH ROW
        EXECUTE FUNCTION public.trg_fn_enforce_evidence_lifecycle();
        """,
        """
        CREATE FUNCTION public.trg_fn_evidence_prevent_truncate()
        RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Table clinical_followup_evidence_records cannot be truncated.';
        END;
        $$;
        """,
        "ALTER FUNCTION public.trg_fn_evidence_prevent_truncate() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_fn_evidence_prevent_truncate() FROM PUBLIC;",
        """
        CREATE TRIGGER trg_prevent_evidence_truncate
        BEFORE TRUNCATE ON public.clinical_followup_evidence_records
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.trg_fn_evidence_prevent_truncate();
        """,
        """
        CREATE FUNCTION auth_governance.verify_and_consume_evidence_assertion(
            p_assertion TEXT,
            p_expected_org_id VARCHAR,
            p_expected_action VARCHAR,
            p_expected_target_id VARCHAR,
            p_expected_pld_hash VARCHAR DEFAULT NULL,
            p_expected_replacement_id VARCHAR DEFAULT NULL
        ) RETURNS VARCHAR
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = auth_governance, public, pg_catalog, pg_temp
        AS $fn$
        DECLARE
            v_parts TEXT[];
            v_h_padded TEXT;
            v_p_padded TEXT;
            v_rem INT;
            v_header JSONB;
            v_payload JSONB;
            v_key_id VARCHAR(32);
            v_secret BYTEA;
            v_provided_sig BYTEA;
            v_expected_sig BYTEA;
            v_sub VARCHAR(36);
            v_org VARCHAR(36);
            v_role VARCHAR(32);
            v_aud VARCHAR(64);
            v_iss VARCHAR(64);
            v_pur VARCHAR(64);
            v_act VARCHAR(32);
            v_target VARCHAR(36);
            v_replacement VARCHAR(36);
            v_pld_hash VARCHAR(64);
            v_jti VARCHAR(64);
            v_iat BIGINT;
            v_nbf BIGINT;
            v_exp BIGINT;
            v_now BIGINT;
            v_db_role VARCHAR(32);
            v_db_active BOOLEAN;
        BEGIN
            IF p_assertion IS NULL OR length(trim(p_assertion)) = 0 THEN
                RAISE EXCEPTION 'Authentication context missing: Identity assertion token is required.';
            END IF;
            v_parts := string_to_array(p_assertion, '.');
            IF array_length(v_parts, 1) != 3 THEN
                RAISE EXCEPTION 'Malformed identity assertion: Must contain 3 segments.';
            END IF;

            v_h_padded := replace(replace(v_parts[1], '-', '+'), '_', '/');
            v_rem := length(v_h_padded) % 4;
            IF v_rem = 2 THEN v_h_padded := v_h_padded || '=='; ELSIF v_rem = 3 THEN v_h_padded := v_h_padded || '='; END IF;
            v_p_padded := replace(replace(v_parts[2], '-', '+'), '_', '/');
            v_rem := length(v_p_padded) % 4;
            IF v_rem = 2 THEN v_p_padded := v_p_padded || '=='; ELSIF v_rem = 3 THEN v_p_padded := v_p_padded || '='; END IF;

            BEGIN
                v_header := convert_from(pg_catalog.decode(v_h_padded, 'base64'), 'UTF8')::jsonb;
                v_payload := convert_from(pg_catalog.decode(v_p_padded, 'base64'), 'UTF8')::jsonb;
            EXCEPTION WHEN OTHERS THEN
                RAISE EXCEPTION 'Cryptographic decoding error: Invalid Base64URL or JSON in assertion.';
            END;

            IF (v_header->>'alg') IS DISTINCT FROM 'HS256' OR (v_header->>'typ') IS DISTINCT FROM 'MEDIVORA-ASSERTION-V1' THEN
                RAISE EXCEPTION 'Unsupported token header alg/typ.';
            END IF;

            v_key_id := v_header->>'kid';
            SELECT secret_key INTO v_secret FROM auth_governance.signing_keys
            WHERE key_id = v_key_id AND is_active = TRUE AND (retired_at IS NULL OR retired_at > clock_timestamp());
            IF v_secret IS NULL THEN
                RAISE EXCEPTION 'Signing key (%) inactive, retired, or unknown.', v_key_id;
            END IF;

            IF length(v_parts[3]) != 64 OR v_parts[3] ~* '[^0-9a-f]' THEN
                RAISE EXCEPTION 'Malformed hexadecimal signature digest.';
            END IF;
            v_provided_sig := pg_catalog.decode(v_parts[3], 'hex');
            v_expected_sig := auth_governance.hmac_sha256_bytes(v_secret, pg_catalog.convert_to(v_parts[1] || '.' || v_parts[2], 'UTF8'));
            IF NOT auth_governance.constant_time_equals(v_expected_sig, v_provided_sig) THEN
                RAISE EXCEPTION 'Cryptographic signature verification failed.';
            END IF;

            v_sub := v_payload->>'sub'; v_org := v_payload->>'org'; v_role := v_payload->>'role';
            v_aud := v_payload->>'aud'; v_iss := v_payload->>'iss'; v_pur := v_payload->>'pur';
            v_act := v_payload->>'act'; v_target := v_payload->>'target';
            v_replacement := v_payload->>'replacement'; v_pld_hash := v_payload->>'pld_hash';
            v_jti := v_payload->>'jti';
            v_iat := (v_payload->>'iat')::bigint; v_nbf := (v_payload->>'nbf')::bigint; v_exp := (v_payload->>'exp')::bigint;
            v_now := EXTRACT(EPOCH FROM clock_timestamp())::bigint;

            IF v_sub IS NULL OR v_org IS NULL OR v_role IS NULL OR v_aud IS NULL OR v_iss IS NULL OR v_pur IS NULL
               OR v_act IS NULL OR v_target IS NULL OR v_jti IS NULL OR v_iat IS NULL OR v_nbf IS NULL OR v_exp IS NULL THEN
                RAISE EXCEPTION 'Incomplete identity assertion claims.';
            END IF;
            IF v_iss IS DISTINCT FROM 'medivora-auth-authority' OR v_aud IS DISTINCT FROM 'medivora-clinical-evidence' THEN
                RAISE EXCEPTION 'Issuer/audience mismatch.';
            END IF;
            IF p_expected_action = 'VERIFY_EVIDENCE' AND (v_act IS DISTINCT FROM 'VERIFY_EVIDENCE' OR v_pur IS DISTINCT FROM 'evidence_verification') THEN
                RAISE EXCEPTION 'Operation/purpose mismatch for VERIFY_EVIDENCE.';
            ELSIF p_expected_action = 'SUPERSEDE_EVIDENCE' AND (v_act IS DISTINCT FROM 'SUPERSEDE_EVIDENCE' OR v_pur IS DISTINCT FROM 'evidence_superseding') THEN
                RAISE EXCEPTION 'Operation/purpose mismatch for SUPERSEDE_EVIDENCE.';
            ELSIF p_expected_action NOT IN ('VERIFY_EVIDENCE', 'SUPERSEDE_EVIDENCE') THEN
                RAISE EXCEPTION 'Invalid expected action (%).', p_expected_action;
            END IF;
            IF (v_exp - v_iat) > 300 OR v_now > v_exp OR v_now < v_nbf OR v_iat > (v_now + 30) THEN
                RAISE EXCEPTION 'Assertion temporal validity check failed.';
            END IF;
            IF v_org IS DISTINCT FROM p_expected_org_id OR v_target IS DISTINCT FROM p_expected_target_id THEN
                RAISE EXCEPTION 'Tenant/resource mismatch: claimed (%, %) != expected (%, %).', v_org, v_target, p_expected_org_id, p_expected_target_id;
            END IF;
            IF p_expected_pld_hash IS NOT NULL AND v_pld_hash IS DISTINCT FROM p_expected_pld_hash THEN
                RAISE EXCEPTION 'Payload digest mismatch.';
            END IF;
            IF p_expected_replacement_id IS NOT NULL AND v_replacement IS DISTINCT FROM p_expected_replacement_id THEN
                RAISE EXCEPTION 'Replacement ID mismatch.';
            END IF;

            SELECT role, is_active INTO v_db_role, v_db_active FROM public.users
            WHERE id = v_sub AND organization_id = p_expected_org_id;
            IF NOT FOUND OR v_db_active IS FALSE OR v_db_role IS DISTINCT FROM v_role THEN
                RAISE EXCEPTION 'Authorization/directory mismatch for user (%).', v_sub;
            END IF;
            IF v_role NOT IN ('REGISTRAR', 'CHIEF_MEDICAL_OFFICER', 'QUALITY_DIRECTOR') THEN
                RAISE EXCEPTION 'Role (%) lacks evidence certification authority.', v_role;
            END IF;

            IF EXISTS (SELECT 1 FROM auth_governance.consumed_assertion_jtis WHERE jti = v_jti) THEN
                RAISE EXCEPTION 'Assertion replay violation: jti (%) already consumed.', v_jti;
            END IF;
            INSERT INTO auth_governance.consumed_assertion_jtis (jti, user_id, organization_id, target_id, action, expires_at)
            VALUES (v_jti, v_sub, p_expected_org_id, p_expected_target_id, p_expected_action, to_timestamp(v_exp));

            RETURN v_sub;
        END;
        $fn$;
        """,
        "ALTER FUNCTION auth_governance.verify_and_consume_evidence_assertion(TEXT, VARCHAR, VARCHAR, VARCHAR, VARCHAR, VARCHAR) OWNER TO medivora_auth_guardian;",
        "REVOKE ALL ON FUNCTION auth_governance.verify_and_consume_evidence_assertion(TEXT, VARCHAR, VARCHAR, VARCHAR, VARCHAR, VARCHAR) FROM PUBLIC;",
        """
        CREATE FUNCTION clinical_evidence.promote_evidence_to_verified(
            p_evidence_id VARCHAR,
            p_organization_id VARCHAR,
            p_assertion_token TEXT,
            p_external_receipt_id VARCHAR,
            p_payload_sha256 VARCHAR
        ) RETURNS BOOLEAN
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = clinical_evidence, auth_governance, public, pg_catalog, pg_temp
        AS $fn$
        DECLARE
            v_verifier_user_id VARCHAR(36);
            v_stored_hash VARCHAR(64);
            v_current_status VARCHAR(32);
        BEGIN
            IF p_external_receipt_id IS NULL OR length(trim(p_external_receipt_id)) < 8 THEN
                RAISE EXCEPTION 'Provenance violation: External receipt missing or malformed.';
            END IF;
            SELECT raw_payload_sha256, verification_status INTO v_stored_hash, v_current_status
            FROM public.clinical_followup_evidence_records
            WHERE id = p_evidence_id AND organization_id = p_organization_id FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Evidence record (%) not found in org (%).', p_evidence_id, p_organization_id;
            END IF;
            IF v_current_status <> 'UNVERIFIED' THEN
                RAISE EXCEPTION 'Lifecycle violation: Only UNVERIFIED records can be promoted (current: %).', v_current_status;
            END IF;
            IF v_stored_hash <> p_payload_sha256 THEN
                RAISE EXCEPTION 'Cryptographic digest mismatch.';
            END IF;

            v_verifier_user_id := auth_governance.verify_and_consume_evidence_assertion(
                p_assertion_token, p_organization_id, 'VERIFY_EVIDENCE', p_evidence_id, p_payload_sha256, NULL
            );

            UPDATE public.clinical_followup_evidence_records
            SET verification_status = 'VERIFIED',
                verified_by_user_id = v_verifier_user_id,
                verified_at = clock_timestamp(),
                source_receipt_identifier = p_external_receipt_id
            WHERE id = p_evidence_id AND organization_id = p_organization_id;
            RETURN TRUE;
        END;
        $fn$;
        """,
        "ALTER FUNCTION clinical_evidence.promote_evidence_to_verified(VARCHAR, VARCHAR, TEXT, VARCHAR, VARCHAR) OWNER TO medivora_evidence_verifier;",
        "REVOKE ALL ON FUNCTION clinical_evidence.promote_evidence_to_verified(VARCHAR, VARCHAR, TEXT, VARCHAR, VARCHAR) FROM PUBLIC;",
        """
        CREATE FUNCTION clinical_evidence.supersede_verified_evidence(
            p_old_evidence_id VARCHAR,
            p_new_evidence_id VARCHAR,
            p_organization_id VARCHAR,
            p_assertion_token TEXT,
            p_reason VARCHAR
        ) RETURNS BOOLEAN
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = clinical_evidence, auth_governance, public, pg_catalog, pg_temp
        AS $fn$
        DECLARE
            v_revoker_user_id VARCHAR(36);
            v_old_status VARCHAR(32); v_old_patient VARCHAR(36); v_old_enc VARCHAR(36); v_old_endpoint VARCHAR(64);
            v_new_status VARCHAR(32); v_new_org VARCHAR(36); v_new_patient VARCHAR(36); v_new_enc VARCHAR(36);
            v_new_endpoint VARCHAR(64); v_new_source VARCHAR(64); v_new_receipt VARCHAR(128);
            v_new_metadata JSONB; v_new_superseded_by VARCHAR(36);
        BEGIN
            IF p_reason IS NULL OR length(trim(p_reason)) < 5 THEN
                RAISE EXCEPTION 'Reason violation: Supersede reason must be >= 5 characters.';
            END IF;
            IF p_old_evidence_id = p_new_evidence_id THEN
                RAISE EXCEPTION 'Integrity violation: Cannot supersede evidence record with itself.';
            END IF;

            IF p_old_evidence_id < p_new_evidence_id THEN
                SELECT verification_status, patient_id, index_encounter_id, target_endpoint
                INTO v_old_status, v_old_patient, v_old_enc, v_old_endpoint
                FROM public.clinical_followup_evidence_records WHERE id = p_old_evidence_id AND organization_id = p_organization_id FOR UPDATE;
                SELECT verification_status, organization_id, patient_id, index_encounter_id, target_endpoint,
                       evidence_source_type, source_receipt_identifier, provenance_metadata, superseded_by_evidence_id
                INTO v_new_status, v_new_org, v_new_patient, v_new_enc, v_new_endpoint,
                     v_new_source, v_new_receipt, v_new_metadata, v_new_superseded_by
                FROM public.clinical_followup_evidence_records WHERE id = p_new_evidence_id FOR UPDATE;
            ELSE
                SELECT verification_status, organization_id, patient_id, index_encounter_id, target_endpoint,
                       evidence_source_type, source_receipt_identifier, provenance_metadata, superseded_by_evidence_id
                INTO v_new_status, v_new_org, v_new_patient, v_new_enc, v_new_endpoint,
                     v_new_source, v_new_receipt, v_new_metadata, v_new_superseded_by
                FROM public.clinical_followup_evidence_records WHERE id = p_new_evidence_id FOR UPDATE;
                SELECT verification_status, patient_id, index_encounter_id, target_endpoint
                INTO v_old_status, v_old_patient, v_old_enc, v_old_endpoint
                FROM public.clinical_followup_evidence_records WHERE id = p_old_evidence_id AND organization_id = p_organization_id FOR UPDATE;
            END IF;

            IF v_old_status IS NULL THEN RAISE EXCEPTION 'Target evidence (%) not found in org (%).', p_old_evidence_id, p_organization_id; END IF;
            IF v_old_status <> 'VERIFIED' THEN RAISE EXCEPTION 'Lifecycle violation: Only VERIFIED records can be superseded (current: %).', v_old_status; END IF;
            IF v_new_status IS NULL THEN RAISE EXCEPTION 'Replacement evidence (%) not found.', p_new_evidence_id; END IF;
            IF v_new_org <> p_organization_id THEN RAISE EXCEPTION 'Tenant security violation on replacement evidence.'; END IF;
            IF v_new_patient <> v_old_patient OR v_new_enc <> v_old_enc OR v_new_endpoint <> v_old_endpoint THEN
                RAISE EXCEPTION 'Linkage violation: Replacement scope does not match target evidence.';
            END IF;
            IF v_new_status <> 'VERIFIED' OR v_new_superseded_by IS NOT NULL THEN
                RAISE EXCEPTION 'Lifecycle violation: Replacement must be active VERIFIED evidence.';
            END IF;
            IF v_new_receipt IS NULL OR length(trim(v_new_receipt)) < 8 OR v_new_metadata IS NULL OR v_new_metadata = '{}'::jsonb THEN
                RAISE EXCEPTION 'Provenance violation: Replacement lacks receipt or provenance metadata.';
            END IF;

            v_revoker_user_id := auth_governance.verify_and_consume_evidence_assertion(
                p_assertion_token, p_organization_id, 'SUPERSEDE_EVIDENCE', p_old_evidence_id, NULL, p_new_evidence_id
            );

            UPDATE public.clinical_followup_evidence_records
            SET verification_status = 'SUPERSEDED',
                superseded_by_evidence_id = p_new_evidence_id,
                superseded_at = clock_timestamp(),
                supersede_reason = p_reason
            WHERE id = p_old_evidence_id AND organization_id = p_organization_id AND verification_status = 'VERIFIED';
            RETURN TRUE;
        END;
        $fn$;
        """,
        "ALTER FUNCTION clinical_evidence.supersede_verified_evidence(VARCHAR, VARCHAR, VARCHAR, TEXT, VARCHAR) OWNER TO medivora_evidence_superseder;",
        "REVOKE ALL ON FUNCTION clinical_evidence.supersede_verified_evidence(VARCHAR, VARCHAR, VARCHAR, TEXT, VARCHAR) FROM PUBLIC;",
    )

    # =========================================================================
    # 3. Eight Reconciled Model Governance Tables
    # =========================================================================
    # Table 1: ml_models
    _exec(
        """
        CREATE TABLE public.ml_models (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL,
            model_name VARCHAR(64) NOT NULL,
            task_type VARCHAR(64) NOT NULL,
            clinical_domain VARCHAR(64) NOT NULL,
            description TEXT,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT fk_ml_models_org FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT,
            CONSTRAINT uq_ml_models_org_id UNIQUE (organization_id, id),
            CONSTRAINT uq_ml_models_org_name UNIQUE (organization_id, model_name),
            CONSTRAINT ck_ml_models_task_type CHECK (task_type IN ('BINARY_CLASSIFICATION', 'SURVIVAL_ANALYSIS', 'TIME_SERIES_FORECAST', 'REGRESSION')),
            CONSTRAINT ck_ml_models_domain CHECK (clinical_domain IN ('READMISSION', 'DETERIORATION', 'CARE_GAP', 'CAPACITY_FORECAST', 'MORTALITY'))
        );
        """,
        "ALTER TABLE public.ml_models OWNER TO medivora_deployer;",
        "CREATE INDEX idx_ml_models_org_domain ON public.ml_models (organization_id, clinical_domain) WHERE is_active = TRUE;",
        """
        CREATE FUNCTION public.trg_ml_models_set_updated_at()
        RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN
            NEW.updated_at := clock_timestamp();
            RETURN NEW;
        END;
        $$;
        """,
        "ALTER FUNCTION public.trg_ml_models_set_updated_at() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_models_set_updated_at() FROM PUBLIC;",
        """
        CREATE TRIGGER trg_ml_models_updated_at
        BEFORE UPDATE ON public.ml_models
        FOR EACH ROW EXECUTE FUNCTION public.trg_ml_models_set_updated_at();
        """,
    )

    # Table 2: ml_model_versions
    _exec(
        """
        CREATE TABLE public.ml_model_versions (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL,
            model_id VARCHAR(36) NOT NULL,
            version VARCHAR(32) NOT NULL,
            model_purpose TEXT NOT NULL,
            target_endpoint VARCHAR(64) NOT NULL,
            target_definition TEXT NOT NULL,
            intended_use_specification TEXT NOT NULL,
            prohibited_use_limitations TEXT NOT NULL,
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
            created_by_user_id VARCHAR(36) NOT NULL,
            status VARCHAR(32) NOT NULL DEFAULT 'DRAFT',
            registered_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT fk_ml_model_versions_org FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT,
            CONSTRAINT fk_ml_model_versions_model FOREIGN KEY (organization_id, model_id) REFERENCES public.ml_models(organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_ml_model_versions_creator FOREIGN KEY (organization_id, created_by_user_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT uq_ml_model_versions_org_id UNIQUE (organization_id, id),
            CONSTRAINT uq_ml_model_versions_model_ver UNIQUE (organization_id, model_id, version),
            CONSTRAINT ck_ml_model_versions_status CHECK (status IN ('DRAFT', 'EVALUATED', 'CANDIDATE', 'TECHNICAL_REVIEW', 'CLINICAL_REVIEW', 'APPROVED', 'REJECTED', 'DEPRECATED', 'RETIRED')),
            CONSTRAINT ck_ml_model_versions_endpoint CHECK (target_endpoint IN ('30D_UNPLANNED_READMISSION', '30D_SEVERE_DETERIORATION', '30D_POST_DISCHARGE_MORTALITY', '30D_DIRECT_ICU_READMISSION', '30D_ED_REPRESENTATION')),
            CONSTRAINT ck_ml_model_versions_sha256_fmt CHECK (artifact_sha256 ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_ml_model_versions_data_sha_fmt CHECK (training_dataset_sha256 ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_ml_model_versions_commit_fmt CHECK (training_code_commit_hash ~ '^[0-9a-f]{40}$')
        );
        """,
        "ALTER TABLE public.ml_model_versions OWNER TO medivora_deployer;",
        "CREATE INDEX idx_ml_model_versions_lookup ON public.ml_model_versions (organization_id, model_id, status);",
    )

    # Table 3: ml_model_approvals + triggers + gateway
    _exec(
        """
        CREATE TABLE public.ml_model_approvals (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL,
            model_version_id VARCHAR(36) NOT NULL,
            event_sequence INT NOT NULL,
            event_type VARCHAR(32) NOT NULL,
            actor_user_id VARCHAR(36) NOT NULL,
            actor_role VARCHAR(32) NOT NULL,
            artifact_sha256 VARCHAR(64) NOT NULL,
            assertion_jti VARCHAR(64) NOT NULL,
            assertion_receipt VARCHAR(64) NOT NULL,
            review_decision VARCHAR(32) NOT NULL,
            review_notes TEXT NOT NULL,
            ethical_bias_attestation TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT uq_ml_model_approvals_version_seq UNIQUE (organization_id, model_version_id, event_sequence),
            CONSTRAINT uq_ml_model_approvals_jti UNIQUE (assertion_jti),
            CONSTRAINT fk_ml_approvals_org FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT,
            CONSTRAINT fk_ml_approvals_version FOREIGN KEY (organization_id, model_version_id) REFERENCES public.ml_model_versions(organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_ml_approvals_actor FOREIGN KEY (organization_id, actor_user_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT ck_ml_approvals_artifact_sha_fmt CHECK (artifact_sha256 ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_ml_approvals_receipt_fmt CHECK (assertion_receipt ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_ml_approvals_event_decision_pair CHECK (
                (event_type = 'SUBMITTED_FOR_REVIEW' AND review_decision = 'SUBMITTED'  AND actor_role = 'ADMIN') OR
                (event_type = 'TECHNICAL_APPROVAL'   AND review_decision = 'APPROVED'   AND actor_role = 'ADMIN') OR
                (event_type = 'CLINICAL_APPROVAL'    AND review_decision = 'APPROVED'   AND actor_role IN ('DOCTOR', 'CHIEF_MEDICAL_OFFICER')) OR
                (event_type = 'REJECTED'             AND review_decision = 'REJECTED'   AND actor_role IN ('ADMIN', 'DOCTOR', 'CHIEF_MEDICAL_OFFICER')) OR
                (event_type = 'REVOKED'              AND review_decision = 'REVOKED'    AND actor_role IN ('ADMIN', 'DOCTOR', 'CHIEF_MEDICAL_OFFICER')) OR
                (event_type = 'SUPERSEDED'           AND review_decision = 'SUPERSEDED' AND actor_role = 'ADMIN')
            )
        );
        """,
        "ALTER TABLE public.ml_model_approvals OWNER TO medivora_deployer;",
        "CREATE INDEX idx_ml_model_approvals_version ON public.ml_model_approvals (organization_id, model_version_id, event_sequence DESC);",
        """
        CREATE FUNCTION public.trg_ml_model_versions_lifecycle_guard()
        RETURNS TRIGGER LANGUAGE plpgsql SET search_path = public, pg_catalog, pg_temp AS $$
        DECLARE
            v_tech_approver VARCHAR(36); v_tech_seq INT;
            v_clin_approver VARCHAR(36); v_clin_seq INT;
        BEGIN
            IF NEW.status != OLD.status THEN
                IF (OLD.status = 'DRAFT' AND NEW.status != 'EVALUATED') OR
                   (OLD.status = 'EVALUATED' AND NEW.status NOT IN ('CANDIDATE', 'DRAFT')) OR
                   (OLD.status = 'CANDIDATE' AND NEW.status != 'TECHNICAL_REVIEW') OR
                   (OLD.status = 'TECHNICAL_REVIEW' AND NEW.status NOT IN ('CLINICAL_REVIEW', 'REJECTED')) OR
                   (OLD.status = 'CLINICAL_REVIEW' AND NEW.status NOT IN ('APPROVED', 'REJECTED')) OR
                   (OLD.status = 'REJECTED') OR
                   (OLD.status = 'APPROVED' AND NEW.status NOT IN ('DEPRECATED', 'RETIRED')) OR
                   (OLD.status = 'DEPRECATED' AND NEW.status != 'RETIRED') OR
                   (OLD.status = 'RETIRED') THEN
                    RAISE EXCEPTION 'Illegal lifecycle transition from % to % for model version %.', OLD.status, NEW.status, OLD.id;
                END IF;
                IF OLD.status = 'EVALUATED' AND NEW.status = 'CANDIDATE' THEN NEW.registered_at := clock_timestamp(); END IF;
                IF OLD.status = 'CANDIDATE' AND NEW.status = 'TECHNICAL_REVIEW' AND NOT EXISTS (
                    SELECT 1 FROM public.ml_model_approvals WHERE organization_id = NEW.organization_id AND model_version_id = NEW.id AND event_type = 'SUBMITTED_FOR_REVIEW'
                ) THEN RAISE EXCEPTION 'Submission bypass.'; END IF;
                IF OLD.status = 'TECHNICAL_REVIEW' AND NEW.status = 'CLINICAL_REVIEW' THEN
                    SELECT actor_user_id, event_sequence INTO v_tech_approver, v_tech_seq FROM public.ml_model_approvals
                    WHERE organization_id = NEW.organization_id AND model_version_id = NEW.id AND event_type = 'TECHNICAL_APPROVAL' AND review_decision = 'APPROVED'
                    ORDER BY event_sequence DESC LIMIT 1;
                    IF v_tech_approver IS NULL THEN RAISE EXCEPTION 'Missing TECHNICAL_APPROVAL.'; END IF;
                    IF EXISTS (SELECT 1 FROM public.ml_model_approvals WHERE organization_id = NEW.organization_id AND model_version_id = NEW.id AND event_type = 'REJECTED' AND event_sequence > v_tech_seq) THEN
                        RAISE EXCEPTION 'Technical approval invalidated.';
                    END IF;
                END IF;
                IF OLD.status IN ('TECHNICAL_REVIEW', 'CLINICAL_REVIEW') AND NEW.status = 'REJECTED' AND NOT EXISTS (
                    SELECT 1 FROM public.ml_model_approvals WHERE organization_id = NEW.organization_id AND model_version_id = NEW.id AND event_type = 'REJECTED'
                ) THEN RAISE EXCEPTION 'Missing REJECTED event.'; END IF;
                IF NEW.status = 'APPROVED' THEN
                    SELECT actor_user_id, event_sequence INTO v_tech_approver, v_tech_seq FROM public.ml_model_approvals
                    WHERE organization_id = NEW.organization_id AND model_version_id = NEW.id AND event_type = 'TECHNICAL_APPROVAL' AND review_decision = 'APPROVED' ORDER BY event_sequence DESC LIMIT 1;
                    SELECT actor_user_id, event_sequence INTO v_clin_approver, v_clin_seq FROM public.ml_model_approvals
                    WHERE organization_id = NEW.organization_id AND model_version_id = NEW.id AND event_type = 'CLINICAL_APPROVAL' AND review_decision = 'APPROVED' ORDER BY event_sequence DESC LIMIT 1;
                    IF v_tech_approver IS NULL OR v_clin_approver IS NULL OR v_clin_seq <= v_tech_seq OR v_tech_approver = v_clin_approver OR v_tech_approver = NEW.created_by_user_id OR v_clin_approver = NEW.created_by_user_id THEN
                        RAISE EXCEPTION 'Approval bypass or separation-of-duties violation.';
                    END IF;
                END IF;
                IF OLD.status = 'APPROVED' AND NEW.status = 'DEPRECATED' AND NOT EXISTS (
                    SELECT 1 FROM public.ml_model_approvals WHERE organization_id = NEW.organization_id AND model_version_id = NEW.id AND event_type = 'SUPERSEDED'
                ) THEN RAISE EXCEPTION 'Missing SUPERSEDED event.'; END IF;
                IF NEW.status = 'RETIRED' AND NOT EXISTS (
                    SELECT 1 FROM public.ml_model_approvals WHERE organization_id = NEW.organization_id AND model_version_id = NEW.id AND event_type = 'REVOKED'
                ) THEN RAISE EXCEPTION 'Missing REVOKED event.'; END IF;
            END IF;

            IF OLD.status NOT IN ('DRAFT', 'EVALUATED') THEN
                IF NEW.artifact_uri IS DISTINCT FROM OLD.artifact_uri OR NEW.artifact_sha256 IS DISTINCT FROM OLD.artifact_sha256 OR
                   NEW.model_purpose IS DISTINCT FROM OLD.model_purpose OR NEW.target_endpoint IS DISTINCT FROM OLD.target_endpoint OR
                   NEW.target_definition IS DISTINCT FROM OLD.target_definition OR NEW.intended_use_specification IS DISTINCT FROM OLD.intended_use_specification OR
                   NEW.prohibited_use_limitations IS DISTINCT FROM OLD.prohibited_use_limitations OR NEW.feature_set_version IS DISTINCT FROM OLD.feature_set_version OR
                   NEW.hyperparameters IS DISTINCT FROM OLD.hyperparameters OR NEW.training_dataset_summary IS DISTINCT FROM OLD.training_dataset_summary OR
                   NEW.evaluation_metrics IS DISTINCT FROM OLD.evaluation_metrics OR NEW.training_code_repository IS DISTINCT FROM OLD.training_code_repository OR
                   NEW.training_code_commit_hash IS DISTINCT FROM OLD.training_code_commit_hash OR NEW.training_environment_spec IS DISTINCT FROM OLD.training_environment_spec OR
                   NEW.training_dataset_uri IS DISTINCT FROM OLD.training_dataset_uri OR NEW.training_dataset_sha256 IS DISTINCT FROM OLD.training_dataset_sha256 OR
                   NEW.created_by_user_id IS DISTINCT FROM OLD.created_by_user_id OR NEW.version IS DISTINCT FROM OLD.version OR
                   NEW.model_id IS DISTINCT FROM OLD.model_id OR NEW.organization_id IS DISTINCT FROM OLD.organization_id OR
                   NEW.registered_at IS DISTINCT FROM OLD.registered_at THEN
                    RAISE EXCEPTION 'Model version (%) artifact and registration provenance are strictly immutable in status %.', OLD.id, OLD.status;
                END IF;
            END IF;
            NEW.updated_at := clock_timestamp();
            RETURN NEW;
        END;
        $$;
        """,
        "ALTER FUNCTION public.trg_ml_model_versions_lifecycle_guard() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_model_versions_lifecycle_guard() FROM PUBLIC;",
        "CREATE TRIGGER trg_protect_governed_model_version BEFORE UPDATE ON public.ml_model_versions FOR EACH ROW EXECUTE FUNCTION public.trg_ml_model_versions_lifecycle_guard();",
        """
        CREATE FUNCTION public.trg_ml_model_versions_prevent_delete() RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.status != 'DRAFT' THEN RAISE EXCEPTION 'Cannot delete model version (%) in status %.', OLD.id, OLD.status; END IF;
            RETURN OLD;
        END;
        $$;
        """,
        "ALTER FUNCTION public.trg_ml_model_versions_prevent_delete() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_model_versions_prevent_delete() FROM PUBLIC;",
        "CREATE TRIGGER trg_prevent_governed_version_delete BEFORE DELETE ON public.ml_model_versions FOR EACH ROW EXECUTE FUNCTION public.trg_ml_model_versions_prevent_delete();",
        """
        CREATE FUNCTION public.trg_ml_model_versions_prevent_truncate() RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Table ml_model_versions cannot be truncated.'; END; $$;
        """,
        "ALTER FUNCTION public.trg_ml_model_versions_prevent_truncate() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_model_versions_prevent_truncate() FROM PUBLIC;",
        "CREATE TRIGGER trg_prevent_governed_version_truncate BEFORE TRUNCATE ON public.ml_model_versions FOR EACH STATEMENT EXECUTE FUNCTION public.trg_ml_model_versions_prevent_truncate();",
        """
        CREATE FUNCTION public.trg_ml_model_approvals_validate_actor()
        RETURNS TRIGGER LANGUAGE plpgsql SET search_path = public, auth_governance, pg_catalog, pg_temp AS $$
        DECLARE
            v_creator_id VARCHAR(36); v_user_role VARCHAR(32); v_is_active BOOLEAN;
            v_model_status VARCHAR(32); v_target_artifact_sha VARCHAR(64);
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM auth_governance.consumed_assertion_jtis
                WHERE jti = NEW.assertion_jti AND organization_id = NEW.organization_id
                  AND user_id = NEW.actor_user_id AND target_id = NEW.model_version_id
                  AND action = NEW.event_type AND expires_at >= clock_timestamp()
            ) THEN
                RAISE EXCEPTION 'Cryptographic assertion invalid or unbound.';
            END IF;
            SELECT status, created_by_user_id, artifact_sha256 INTO v_model_status, v_creator_id, v_target_artifact_sha
            FROM public.ml_model_versions WHERE id = NEW.model_version_id AND organization_id = NEW.organization_id FOR UPDATE;
            IF v_model_status IS NULL THEN RAISE EXCEPTION 'Model version not found.'; END IF;
            IF NEW.artifact_sha256 != v_target_artifact_sha THEN RAISE EXCEPTION 'Artifact digest mismatch.'; END IF;
            IF v_model_status IN ('RETIRED', 'REJECTED') THEN RAISE EXCEPTION 'Model version in terminal status %.', v_model_status; END IF;
            IF NEW.event_type = 'SUBMITTED_FOR_REVIEW' AND v_model_status != 'CANDIDATE' THEN RAISE EXCEPTION 'State violation.'; END IF;
            IF NEW.event_type = 'TECHNICAL_APPROVAL' AND v_model_status != 'TECHNICAL_REVIEW' THEN RAISE EXCEPTION 'State violation.'; END IF;
            IF NEW.event_type = 'CLINICAL_APPROVAL' AND v_model_status != 'CLINICAL_REVIEW' THEN RAISE EXCEPTION 'State violation.'; END IF;
            IF NEW.event_type = 'REJECTED' THEN
                IF v_model_status NOT IN ('TECHNICAL_REVIEW', 'CLINICAL_REVIEW') THEN RAISE EXCEPTION 'State violation.'; END IF;
                IF v_model_status = 'TECHNICAL_REVIEW' AND NEW.actor_role != 'ADMIN' THEN RAISE EXCEPTION 'Role authority violation.'; END IF;
                IF v_model_status = 'CLINICAL_REVIEW' AND NEW.actor_role NOT IN ('DOCTOR', 'CHIEF_MEDICAL_OFFICER') THEN RAISE EXCEPTION 'Role authority violation.'; END IF;
            END IF;
            IF NEW.event_type = 'SUPERSEDED' AND v_model_status != 'APPROVED' THEN RAISE EXCEPTION 'State violation.'; END IF;
            IF NEW.event_type = 'REVOKED' AND v_model_status NOT IN ('APPROVED', 'DEPRECATED') THEN RAISE EXCEPTION 'State violation.'; END IF;
            IF NEW.event_type IN ('TECHNICAL_APPROVAL', 'CLINICAL_APPROVAL') AND NEW.actor_user_id = v_creator_id THEN
                RAISE EXCEPTION 'Anti-self-approval violation.';
            END IF;

            PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtext('user_role:' || NEW.actor_user_id));
            SELECT role, is_active INTO v_user_role, v_is_active FROM public.users
            WHERE id = NEW.actor_user_id AND organization_id = NEW.organization_id;
            IF v_user_role IS NULL OR v_is_active IS NOT TRUE OR NEW.actor_role IS DISTINCT FROM v_user_role THEN
                RAISE EXCEPTION 'Actor missing, inactive, or role mismatch.';
            END IF;
            SELECT COALESCE(MAX(event_sequence), 0) + 1 INTO NEW.event_sequence
            FROM public.ml_model_approvals WHERE model_version_id = NEW.model_version_id AND organization_id = NEW.organization_id;
            NEW.created_at := clock_timestamp();
            RETURN NEW;
        END;
        $$;
        """,
        "ALTER FUNCTION public.trg_ml_model_approvals_validate_actor() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_model_approvals_validate_actor() FROM PUBLIC;",
        "CREATE TRIGGER trg_validate_approval_actor BEFORE INSERT ON public.ml_model_approvals FOR EACH ROW EXECUTE FUNCTION public.trg_ml_model_approvals_validate_actor();",
        """
        CREATE FUNCTION public.trg_ml_model_approvals_immutable() RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Table ml_model_approvals is append-only.'; END; $$;
        """,
        "ALTER FUNCTION public.trg_ml_model_approvals_immutable() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_model_approvals_immutable() FROM PUBLIC;",
        "CREATE TRIGGER trg_prevent_approval_mutation BEFORE UPDATE OR DELETE ON public.ml_model_approvals FOR EACH ROW EXECUTE FUNCTION public.trg_ml_model_approvals_immutable();",
        """
        CREATE FUNCTION public.trg_ml_model_approvals_prevent_truncate() RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Table ml_model_approvals is append-only.'; END; $$;
        """,
        "ALTER FUNCTION public.trg_ml_model_approvals_prevent_truncate() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_model_approvals_prevent_truncate() FROM PUBLIC;",
        "CREATE TRIGGER trg_prevent_approval_truncate BEFORE TRUNCATE ON public.ml_model_approvals FOR EACH STATEMENT EXECUTE FUNCTION public.trg_ml_model_approvals_prevent_truncate();",
        """
        CREATE FUNCTION public.trg_ml_model_approvals_handle_lifecycle_events() RETURNS TRIGGER LANGUAGE plpgsql SET search_path = public, pg_catalog, pg_temp AS $$
        BEGIN
            IF NEW.event_type = 'SUBMITTED_FOR_REVIEW' THEN UPDATE public.ml_model_versions SET status = 'TECHNICAL_REVIEW' WHERE id = NEW.model_version_id AND organization_id = NEW.organization_id;
            ELSIF NEW.event_type = 'TECHNICAL_APPROVAL' THEN UPDATE public.ml_model_versions SET status = 'CLINICAL_REVIEW' WHERE id = NEW.model_version_id AND organization_id = NEW.organization_id;
            ELSIF NEW.event_type = 'CLINICAL_APPROVAL' THEN UPDATE public.ml_model_versions SET status = 'APPROVED' WHERE id = NEW.model_version_id AND organization_id = NEW.organization_id;
            ELSIF NEW.event_type = 'SUPERSEDED' THEN UPDATE public.ml_model_versions SET status = 'DEPRECATED' WHERE id = NEW.model_version_id AND organization_id = NEW.organization_id;
            ELSIF NEW.event_type = 'REVOKED' THEN UPDATE public.ml_model_versions SET status = 'RETIRED' WHERE id = NEW.model_version_id AND organization_id = NEW.organization_id;
            ELSIF NEW.event_type = 'REJECTED' THEN UPDATE public.ml_model_versions SET status = 'REJECTED' WHERE id = NEW.model_version_id AND organization_id = NEW.organization_id;
            END IF;
            RETURN NEW;
        END;
        $$;
        """,
        "ALTER FUNCTION public.trg_ml_model_approvals_handle_lifecycle_events() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_model_approvals_handle_lifecycle_events() FROM PUBLIC;",
        "CREATE TRIGGER trg_handle_approval_lifecycle_events AFTER INSERT ON public.ml_model_approvals FOR EACH ROW EXECUTE FUNCTION public.trg_ml_model_approvals_handle_lifecycle_events();",
        """
        CREATE FUNCTION auth_governance.verify_and_consume_model_assertion(
            p_token TEXT, p_expected_org VARCHAR, p_expected_action VARCHAR, p_expected_target_id VARCHAR, p_expected_artifact_sha VARCHAR
        ) RETURNS TABLE(verified_sub VARCHAR, verified_role VARCHAR, verified_jti VARCHAR, verified_receipt VARCHAR)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = auth_governance, public, pg_catalog, pg_temp AS $fn$
        DECLARE
            v_parts TEXT[]; v_h_pad TEXT; v_p_pad TEXT; v_rem INT;
            v_header JSONB; v_payload JSONB; v_kid VARCHAR; v_secret BYTEA;
            v_expected_sig BYTEA; v_provided_sig BYTEA; v_now BIGINT;
            v_jti VARCHAR; v_sub VARCHAR; v_org VARCHAR; v_role VARCHAR; v_act VARCHAR; v_target VARCHAR;
            v_user_role VARCHAR; v_user_active BOOLEAN;
        BEGIN
            IF p_token IS NULL OR length(p_token) < 20 THEN RAISE EXCEPTION 'Missing or malformed token.'; END IF;
            v_parts := string_to_array(p_token, '.');
            IF array_length(v_parts, 1) <> 3 THEN RAISE EXCEPTION 'Invalid token segment structure.'; END IF;
            v_h_pad := replace(replace(v_parts[1], '-', '+'), '_', '/'); v_rem := length(v_h_pad) % 4;
            IF v_rem = 2 THEN v_h_pad := v_h_pad || '=='; ELSIF v_rem = 3 THEN v_h_pad := v_h_pad || '='; END IF;
            v_p_pad := replace(replace(v_parts[2], '-', '+'), '_', '/'); v_rem := length(v_p_pad) % 4;
            IF v_rem = 2 THEN v_p_pad := v_p_pad || '=='; ELSIF v_rem = 3 THEN v_p_pad := v_p_pad || '='; END IF;
            v_header := convert_from(pg_catalog.decode(v_h_pad, 'base64'), 'UTF8')::jsonb;
            v_payload := convert_from(pg_catalog.decode(v_p_pad, 'base64'), 'UTF8')::jsonb;
            v_kid := v_header->>'kid';
            IF (v_header->>'alg') <> 'HS256' OR v_kid IS NULL THEN RAISE EXCEPTION 'Unsupported alg or missing kid.'; END IF;
            SELECT secret_key INTO v_secret FROM auth_governance.signing_keys WHERE key_id = v_kid AND is_active = TRUE;
            IF v_secret IS NULL THEN RAISE EXCEPTION 'Signing key (%) not active.', v_kid; END IF;
            IF length(v_parts[3]) != 64 OR v_parts[3] ~* '[^0-9a-f]' THEN RAISE EXCEPTION 'Invalid signature hex.'; END IF;
            v_provided_sig := pg_catalog.decode(v_parts[3], 'hex');
            v_expected_sig := auth_governance.hmac_sha256_bytes(v_secret, pg_catalog.convert_to(v_parts[1] || '.' || v_parts[2], 'UTF8'));
            IF NOT auth_governance.constant_time_equals(v_expected_sig, v_provided_sig) THEN RAISE EXCEPTION 'Invalid HMAC signature.'; END IF;

            v_now := extract(epoch FROM clock_timestamp())::bigint;
            IF (v_payload->>'exp')::bigint < v_now OR (v_payload->>'nbf')::bigint > v_now THEN RAISE EXCEPTION 'Token expired/not valid.'; END IF;
            IF (v_payload->>'iss') <> 'medivora-auth-authority' OR (v_payload->>'aud') <> 'medivora-model-governance' THEN RAISE EXCEPTION 'Invalid iss/aud.'; END IF;
            v_jti := v_payload->>'jti'; v_sub := v_payload->>'sub'; v_org := v_payload->>'org';
            v_role := v_payload->>'role'; v_act := v_payload->>'act'; v_target := v_payload->>'target';
            IF v_org <> p_expected_org OR v_act <> p_expected_action OR v_target <> p_expected_target_id THEN
                RAISE EXCEPTION 'Tenant/resource binding error.';
            END IF;
            IF (v_payload->>'pld_hash') IS DISTINCT FROM p_expected_artifact_sha THEN RAISE EXCEPTION 'Artifact digest binding error.'; END IF;
            SELECT role, is_active INTO v_user_role, v_user_active FROM public.users WHERE id = v_sub AND organization_id = v_org;
            IF v_user_role IS NULL OR v_user_active IS NOT TRUE OR v_user_role <> v_role THEN RAISE EXCEPTION 'Identity directory mismatch.'; END IF;
            INSERT INTO auth_governance.consumed_assertion_jtis (jti, organization_id, user_id, target_id, action, consumed_at, expires_at)
            VALUES (v_jti, v_org, v_sub, v_target, v_act, clock_timestamp(), to_timestamp((v_payload->>'exp')::bigint));
            verified_sub := v_sub; verified_role := v_user_role; verified_jti := v_jti;
            verified_receipt := pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(p_token, 'UTF8')), 'hex');
            RETURN NEXT;
        END;
        $fn$;
        """,
        "ALTER FUNCTION auth_governance.verify_and_consume_model_assertion(TEXT, VARCHAR, VARCHAR, VARCHAR, VARCHAR) OWNER TO medivora_auth_guardian;",
        "REVOKE ALL ON FUNCTION auth_governance.verify_and_consume_model_assertion(TEXT, VARCHAR, VARCHAR, VARCHAR, VARCHAR) FROM PUBLIC;",
        """
        CREATE FUNCTION model_governance.record_model_approval_event(
            p_approval_id VARCHAR, p_organization_id VARCHAR, p_model_version_id VARCHAR, p_event_type VARCHAR,
            p_artifact_sha256 VARCHAR, p_review_decision VARCHAR, p_review_notes TEXT, p_assertion_token TEXT,
            p_ethical_bias_attestation TEXT DEFAULT NULL
        ) RETURNS VARCHAR
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = model_governance, auth_governance, public, pg_catalog, pg_temp AS $fn$
        DECLARE v_res RECORD;
        BEGIN
            SELECT * INTO v_res FROM auth_governance.verify_and_consume_model_assertion(
                p_assertion_token, p_organization_id, p_event_type, p_model_version_id, p_artifact_sha256
            );
            INSERT INTO public.ml_model_approvals (
                id, organization_id, model_version_id, event_sequence, event_type, actor_user_id, actor_role,
                artifact_sha256, assertion_jti, assertion_receipt, review_decision, review_notes, ethical_bias_attestation
            ) VALUES (
                p_approval_id, p_organization_id, p_model_version_id, 0, p_event_type, v_res.verified_sub, v_res.verified_role,
                p_artifact_sha256, v_res.verified_jti, v_res.verified_receipt, p_review_decision, p_review_notes, p_ethical_bias_attestation
            );
            RETURN p_approval_id;
        END;
        $fn$;
        """,
        "ALTER FUNCTION model_governance.record_model_approval_event(VARCHAR, VARCHAR, VARCHAR, VARCHAR, VARCHAR, VARCHAR, TEXT, TEXT, TEXT) OWNER TO medivora_model_approver;",
        "REVOKE ALL ON FUNCTION model_governance.record_model_approval_event(VARCHAR, VARCHAR, VARCHAR, VARCHAR, VARCHAR, VARCHAR, TEXT, TEXT, TEXT) FROM PUBLIC;",
    )

    # Table 4: ml_feature_definitions
    _exec(
        """
        CREATE TABLE public.ml_feature_definitions (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL,
            feature_name VARCHAR(64) NOT NULL,
            feature_version VARCHAR(32) NOT NULL DEFAULT 'v1',
            feature_group VARCHAR(64) NOT NULL,
            data_type VARCHAR(32) NOT NULL,
            unit_of_measure VARCHAR(32),
            source_table VARCHAR(64) NOT NULL,
            source_column VARCHAR(64) NOT NULL,
            temporal_window_hours INTEGER NOT NULL,
            lookahead_restriction_hours INTEGER NOT NULL DEFAULT 0,
            is_available_at_prediction_time BOOLEAN NOT NULL DEFAULT TRUE,
            availability_latency_minutes INTEGER NOT NULL DEFAULT 0,
            missingness_handling VARCHAR(64) NOT NULL,
            imputation_strategy VARCHAR(64) NOT NULL,
            default_imputation_value TEXT,
            query_specification TEXT NOT NULL,
            value_constraints JSONB NOT NULL DEFAULT '{}'::jsonb,
            clinical_rationale TEXT NOT NULL,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT fk_ml_feature_defs_org FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT,
            CONSTRAINT uq_ml_feature_defs_org_id UNIQUE (organization_id, id),
            CONSTRAINT uq_ml_feature_defs_org_name_ver UNIQUE (organization_id, feature_name, feature_version),
            CONSTRAINT ck_ml_feature_defs_group CHECK (feature_group IN ('DEMOGRAPHICS', 'VITALS_DYNAMICS', 'LABORATORY', 'ENCOUNTER_HISTORY', 'CARE_COMPANION')),
            CONSTRAINT ck_ml_feature_defs_data_type CHECK (data_type IN ('FLOAT', 'INTEGER', 'BOOLEAN', 'CATEGORICAL')),
            CONSTRAINT ck_ml_feature_defs_temporal_win CHECK (temporal_window_hours > 0),
            CONSTRAINT ck_ml_feature_defs_lookahead CHECK (lookahead_restriction_hours <= 0),
            CONSTRAINT ck_ml_feature_defs_latency CHECK (availability_latency_minutes >= 0),
            CONSTRAINT ck_ml_feature_defs_imputation CHECK (imputation_strategy IN ('MEDIAN', 'MEAN', 'MODE', 'FORWARD_FILL', 'ZERO', 'EXCLUDE_SAMPLE', 'INDICATOR_MISSING'))
        );
        """,
        "ALTER TABLE public.ml_feature_definitions OWNER TO medivora_deployer;",
        """
        CREATE FUNCTION public.trg_ml_feature_definitions_immutable() RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Feature definitions are immutable once registered.'; END; $$;
        """,
        "ALTER FUNCTION public.trg_ml_feature_definitions_immutable() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_feature_definitions_immutable() FROM PUBLIC;",
        "CREATE TRIGGER trg_prevent_feature_mutation BEFORE UPDATE OR DELETE ON public.ml_feature_definitions FOR EACH ROW EXECUTE FUNCTION public.trg_ml_feature_definitions_immutable();",
        """
        CREATE FUNCTION public.trg_ml_feature_definitions_prevent_truncate() RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Table ml_feature_definitions cannot be truncated.'; END; $$;
        """,
        "ALTER FUNCTION public.trg_ml_feature_definitions_prevent_truncate() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_feature_definitions_prevent_truncate() FROM PUBLIC;",
        "CREATE TRIGGER trg_prevent_feature_truncate BEFORE TRUNCATE ON public.ml_feature_definitions FOR EACH STATEMENT EXECUTE FUNCTION public.trg_ml_feature_definitions_prevent_truncate();",
    )

    # Table 5: ml_prediction_logs
    _exec(
        """
        CREATE TABLE public.ml_prediction_logs (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL,
            patient_id VARCHAR(36) NOT NULL,
            encounter_id VARCHAR(36) NOT NULL,
            model_version_id VARCHAR(36) NOT NULL,
            prediction_endpoint VARCHAR(64) NOT NULL,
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
            CONSTRAINT fk_ml_predictions_org FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT,
            CONSTRAINT fk_ml_predictions_patient FOREIGN KEY (organization_id, patient_id) REFERENCES public.patients(organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_ml_predictions_encounter FOREIGN KEY (organization_id, patient_id, encounter_id) REFERENCES public.encounters(organization_id, patient_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_ml_predictions_model_version FOREIGN KEY (organization_id, model_version_id) REFERENCES public.ml_model_versions(organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT uq_ml_predictions_org_id UNIQUE (organization_id, id),
            CONSTRAINT ck_ml_predictions_endpoint CHECK (prediction_endpoint IN ('30D_UNPLANNED_READMISSION', '30D_SEVERE_DETERIORATION', '30D_POST_DISCHARGE_MORTALITY', '30D_DIRECT_ICU_READMISSION', '30D_ED_REPRESENTATION')),
            CONSTRAINT ck_ml_predictions_canon_alg CHECK (canonicalization_algorithm = 'RFC_8785_CANONICAL_JSON_V1'),
            CONSTRAINT ck_ml_predictions_completeness CHECK (feature_completeness_score >= 0.0 AND feature_completeness_score <= 1.0),
            CONSTRAINT ck_ml_predictions_digest_fmt CHECK (input_snapshot_digest ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_ml_predictions_artifact_hash_fmt CHECK (model_artifact_sha256 ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_ml_predictions_extraction_commit_fmt CHECK (extraction_code_version ~ '^[0-9a-f]{40}$'),
            CONSTRAINT ck_ml_predictions_temporal_order CHECK (
                feature_availability_timestamp <= prediction_index_timestamp
                AND feature_extraction_timestamp >= prediction_index_timestamp
                AND inference_timestamp >= feature_extraction_timestamp
            ),
            CONSTRAINT ck_ml_predictions_snapshot_envelope CHECK (
                jsonb_typeof(feature_snapshot_payload) = 'object'
                AND feature_snapshot_payload ? 'key_id' AND feature_snapshot_payload ? 'key_version'
                AND feature_snapshot_payload ? 'algorithm' AND feature_snapshot_payload ? 'nonce'
                AND feature_snapshot_payload ? 'ciphertext' AND feature_snapshot_payload ? 'auth_tag'
                AND (feature_snapshot_payload - 'key_id' - 'key_version' - 'algorithm' - 'nonce' - 'ciphertext' - 'auth_tag' = '{}'::jsonb)
                AND jsonb_typeof(feature_snapshot_payload->'key_id') = 'string'
                AND jsonb_typeof(feature_snapshot_payload->'key_version') = 'string'
                AND jsonb_typeof(feature_snapshot_payload->'algorithm') = 'string'
                AND jsonb_typeof(feature_snapshot_payload->'nonce') = 'string'
                AND jsonb_typeof(feature_snapshot_payload->'ciphertext') = 'string'
                AND jsonb_typeof(feature_snapshot_payload->'auth_tag') = 'string'
                AND feature_snapshot_payload->>'algorithm' = 'AES-256-GCM'
                AND length(feature_snapshot_payload->>'key_id') >= 4
                AND length(feature_snapshot_payload->>'key_version') >= 1
                AND (feature_snapshot_payload->>'nonce') ~ '^[A-Za-z0-9+/]{16}$'
                AND length(feature_snapshot_payload->>'ciphertext') >= 16
                AND (feature_snapshot_payload->>'ciphertext') ~ '^[A-Za-z0-9+/=]+$'
                AND (feature_snapshot_payload->>'auth_tag') ~ '^[A-Za-z0-9+/]{22}==$'
            ),
            CONSTRAINT ck_ml_predictions_status_consistency CHECK (
                (status = 'SUCCESS' AND raw_score IS NOT NULL AND raw_score >= 0.0 AND raw_score <= 1.0 AND calibrated_probability IS NOT NULL AND calibrated_probability >= 0.0 AND calibrated_probability <= 1.0 AND risk_tier IS NOT NULL AND risk_tier IN ('LOW', 'MODERATE', 'HIGH', 'CRITICAL') AND feature_completeness_score >= 0.70 AND error_code IS NULL AND error_message IS NULL AND jsonb_typeof(top_shap_factors) = 'array' AND jsonb_array_length(top_shap_factors) >= 1)
                OR (status = 'DEGRADED_FALLBACK' AND raw_score IS NOT NULL AND raw_score >= 0.0 AND raw_score <= 1.0 AND calibrated_probability IS NOT NULL AND calibrated_probability >= 0.0 AND calibrated_probability <= 1.0 AND risk_tier IS NOT NULL AND risk_tier IN ('LOW', 'MODERATE', 'HIGH', 'CRITICAL') AND feature_completeness_score >= 0.50 AND error_code IS NULL AND error_message IS NULL AND jsonb_typeof(top_shap_factors) = 'array')
                OR (status = 'INSUFFICIENT_DATA' AND raw_score IS NULL AND calibrated_probability IS NULL AND risk_tier IS NOT NULL AND risk_tier = 'UNASSESSED_INSUFFICIENT_DATA' AND feature_completeness_score < 0.70 AND error_code IS NOT NULL AND error_message IS NOT NULL AND jsonb_typeof(top_shap_factors) = 'array' AND jsonb_array_length(top_shap_factors) = 0)
                OR (status = 'FAILED' AND raw_score IS NULL AND calibrated_probability IS NULL AND risk_tier IS NULL AND error_code IS NOT NULL AND error_message IS NOT NULL AND jsonb_typeof(top_shap_factors) = 'array' AND jsonb_array_length(top_shap_factors) = 0)
            )
        );
        """,
        "ALTER TABLE public.ml_prediction_logs OWNER TO medivora_deployer;",
        "CREATE INDEX idx_ml_prediction_logs_patient_lookup ON public.ml_prediction_logs (organization_id, patient_id, inference_timestamp DESC);",
        "CREATE INDEX idx_ml_prediction_logs_encounter_lookup ON public.ml_prediction_logs (organization_id, encounter_id);",
        """
        CREATE FUNCTION public.trg_ml_prediction_logs_validate_model()
        RETURNS TRIGGER LANGUAGE plpgsql SET search_path = public, pg_catalog, pg_temp AS $$
        DECLARE v_status VARCHAR(32); v_sha VARCHAR(64); v_ep VARCHAR(64); v_fv VARCHAR(32);
        BEGIN
            SELECT status, artifact_sha256, target_endpoint, feature_set_version INTO v_status, v_sha, v_ep, v_fv
            FROM public.ml_model_versions WHERE id = NEW.model_version_id AND organization_id = NEW.organization_id FOR SHARE;
            IF v_status IS NULL THEN RAISE EXCEPTION 'Model version not found.'; END IF;
            IF v_status != 'APPROVED' THEN RAISE EXCEPTION 'Only APPROVED model versions may infer (current: %).', v_status; END IF;
            IF NEW.model_artifact_sha256 != v_sha THEN RAISE EXCEPTION 'Artifact digest mismatch.'; END IF;
            IF NEW.prediction_endpoint != v_ep THEN RAISE EXCEPTION 'Endpoint mismatch.'; END IF;
            IF NEW.feature_set_version != v_fv THEN RAISE EXCEPTION 'Feature set mismatch.'; END IF;
            RETURN NEW;
        END;
        $$;
        """,
        "ALTER FUNCTION public.trg_ml_prediction_logs_validate_model() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_prediction_logs_validate_model() FROM PUBLIC;",
        "CREATE TRIGGER trg_validate_prediction_model BEFORE INSERT ON public.ml_prediction_logs FOR EACH ROW EXECUTE FUNCTION public.trg_ml_prediction_logs_validate_model();",
        """
        CREATE FUNCTION public.trg_ml_prediction_logs_immutable() RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Table ml_prediction_logs is an immutable audit log.'; END; $$;
        """,
        "ALTER FUNCTION public.trg_ml_prediction_logs_immutable() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_prediction_logs_immutable() FROM PUBLIC;",
        "CREATE TRIGGER trg_prevent_prediction_mutation BEFORE UPDATE OR DELETE ON public.ml_prediction_logs FOR EACH ROW EXECUTE FUNCTION public.trg_ml_prediction_logs_immutable();",
        """
        CREATE FUNCTION public.trg_ml_prediction_logs_prevent_truncate() RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Table ml_prediction_logs is an immutable audit log.'; END; $$;
        """,
        "ALTER FUNCTION public.trg_ml_prediction_logs_prevent_truncate() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_prediction_logs_prevent_truncate() FROM PUBLIC;",
        "CREATE TRIGGER trg_prevent_prediction_truncate BEFORE TRUNCATE ON public.ml_prediction_logs FOR EACH STATEMENT EXECUTE FUNCTION public.trg_ml_prediction_logs_prevent_truncate();",
    )

    # Table 6: clinical_prediction_reviews
    _exec(
        """
        CREATE TABLE public.clinical_prediction_reviews (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL,
            prediction_id VARCHAR(36) NOT NULL,
            reviewing_user_id VARCHAR(36) NOT NULL,
            reviewed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            disposition VARCHAR(64) NOT NULL,
            override_risk VARCHAR(32) NOT NULL,
            clinical_notes TEXT,
            override_rationale TEXT,
            CONSTRAINT uq_clinical_prediction_reviews_org_id UNIQUE (organization_id, id),
            CONSTRAINT fk_ml_reviews_org FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT,
            CONSTRAINT fk_ml_reviews_prediction FOREIGN KEY (organization_id, prediction_id) REFERENCES public.ml_prediction_logs(organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_ml_reviews_user FOREIGN KEY (organization_id, reviewing_user_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT ck_ml_reviews_disposition CHECK (disposition IN ('AGREED_HIGH_RISK_INTERVENTION_PLANNED', 'AGREED_MONITORING_INTENSIFIED', 'DISMISSED_CLINICALLY_INAPPROPRIATE', 'DISMISSED_FALSE_POSITIVE', 'DEFERRED_FURTHER_ASSESSMENT_REQUIRED', 'REASSESSED_DISPOSITION_UPDATED')),
            CONSTRAINT ck_ml_reviews_override_risk CHECK (override_risk IN ('LOW', 'MODERATE', 'HIGH', 'ACCEPTABLE_RESIDUAL_RISK', 'NOT_APPLICABLE')),
            CONSTRAINT ck_ml_reviews_override_rationale CHECK (disposition NOT LIKE 'DISMISSED%' OR (override_rationale IS NOT NULL AND LENGTH(override_rationale) >= 10 AND override_risk != 'NOT_APPLICABLE'))
        );
        """,
        "ALTER TABLE public.clinical_prediction_reviews OWNER TO medivora_deployer;",
        "CREATE INDEX idx_clinical_reviews_prediction_time ON public.clinical_prediction_reviews (organization_id, prediction_id, reviewed_at DESC);",
        """
        CREATE FUNCTION public.trg_clinical_reviews_validate_clinician()
        RETURNS TRIGGER LANGUAGE plpgsql SET search_path = public, pg_catalog, pg_temp AS $$
        DECLARE v_role VARCHAR(32); v_active BOOLEAN;
        BEGIN
            SELECT role, is_active INTO v_role, v_active FROM public.users WHERE id = NEW.reviewing_user_id AND organization_id = NEW.organization_id;
            IF v_role IS NULL OR v_active IS NOT TRUE OR v_role NOT IN ('DOCTOR', 'CHIEF_MEDICAL_OFFICER', 'ATTENDING_PHYSICIAN') THEN
                RAISE EXCEPTION 'Role authority violation: Only active clinicians may submit prediction reviews.';
            END IF;
            RETURN NEW;
        END;
        $$;
        """,
        "ALTER FUNCTION public.trg_clinical_reviews_validate_clinician() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_clinical_reviews_validate_clinician() FROM PUBLIC;",
        "CREATE TRIGGER trg_validate_review_clinician BEFORE INSERT ON public.clinical_prediction_reviews FOR EACH ROW EXECUTE FUNCTION public.trg_clinical_reviews_validate_clinician();",
        """
        CREATE FUNCTION public.trg_clinical_prediction_reviews_immutable() RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Table clinical_prediction_reviews is append-only.'; END; $$;
        """,
        "ALTER FUNCTION public.trg_clinical_prediction_reviews_immutable() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_clinical_prediction_reviews_immutable() FROM PUBLIC;",
        "CREATE TRIGGER trg_prevent_review_mutation BEFORE UPDATE OR DELETE ON public.clinical_prediction_reviews FOR EACH ROW EXECUTE FUNCTION public.trg_clinical_prediction_reviews_immutable();",
        """
        CREATE FUNCTION public.trg_clinical_reviews_prevent_truncate() RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Table clinical_prediction_reviews is append-only.'; END; $$;
        """,
        "ALTER FUNCTION public.trg_clinical_reviews_prevent_truncate() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_clinical_reviews_prevent_truncate() FROM PUBLIC;",
        "CREATE TRIGGER trg_prevent_review_truncate BEFORE TRUNCATE ON public.clinical_prediction_reviews FOR EACH STATEMENT EXECUTE FUNCTION public.trg_clinical_reviews_prevent_truncate();",
    )

    # Table 7: ml_ground_truth_outcomes
    _exec(
        """
        CREATE TABLE public.ml_ground_truth_outcomes (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL,
            patient_id VARCHAR(36) NOT NULL,
            index_encounter_id VARCHAR(36) NOT NULL,
            prediction_id VARCHAR(36),
            evidence_record_id VARCHAR(36),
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
            indeterminate_reason VARCHAR(64),
            exclusion_reason VARCHAR(64),
            adjudication_status VARCHAR(32) NOT NULL DEFAULT 'ACTIVE_VALID',
            is_training_eligible BOOLEAN NOT NULL DEFAULT TRUE,
            invalidated_at TIMESTAMPTZ,
            invalidation_reason TEXT,
            recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT fk_ml_outcomes_org FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT,
            CONSTRAINT fk_ml_outcomes_patient FOREIGN KEY (organization_id, patient_id) REFERENCES public.patients(organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_ml_outcomes_encounter FOREIGN KEY (organization_id, patient_id, index_encounter_id) REFERENCES public.encounters(organization_id, patient_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_ml_outcomes_prediction FOREIGN KEY (organization_id, prediction_id) REFERENCES public.ml_prediction_logs(organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_ml_outcomes_evidence FOREIGN KEY (organization_id, evidence_record_id) REFERENCES public.clinical_followup_evidence_records(organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT uq_ml_outcomes_org_id UNIQUE (organization_id, id),
            CONSTRAINT uq_ml_outcomes_enc_endpoint UNIQUE (organization_id, index_encounter_id, target_endpoint),
            CONSTRAINT ck_ml_outcomes_endpoint CHECK (target_endpoint IN ('30D_UNPLANNED_READMISSION', '30D_SEVERE_DETERIORATION', '30D_POST_DISCHARGE_MORTALITY', '30D_DIRECT_ICU_READMISSION', '30D_ED_REPRESENTATION')),
            CONSTRAINT ck_ml_outcomes_state CHECK (outcome_state IN ('EVENT_OBSERVED', 'NO_EVENT_FULL_FOLLOWUP', 'CENSORED', 'INDETERMINATE', 'EXCLUDED')),
            CONSTRAINT ck_ml_outcomes_source CHECK (ascertainment_source IN ('INPATIENT_ADMISSION_REGISTRY', 'REGIONAL_HIE_ADT_FEED', 'INTEGRATED_EHR_SYSTEM', 'ADJUDICATED_CLAIMS_POST_RUNOUT', 'ICU_TRANSFER_LOG', 'STATE_DEATH_REGISTRY', 'MUNICIPAL_VITAL_RECORDS', 'EMERGENCY_DEPARTMENT_LOG', 'MANUAL_CHART_ABSTRACTION', 'PROSPECTIVE_TRIAL_SURVEILLANCE', 'INPATIENT_EHR_DISCHARGE_EXPIRED')),
            CONSTRAINT ck_ml_outcomes_obs_window CHECK (observation_window_days >= 30),
            CONSTRAINT ck_ml_outcomes_adjudication CHECK (adjudication_status IN ('ACTIVE_VALID', 'NEEDS_READJUDICATION', 'INVALIDATED')),
            CONSTRAINT ck_ml_outcomes_training_eligibility CHECK ((adjudication_status = 'ACTIVE_VALID' AND outcome_state IN ('EVENT_OBSERVED', 'NO_EVENT_FULL_FOLLOWUP', 'CENSORED')) OR is_training_eligible = FALSE),
            CONSTRAINT ck_ml_outcomes_state_consistency CHECK (
                (outcome_state = 'EVENT_OBSERVED' AND event_timestamp IS NOT NULL AND evidence_record_id IS NOT NULL AND is_censored = FALSE AND censoring_timestamp IS NULL AND censoring_reason IS NULL AND indeterminate_reason IS NULL AND exclusion_reason IS NULL)
                OR (outcome_state = 'NO_EVENT_FULL_FOLLOWUP' AND event_timestamp IS NULL AND evidence_record_id IS NOT NULL AND is_censored = FALSE AND censoring_timestamp IS NULL AND censoring_reason IS NULL AND indeterminate_reason IS NULL AND exclusion_reason IS NULL AND component_mortality = FALSE AND component_icu_admission = FALSE AND component_ed_visit = FALSE)
                OR (outcome_state = 'CENSORED' AND event_timestamp IS NULL AND is_censored = TRUE AND censoring_timestamp IS NOT NULL AND censoring_reason IS NOT NULL AND indeterminate_reason IS NULL AND exclusion_reason IS NULL AND component_mortality = FALSE AND component_icu_admission = FALSE AND component_ed_visit = FALSE)
                OR (outcome_state = 'INDETERMINATE' AND event_timestamp IS NULL AND is_censored = FALSE AND censoring_timestamp IS NULL AND censoring_reason IS NULL AND indeterminate_reason IS NOT NULL AND exclusion_reason IS NULL AND component_mortality = FALSE AND component_icu_admission = FALSE AND component_ed_visit = FALSE)
                OR (outcome_state = 'EXCLUDED' AND event_timestamp IS NULL AND is_censored = FALSE AND censoring_timestamp IS NULL AND censoring_reason IS NULL AND indeterminate_reason IS NULL AND exclusion_reason IS NOT NULL AND component_mortality = FALSE AND component_icu_admission = FALSE AND component_ed_visit = FALSE)
            ),
            CONSTRAINT ck_ml_outcomes_component_consistency CHECK (
                (target_endpoint != '30D_SEVERE_DETERIORATION' OR outcome_state != 'EVENT_OBSERVED' OR (component_mortality = TRUE OR component_icu_admission = TRUE))
                AND (target_endpoint != '30D_POST_DISCHARGE_MORTALITY' OR outcome_state != 'EVENT_OBSERVED' OR component_mortality = TRUE)
                AND (target_endpoint != '30D_DIRECT_ICU_READMISSION' OR outcome_state != 'EVENT_OBSERVED' OR component_icu_admission = TRUE)
                AND (target_endpoint != '30D_ED_REPRESENTATION' OR outcome_state != 'EVENT_OBSERVED' OR component_ed_visit = TRUE)
            )
        );
        """,
        "ALTER TABLE public.ml_ground_truth_outcomes OWNER TO medivora_deployer;",
        "CREATE INDEX idx_ml_ground_truth_patient_time ON public.ml_ground_truth_outcomes (organization_id, patient_id, recorded_at DESC);",
        "CREATE INDEX idx_ml_ground_truth_training_active ON public.ml_ground_truth_outcomes (organization_id, target_endpoint) WHERE is_training_eligible = TRUE AND adjudication_status = 'ACTIVE_VALID';",
        """
        CREATE FUNCTION public.trg_ml_ground_truth_validate_boundaries()
        RETURNS TRIGGER LANGUAGE plpgsql SET search_path = public, pg_catalog, pg_temp AS $$
        DECLARE
            v_ended_at TIMESTAMPTZ; v_ev_status VARCHAR(32); v_ev_pat VARCHAR(36);
            v_ev_enc VARCHAR(36); v_ev_endpoint VARCHAR(64); v_ev_source VARCHAR(64); v_ev_cov INTEGER;
        BEGIN
            SELECT ended_at INTO v_ended_at FROM public.encounters
            WHERE id = NEW.index_encounter_id AND organization_id = NEW.organization_id AND patient_id = NEW.patient_id;
            IF v_ended_at IS NULL THEN
                RAISE EXCEPTION 'Boundary violation: Index encounter (%) lacks a verified discharge/end timestamp (ended_at IS NULL).', NEW.index_encounter_id;
            END IF;
            IF NEW.outcome_state = 'EVENT_OBSERVED' THEN
                IF NEW.event_timestamp < v_ended_at OR NEW.event_timestamp > v_ended_at + (NEW.observation_window_days * INTERVAL '1 day') THEN
                    RAISE EXCEPTION 'Boundary violation: event_timestamp outside observation window.';
                END IF;
            END IF;
            IF NEW.evidence_record_id IS NOT NULL THEN
                SELECT verification_status, patient_id, index_encounter_id, target_endpoint, evidence_source_type, coverage_days
                INTO v_ev_status, v_ev_pat, v_ev_enc, v_ev_endpoint, v_ev_source, v_ev_cov
                FROM public.clinical_followup_evidence_records
                WHERE id = NEW.evidence_record_id AND organization_id = NEW.organization_id;
                IF v_ev_status IS NULL THEN RAISE EXCEPTION 'Evidence reference not found.'; END IF;
                IF TG_OP = 'INSERT' AND v_ev_status != 'VERIFIED' THEN RAISE EXCEPTION 'Evidence integrity violation: Linked evidence must be VERIFIED.'; END IF;
                IF v_ev_pat != NEW.patient_id OR v_ev_enc != NEW.index_encounter_id OR v_ev_endpoint != NEW.target_endpoint THEN
                    RAISE EXCEPTION 'Evidence linkage mismatch.';
                END IF;
                IF NEW.outcome_state = 'NO_EVENT_FULL_FOLLOWUP' THEN
                    IF v_ev_cov < NEW.observation_window_days THEN RAISE EXCEPTION 'Coverage violation.'; END IF;
                    IF NEW.target_endpoint = '30D_POST_DISCHARGE_MORTALITY' AND v_ev_source NOT IN ('STATE_DEATH_REGISTRY', 'PROSPECTIVE_TRIAL_SURVEILLANCE') THEN
                        RAISE EXCEPTION 'Asymmetric source violation for mortality.';
                    END IF;
                    IF NEW.target_endpoint = '30D_UNPLANNED_READMISSION' AND v_ev_source NOT IN ('REGIONAL_HIE_ADT_FEED', 'ADJUDICATED_CLAIMS_POST_RUNOUT') THEN
                        RAISE EXCEPTION 'Asymmetric source violation for readmission.';
                    END IF;
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$;
        """,
        "ALTER FUNCTION public.trg_ml_ground_truth_validate_boundaries() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_ground_truth_validate_boundaries() FROM PUBLIC;",
        "CREATE TRIGGER trg_ml_ground_truth_validate BEFORE INSERT OR UPDATE ON public.ml_ground_truth_outcomes FOR EACH ROW EXECUTE FUNCTION public.trg_ml_ground_truth_validate_boundaries();",
        """
        CREATE FUNCTION public.trg_ml_ground_truth_prevent_delete() RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Ground truth outcome records cannot be deleted.'; END; $$;
        """,
        "ALTER FUNCTION public.trg_ml_ground_truth_prevent_delete() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_ground_truth_prevent_delete() FROM PUBLIC;",
        "CREATE TRIGGER trg_prevent_ground_truth_delete BEFORE DELETE ON public.ml_ground_truth_outcomes FOR EACH ROW EXECUTE FUNCTION public.trg_ml_ground_truth_prevent_delete();",
        """
        CREATE FUNCTION public.trg_ml_ground_truth_prevent_truncate() RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Table ml_ground_truth_outcomes cannot be truncated.'; END; $$;
        """,
        "ALTER FUNCTION public.trg_ml_ground_truth_prevent_truncate() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_ground_truth_prevent_truncate() FROM PUBLIC;",
        "CREATE TRIGGER trg_prevent_ground_truth_truncate BEFORE TRUNCATE ON public.ml_ground_truth_outcomes FOR EACH STATEMENT EXECUTE FUNCTION public.trg_ml_ground_truth_prevent_truncate();",
        """
        CREATE FUNCTION public.trg_cascade_evidence_superseding_to_ground_truth()
        RETURNS TRIGGER LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_catalog, pg_temp AS $$
        BEGIN
            IF NEW.verification_status = 'SUPERSEDED' AND OLD.verification_status != 'SUPERSEDED' THEN
                UPDATE public.ml_ground_truth_outcomes
                SET adjudication_status = 'NEEDS_READJUDICATION',
                    is_training_eligible = FALSE,
                    invalidated_at = clock_timestamp(),
                    invalidation_reason = 'Supporting evidence (' || OLD.id || ') superseded by (' || NEW.superseded_by_evidence_id || '): ' || COALESCE(NEW.supersede_reason, '')
                WHERE organization_id = NEW.organization_id
                  AND evidence_record_id = NEW.id
                  AND adjudication_status = 'ACTIVE_VALID';
            END IF;
            RETURN NEW;
        END;
        $$;
        """,
        "ALTER FUNCTION public.trg_cascade_evidence_superseding_to_ground_truth() OWNER TO medivora_ground_truth_cascader;",
        "REVOKE ALL ON FUNCTION public.trg_cascade_evidence_superseding_to_ground_truth() FROM PUBLIC;",
        "CREATE TRIGGER trg_cascade_evidence_superseding AFTER UPDATE OF verification_status ON public.clinical_followup_evidence_records FOR EACH ROW EXECUTE FUNCTION public.trg_cascade_evidence_superseding_to_ground_truth();",
    )

    # Table 8: ml_drift_metrics
    _exec(
        """
        CREATE TABLE public.ml_drift_metrics (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL,
            model_version_id VARCHAR(36) NOT NULL,
            drift_type VARCHAR(32) NOT NULL DEFAULT 'COMPREHENSIVE_MONITORING',
            metric_definition VARCHAR(128) NOT NULL DEFAULT 'PSI_CALIBRATION_SUITE_V1',
            psi_warning_threshold FLOAT NOT NULL DEFAULT 0.10,
            psi_critical_threshold FLOAT NOT NULL DEFAULT 0.25,
            window_start TIMESTAMPTZ NOT NULL,
            window_end TIMESTAMPTZ NOT NULL,
            population_stability_index FLOAT NOT NULL,
            max_feature_psi FLOAT,
            feature_drift_details JSONB NOT NULL DEFAULT '{}'::jsonb,
            expected_calibration_error FLOAT,
            brier_score FLOAT,
            observed_to_expected_ratio FLOAT,
            missingness_rates JSONB NOT NULL DEFAULT '{}'::jsonb,
            drift_alert_level VARCHAR(32) NOT NULL DEFAULT 'NORMAL',
            review_status VARCHAR(32) NOT NULL DEFAULT 'PENDING_REVIEW',
            reviewed_by_user_id VARCHAR(36),
            reviewed_at TIMESTAMPTZ,
            review_notes TEXT,
            computed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_ml_drift_metrics_org_id UNIQUE (organization_id, id),
            CONSTRAINT fk_ml_drift_org FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT,
            CONSTRAINT fk_ml_drift_version FOREIGN KEY (organization_id, model_version_id) REFERENCES public.ml_model_versions(organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_ml_drift_reviewer FOREIGN KEY (organization_id, reviewed_by_user_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT ck_ml_drift_type CHECK (drift_type IN ('PREDICTION_DRIFT', 'FEATURE_DRIFT', 'OUTCOME_CALIBRATION_DRIFT', 'COMPREHENSIVE_MONITORING')),
            CONSTRAINT ck_ml_drift_thresholds CHECK (psi_warning_threshold > 0.0 AND psi_critical_threshold > psi_warning_threshold),
            CONSTRAINT ck_ml_drift_window CHECK (window_end > window_start),
            CONSTRAINT ck_ml_drift_psi_nonneg CHECK (population_stability_index >= 0.0 AND (max_feature_psi IS NULL OR max_feature_psi >= 0.0)),
            CONSTRAINT ck_ml_drift_cal_bounds CHECK ((expected_calibration_error IS NULL OR (expected_calibration_error >= 0.0 AND expected_calibration_error <= 1.0)) AND (brier_score IS NULL OR (brier_score >= 0.0 AND brier_score <= 1.0))),
            CONSTRAINT ck_ml_drift_alert_level CHECK (drift_alert_level IN ('NORMAL', 'WARNING_MODERATE_DRIFT', 'CRITICAL_DRIFT_RETRAIN')),
            CONSTRAINT ck_ml_drift_review_status CHECK (review_status IN ('PENDING_REVIEW', 'REVIEWED_NORMAL', 'INVESTIGATION_TRIGGERED', 'RETRAINING_RECOMMENDED', 'MODEL_DEPRECATION_REQUESTED')),
            CONSTRAINT ck_ml_drift_review_actor CHECK ((review_status = 'PENDING_REVIEW' AND reviewed_by_user_id IS NULL AND reviewed_at IS NULL) OR (review_status != 'PENDING_REVIEW' AND reviewed_by_user_id IS NOT NULL AND reviewed_at IS NOT NULL))
        );
        """,
        "ALTER TABLE public.ml_drift_metrics OWNER TO medivora_deployer;",
        "CREATE INDEX idx_ml_drift_metrics_version_time ON public.ml_drift_metrics (organization_id, model_version_id, computed_at DESC);",
        """
        CREATE FUNCTION public.trg_ml_drift_metrics_immutable() RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.id IS DISTINCT FROM OLD.id OR NEW.organization_id IS DISTINCT FROM OLD.organization_id OR
               NEW.model_version_id IS DISTINCT FROM OLD.model_version_id OR NEW.drift_type IS DISTINCT FROM OLD.drift_type OR
               NEW.metric_definition IS DISTINCT FROM OLD.metric_definition OR NEW.psi_warning_threshold IS DISTINCT FROM OLD.psi_warning_threshold OR
               NEW.psi_critical_threshold IS DISTINCT FROM OLD.psi_critical_threshold OR NEW.window_start IS DISTINCT FROM OLD.window_start OR
               NEW.window_end IS DISTINCT FROM OLD.window_end OR NEW.population_stability_index IS DISTINCT FROM OLD.population_stability_index OR
               NEW.max_feature_psi IS DISTINCT FROM OLD.max_feature_psi OR NEW.feature_drift_details IS DISTINCT FROM OLD.feature_drift_details OR
               NEW.expected_calibration_error IS DISTINCT FROM OLD.expected_calibration_error OR NEW.brier_score IS DISTINCT FROM OLD.brier_score OR
               NEW.observed_to_expected_ratio IS DISTINCT FROM OLD.observed_to_expected_ratio OR NEW.missingness_rates IS DISTINCT FROM OLD.missingness_rates OR
               NEW.drift_alert_level IS DISTINCT FROM OLD.drift_alert_level OR NEW.computed_at IS DISTINCT FROM OLD.computed_at THEN
                RAISE EXCEPTION 'Calculated drift metric values are strictly immutable.';
            END IF;
            RETURN NEW;
        END;
        $$;
        """,
        "ALTER FUNCTION public.trg_ml_drift_metrics_immutable() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_drift_metrics_immutable() FROM PUBLIC;",
        "CREATE TRIGGER trg_ml_drift_metrics_mutation BEFORE UPDATE ON public.ml_drift_metrics FOR EACH ROW EXECUTE FUNCTION public.trg_ml_drift_metrics_immutable();",
        """
        CREATE FUNCTION public.trg_ml_drift_metrics_prevent_delete() RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Drift metrics audit rows cannot be deleted.'; END; $$;
        """,
        "ALTER FUNCTION public.trg_ml_drift_metrics_prevent_delete() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_drift_metrics_prevent_delete() FROM PUBLIC;",
        "CREATE TRIGGER trg_prevent_drift_delete BEFORE DELETE ON public.ml_drift_metrics FOR EACH ROW EXECUTE FUNCTION public.trg_ml_drift_metrics_prevent_delete();",
        """
        CREATE FUNCTION public.trg_ml_drift_metrics_prevent_truncate() RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Table ml_drift_metrics cannot be truncated.'; END; $$;
        """,
        "ALTER FUNCTION public.trg_ml_drift_metrics_prevent_truncate() OWNER TO medivora_deployer;",
        "REVOKE ALL ON FUNCTION public.trg_ml_drift_metrics_prevent_truncate() FROM PUBLIC;",
        "CREATE TRIGGER trg_prevent_drift_truncate BEFORE TRUNCATE ON public.ml_drift_metrics FOR EACH STATEMENT EXECUTE FUNCTION public.trg_ml_drift_metrics_prevent_truncate();",
    )

    # =========================================================================
    # 4. Strict Least-Privilege Grants (Item 5)
    # =========================================================================
    _exec(
        "GRANT USAGE ON SCHEMA public, auth_governance TO medivora_evidence_verifier, medivora_evidence_superseder, medivora_model_approver;",
        "GRANT USAGE ON SCHEMA public TO medivora_ground_truth_cascader;",
        "GRANT EXECUTE ON FUNCTION auth_governance.verify_and_consume_evidence_assertion(TEXT, VARCHAR, VARCHAR, VARCHAR, VARCHAR, VARCHAR) TO medivora_evidence_verifier, medivora_evidence_superseder;",
        "GRANT EXECUTE ON FUNCTION auth_governance.verify_and_consume_model_assertion(TEXT, VARCHAR, VARCHAR, VARCHAR, VARCHAR) TO medivora_model_approver;",
        "GRANT SELECT ON public.users TO medivora_auth_guardian, medivora_model_approver;",
        "GRANT SELECT, UPDATE (verification_status, verified_by_user_id, verified_at, source_receipt_identifier) ON public.clinical_followup_evidence_records TO medivora_evidence_verifier;",
        "GRANT SELECT, UPDATE (verification_status, superseded_by_evidence_id, superseded_at, supersede_reason) ON public.clinical_followup_evidence_records TO medivora_evidence_superseder;",
        "GRANT SELECT, UPDATE (status, updated_at) ON public.ml_model_versions TO medivora_model_approver;",
        "GRANT SELECT, INSERT ON public.ml_model_approvals TO medivora_model_approver;",
        "GRANT SELECT (jti, organization_id, user_id, target_id, action, expires_at) ON auth_governance.consumed_assertion_jtis TO medivora_model_approver;",
        "GRANT SELECT (id, organization_id, evidence_record_id, adjudication_status) ON public.ml_ground_truth_outcomes TO medivora_ground_truth_cascader;",
        "GRANT UPDATE (adjudication_status, is_training_eligible, invalidated_at, invalidation_reason) ON public.ml_ground_truth_outcomes TO medivora_ground_truth_cascader;",
        "GRANT SELECT ON public.encounters, public.clinical_followup_evidence_records TO medivora_ground_truth_cascader;",
        """
        REVOKE ALL ON public.ml_models, public.ml_model_versions, public.ml_model_approvals,
            public.ml_feature_definitions, public.ml_prediction_logs, public.clinical_prediction_reviews,
            public.ml_ground_truth_outcomes, public.ml_drift_metrics, public.clinical_followup_evidence_records
        FROM PUBLIC, medivora_app;
        """,
        "GRANT USAGE ON SCHEMA public, clinical_evidence, model_governance TO medivora_app;",
        "GRANT EXECUTE ON FUNCTION clinical_evidence.promote_evidence_to_verified(VARCHAR, VARCHAR, TEXT, VARCHAR, VARCHAR) TO medivora_app;",
        "GRANT EXECUTE ON FUNCTION clinical_evidence.supersede_verified_evidence(VARCHAR, VARCHAR, VARCHAR, TEXT, VARCHAR) TO medivora_app;",
        "GRANT EXECUTE ON FUNCTION model_governance.record_model_approval_event(VARCHAR, VARCHAR, VARCHAR, VARCHAR, VARCHAR, VARCHAR, TEXT, TEXT, TEXT) TO medivora_app;",
        "GRANT SELECT ON public.organizations, public.patients, public.encounters, public.users TO medivora_app;",
        "GRANT SELECT, INSERT, UPDATE (description, is_active, updated_at) ON public.ml_models TO medivora_app;",
        "GRANT SELECT, INSERT, UPDATE (status, evaluation_metrics, hyperparameters, training_dataset_summary, registered_at, updated_at) ON public.ml_model_versions TO medivora_app;",
        "GRANT SELECT ON public.ml_model_approvals TO medivora_app;",
        "GRANT SELECT, INSERT ON public.ml_feature_definitions TO medivora_app;",
        "GRANT SELECT, INSERT ON public.ml_prediction_logs TO medivora_app;",
        "GRANT SELECT, INSERT ON public.clinical_prediction_reviews TO medivora_app;",
        "GRANT SELECT, INSERT, UPDATE (outcome_state, event_timestamp, evidence_record_id, ascertainment_source, adjudication_status, is_training_eligible, invalidated_at, invalidation_reason) ON public.ml_ground_truth_outcomes TO medivora_app;",
        "GRANT SELECT, INSERT, UPDATE (review_status, reviewed_by_user_id, reviewed_at, review_notes) ON public.ml_drift_metrics TO medivora_app;",
        "GRANT SELECT, INSERT ON public.clinical_followup_evidence_records TO medivora_app;",
    )


def downgrade() -> None:
    """Strictly non-CASCADE reverse-dependency downgrade."""
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError(f"PostgreSQL required for downgrade, got {bind.dialect.name}")

    _exec(
        # 1. Table 8 (ml_drift_metrics)
        "DROP TRIGGER IF EXISTS trg_prevent_drift_truncate ON public.ml_drift_metrics;",
        "DROP FUNCTION IF EXISTS public.trg_ml_drift_metrics_prevent_truncate();",
        "DROP TRIGGER IF EXISTS trg_prevent_drift_delete ON public.ml_drift_metrics;",
        "DROP FUNCTION IF EXISTS public.trg_ml_drift_metrics_prevent_delete();",
        "DROP TRIGGER IF EXISTS trg_ml_drift_metrics_mutation ON public.ml_drift_metrics;",
        "DROP FUNCTION IF EXISTS public.trg_ml_drift_metrics_immutable();",
        "DROP TABLE IF EXISTS public.ml_drift_metrics;",

        # 2. Table 7 (ml_ground_truth_outcomes) & cascading trigger
        "DROP TRIGGER IF EXISTS trg_cascade_evidence_superseding ON public.clinical_followup_evidence_records;",
        "DROP FUNCTION IF EXISTS public.trg_cascade_evidence_superseding_to_ground_truth();",
        "DROP TRIGGER IF EXISTS trg_prevent_ground_truth_truncate ON public.ml_ground_truth_outcomes;",
        "DROP FUNCTION IF EXISTS public.trg_ml_ground_truth_prevent_truncate();",
        "DROP TRIGGER IF EXISTS trg_prevent_ground_truth_delete ON public.ml_ground_truth_outcomes;",
        "DROP FUNCTION IF EXISTS public.trg_ml_ground_truth_prevent_delete();",
        "DROP TRIGGER IF EXISTS trg_ml_ground_truth_validate ON public.ml_ground_truth_outcomes;",
        "DROP FUNCTION IF EXISTS public.trg_ml_ground_truth_validate_boundaries();",
        "DROP TABLE IF EXISTS public.ml_ground_truth_outcomes;",

        # 3. Table 6 (clinical_prediction_reviews)
        "DROP TRIGGER IF EXISTS trg_prevent_review_truncate ON public.clinical_prediction_reviews;",
        "DROP FUNCTION IF EXISTS public.trg_clinical_reviews_prevent_truncate();",
        "DROP TRIGGER IF EXISTS trg_prevent_review_mutation ON public.clinical_prediction_reviews;",
        "DROP FUNCTION IF EXISTS public.trg_clinical_prediction_reviews_immutable();",
        "DROP TRIGGER IF EXISTS trg_validate_review_clinician ON public.clinical_prediction_reviews;",
        "DROP FUNCTION IF EXISTS public.trg_clinical_reviews_validate_clinician();",
        "DROP TABLE IF EXISTS public.clinical_prediction_reviews;",

        # 4. Table 5 (ml_prediction_logs)
        "DROP TRIGGER IF EXISTS trg_prevent_prediction_truncate ON public.ml_prediction_logs;",
        "DROP FUNCTION IF EXISTS public.trg_ml_prediction_logs_prevent_truncate();",
        "DROP TRIGGER IF EXISTS trg_prevent_prediction_mutation ON public.ml_prediction_logs;",
        "DROP FUNCTION IF EXISTS public.trg_ml_prediction_logs_immutable();",
        "DROP TRIGGER IF EXISTS trg_validate_prediction_model ON public.ml_prediction_logs;",
        "DROP FUNCTION IF EXISTS public.trg_ml_prediction_logs_validate_model();",
        "DROP TABLE IF EXISTS public.ml_prediction_logs;",

        # 5. Table 4 (ml_feature_definitions)
        "DROP TRIGGER IF EXISTS trg_prevent_feature_truncate ON public.ml_feature_definitions;",
        "DROP FUNCTION IF EXISTS public.trg_ml_feature_definitions_prevent_truncate();",
        "DROP TRIGGER IF EXISTS trg_prevent_feature_mutation ON public.ml_feature_definitions;",
        "DROP FUNCTION IF EXISTS public.trg_ml_feature_definitions_immutable();",
        "DROP TABLE IF EXISTS public.ml_feature_definitions;",

        # 6. model_governance gateway, Table 3, Table 2, Table 1
        "DROP FUNCTION IF EXISTS model_governance.record_model_approval_event(VARCHAR, VARCHAR, VARCHAR, VARCHAR, VARCHAR, VARCHAR, TEXT, TEXT, TEXT);",
        "DROP FUNCTION IF EXISTS auth_governance.verify_and_consume_model_assertion(TEXT, VARCHAR, VARCHAR, VARCHAR, VARCHAR);",
        "DROP TRIGGER IF EXISTS trg_handle_approval_lifecycle_events ON public.ml_model_approvals;",
        "DROP FUNCTION IF EXISTS public.trg_ml_model_approvals_handle_lifecycle_events();",
        "DROP TRIGGER IF EXISTS trg_prevent_approval_truncate ON public.ml_model_approvals;",
        "DROP FUNCTION IF EXISTS public.trg_ml_model_approvals_prevent_truncate();",
        "DROP TRIGGER IF EXISTS trg_prevent_approval_mutation ON public.ml_model_approvals;",
        "DROP FUNCTION IF EXISTS public.trg_ml_model_approvals_immutable();",
        "DROP TRIGGER IF EXISTS trg_validate_approval_actor ON public.ml_model_approvals;",
        "DROP FUNCTION IF EXISTS public.trg_ml_model_approvals_validate_actor();",
        "DROP TABLE IF EXISTS public.ml_model_approvals;",
        "DROP TRIGGER IF EXISTS trg_prevent_governed_version_truncate ON public.ml_model_versions;",
        "DROP FUNCTION IF EXISTS public.trg_ml_model_versions_prevent_truncate();",
        "DROP TRIGGER IF EXISTS trg_prevent_governed_version_delete ON public.ml_model_versions;",
        "DROP FUNCTION IF EXISTS public.trg_ml_model_versions_prevent_delete();",
        "DROP TRIGGER IF EXISTS trg_protect_governed_model_version ON public.ml_model_versions;",
        "DROP FUNCTION IF EXISTS public.trg_ml_model_versions_lifecycle_guard();",
        "DROP TABLE IF EXISTS public.ml_model_versions;",
        "DROP TRIGGER IF EXISTS trg_ml_models_updated_at ON public.ml_models;",
        "DROP FUNCTION IF EXISTS public.trg_ml_models_set_updated_at();",
        "DROP TABLE IF EXISTS public.ml_models;",

        # 7. clinical_evidence & evidence ledger
        "DROP FUNCTION IF EXISTS clinical_evidence.supersede_verified_evidence(VARCHAR, VARCHAR, VARCHAR, TEXT, VARCHAR);",
        "DROP FUNCTION IF EXISTS clinical_evidence.promote_evidence_to_verified(VARCHAR, VARCHAR, TEXT, VARCHAR, VARCHAR);",
        "DROP TRIGGER IF EXISTS trg_prevent_evidence_truncate ON public.clinical_followup_evidence_records;",
        "DROP FUNCTION IF EXISTS public.trg_fn_evidence_prevent_truncate();",
        "DROP TRIGGER IF EXISTS trg_enforce_evidence_lifecycle ON public.clinical_followup_evidence_records;",
        "DROP FUNCTION IF EXISTS public.trg_fn_enforce_evidence_lifecycle();",
        "DROP TABLE IF EXISTS public.clinical_followup_evidence_records;",

        # 8. auth_governance objects
        "DROP FUNCTION IF EXISTS auth_governance.verify_and_consume_evidence_assertion(TEXT, VARCHAR, VARCHAR, VARCHAR, VARCHAR, VARCHAR);",
        "DROP FUNCTION IF EXISTS auth_governance.hmac_sha256_bytes(BYTEA, BYTEA);",
        "DROP FUNCTION IF EXISTS auth_governance.constant_time_equals(BYTEA, BYTEA);",
        "DROP TABLE IF EXISTS auth_governance.consumed_assertion_jtis;",
        "DROP TABLE IF EXISTS auth_governance.signing_keys;",

        # 9. Drop supporting schemas strictly without CASCADE
        "DROP SCHEMA IF EXISTS model_governance;",
        "DROP SCHEMA IF EXISTS clinical_evidence;",
        "DROP SCHEMA IF EXISTS auth_governance;",
    )
