"""Security, Institutional Identity Trust Chain, Config Guard & PostgreSQL Least-Privilege Tests."""
from __future__ import annotations

import contextlib
import json
import sys
import time
import types

import alembic.context
import jwt
import psycopg2
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from app.core.config import Settings
from app.intelligence.security.assertion_minter import InstitutionalAssertionMinter
from app.intelligence.security.idp_validator import InstitutionalAuthError, InstitutionalIdPValidator


def _generate_rsa_jwk(kid: str):
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk_dict = RSAAlgorithm.to_jwk(priv.public_key(), as_dict=True)
    jwk_dict["kid"] = kid
    jwk_dict["use"] = "sig"
    return priv, jwk_dict


def test_idp_validator_rs256_rotation_and_attack_rejections():
    priv1, jwk1 = _generate_rsa_jwk("kid-1")
    priv2, jwk2 = _generate_rsa_jwk("kid-2")
    issuer = "https://idp.medivora.test"
    aud = "medivora-governance"

    validator = InstitutionalIdPValidator(
        issuer=issuer,
        audience=aud,
        jwks_json=json.dumps({"keys": [jwk1, jwk2]}),
    )

    now = int(time.time())
    valid_tok = jwt.encode(
        {"iss": issuer, "aud": aud, "sub": "usr-1", "iat": now, "exp": now + 120},
        priv2,
        algorithm="RS256",
        headers={"kid": "kid-2"},
    )
    claims = validator.verify_idp_token(valid_tok)
    assert claims.subject == "usr-1"
    assert claims.kid == "kid-2"

    # Reject symmetric HS256 algorithm confusion
    hs_tok = jwt.encode(
        {"iss": issuer, "aud": aud, "sub": "usr-1", "iat": now, "exp": now + 120},
        "shared-secret-key-at-least-32-bytes-long",
        algorithm="HS256",
        headers={"kid": "kid-1"},
    )
    with pytest.raises(InstitutionalAuthError):
        validator.verify_idp_token(hs_tok)

    # Reject expired token (beyond 30s clock-skew leeway)
    exp_tok = jwt.encode(
        {"iss": issuer, "aud": aud, "sub": "usr-1", "iat": now - 600, "exp": now - 120},
        priv1,
        algorithm="RS256",
        headers={"kid": "kid-1"},
    )
    with pytest.raises(InstitutionalAuthError):
        validator.verify_idp_token(exp_tok)

    # Reject unknown kid
    unk_tok = jwt.encode(
        {"iss": issuer, "aud": aud, "sub": "usr-1", "iat": now, "exp": now + 60},
        priv1,
        algorithm="RS256",
        headers={"kid": "kid-revoked"},
    )
    with pytest.raises(InstitutionalAuthError):
        validator.verify_idp_token(unk_tok)


@pytest.mark.asyncio
async def test_assertion_minter_directory_and_tenant_binding(seeded_org_context):
    ctx = seeded_org_context
    minter = InstitutionalAssertionMinter(
        signing_key_id="key-2026-dev-v1",
        signing_secret="dev-insecure-assertion-key-do-not-use-in-prod-32b",
    )

    actor = await minter.resolve_trusted_actor(ctx["db"], ctx["doctor"].id, ctx["org_a"].id)
    assert actor.role == "DOCTOR"

    # Cross-tenant claim mismatch blocked
    with pytest.raises(InstitutionalAuthError, match="Tenant isolation violation"):
        await minter.resolve_trusted_actor(ctx["db"], ctx["doc_b"].id, ctx["org_a"].id)

    token, jti, receipt = minter.mint_assertion(
        actor=actor,
        action="CLINICAL_APPROVAL",
        purpose="model_governance",
        target_id="ver-123",
        audience="medivora-model-governance",
        payload_hash="a" * 64,
    )
    verified = minter.verify_local_assertion(
        token,
        expected_org_id=ctx["org_a"].id,
        expected_action="CLINICAL_APPROVAL",
        expected_target_id="ver-123",
        expected_audience="medivora-model-governance",
        expected_payload_hash="a" * 64,
    )
    assert verified["jti"] == jti
    assert len(receipt) == 64


def test_production_config_and_migration_credential_separation(monkeypatch):
    # Production must reject SQLite & privileged runtime DB usernames
    s = Settings(
        ENVIRONMENT="production",
        DATABASE_URL="postgresql+asyncpg://medivora:pw@db:5432/medivora_db",
        MIGRATION_DATABASE_URL="postgresql+asyncpg://medivora_deployer:pw@db:5432/medivora_db",
        SECRET_KEY="x" * 64,
        GOVERNANCE_ASSERTION_SIGNING_SECRET="y" * 64,
        FEATURE_SNAPSHOT_ENCRYPTION_KEY_B64="MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
    )
    with pytest.raises(RuntimeError, match="least-privilege"):
        s.validate_production_secrets()
    with pytest.raises(RuntimeError, match="least-privilege"):
        s.validate_phase5_production_security()

    # Phase 5 strict check rejects dev assertion secret in production
    s_bad_aes = Settings(
        ENVIRONMENT="production",
        DATABASE_URL="postgresql+asyncpg://medivora_app:StrongPass1234!@db:5432/medivora_db",
        SECRET_KEY="x" * 64,
    )
    with pytest.raises(RuntimeError, match="GOVERNANCE_ASSERTION_SIGNING_SECRET"):
        s_bad_aes.validate_phase5_production_security()

    # Migration runner must forbid low-privilege medivora_app
    monkeypatch.setattr(
        alembic.context,
        "config",
        types.SimpleNamespace(config_file_name=None, get_main_option=lambda k: None, set_main_option=lambda k, v: None),
        raising=False,
    )
    monkeypatch.setattr(alembic.context, "is_offline_mode", lambda: True, raising=False)
    monkeypatch.setattr(alembic.context, "configure", lambda **k: None, raising=False)
    monkeypatch.setattr(alembic.context, "begin_transaction", lambda: contextlib.nullcontext(), raising=False)
    monkeypatch.setattr(alembic.context, "run_migrations", lambda: None, raising=False)
    monkeypatch.setenv("MIGRATION_DATABASE_URL", "postgresql+asyncpg://medivora_deployer:pw@localhost:5433/medivora_db")
    sys.modules.pop("migrations.env", None)
    from migrations.env import resolve_migration_url

    assert "medivora_deployer" in resolve_migration_url()

    monkeypatch.setenv("MIGRATION_DATABASE_URL", "postgresql+asyncpg://medivora_app:pw@localhost:5433/medivora_db")
    with pytest.raises(RuntimeError, match="medivora_app"):
        resolve_migration_url()


def test_postgresql_medivora_app_least_privilege_boundaries():
    """Verifies against live PostgreSQL 17.4 medivora_db that medivora_app cannot bypass governance guards."""
    conn = psycopg2.connect("postgresql://medivora_app:app_secure_pass@localhost:5433/medivora_db")
    conn.autocommit = True
    cur = conn.cursor()

    # 1. Blocked from auth_governance.signing_keys
    with pytest.raises(psycopg2.Error):
        cur.execute("SELECT secret_key FROM auth_governance.signing_keys")

    # 2. Blocked from direct INSERT into ml_model_approvals
    with pytest.raises(psycopg2.Error):
        cur.execute(
            "INSERT INTO public.ml_model_approvals (id, organization_id, model_version_id, event_sequence, event_type, actor_user_id, actor_role, artifact_sha256, assertion_jti, assertion_receipt, review_decision, review_notes) "
            "VALUES ('id1', 'org1', 'ver1', 99, 'CLINICAL_APPROVAL', 'u1', 'DOCTOR', repeat('a', 64), 'jti1', repeat('b', 64), 'APPROVED', 'bypass')"
        )

    # 3. Verify APPROVED models exist and are queryable
    cur.execute("SELECT COUNT(*) FROM public.ml_model_versions WHERE status = 'APPROVED'")
    approved_cnt = cur.fetchone()[0]
    assert approved_cnt >= 2

    conn.close()
