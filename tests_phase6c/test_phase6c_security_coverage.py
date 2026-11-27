"""
Phase 6C Comprehensive Security Coverage & Regression Suite.

Covers:
1. PatientJourneyService.record_consent CAREGIVER_ACCESS suspension/reactivation regression
   and preservation of individually revoked caregiver delegations.
2. FeatureSnapshotEncryptor (MVENV1 envelope, same-org AAD InvalidTag, cross-org failure,
   keyring rotation/re-wrap, disabled/missing key errors, canonicalize_json).
3. kms_secrets.py (LocalDevKeyManagementProvider, AwsKmsKeyManagementProvider via boto3 stub,
   LocalEnvSecretProvider, AwsSecretsManagerProvider, key access audit log, SensitiveLogRedactionFilter).
4. rate_limiter.py (InMemoryAuthRateLimiter sliding window/lockout/prune, HybridRedisAuthRateLimiter
   Redis path + error fallback).
5. security.py (Argon2id + PBKDF2 fallback, refresh token fid, JWT expiry/alg/tamper/HMAC fallback).
6. privacy_security.py (PostgreSQL RLS dialect helper, audit hash chain valid/tampered/broken link,
   PHI masking, dict redaction).
7. security_privacy.py (break-glass creation/cap/reviews/FLAGGED_VIOLATION/400/403/404, KMS error,
   deletion request lifecycle & retention hold, audit chain verify).
8. deps.py & auth.py (session_revoked_after, revoked_tokens, inactive user, tenant mismatch,
   caregiver expiry/permission rank, login lockout, /logout, /logout-all, /refresh family reuse,
   OIDC email fallback & IP burst).
"""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import json
import logging
import os
import sys
import types
import uuid
from typing import Any, Dict, List

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric import rsa
import httpx
import jwt
from jwt.algorithms import RSAAlgorithm
import pytest
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import verify_patient_access
from app.core import kms_secrets, rate_limiter, security
from app.core.config import settings
from app.core.kms_secrets import (
    AwsKmsKeyManagementProvider,
    AwsSecretsManagerProvider,
    KeyManagementError,
    LocalDevKeyManagementProvider,
    LocalEnvSecretProvider,
    SensitiveLogRedactionFilter,
    canonical_encryption_context_aad,
    get_key_access_audit_events,
    get_kms_provider,
    get_secret_provider,
    record_key_access_event,
)
from app.core.privacy_security import (
    append_tamper_evident_audit,
    clear_tenant_rls_context,
    mask_email,
    mask_phone,
    redact_dict_sensitive_fields,
    set_tenant_rls_context,
    verify_tenant_audit_chain,
)
from app.core.rate_limiter import HybridRedisAuthRateLimiter, InMemoryAuthRateLimiter, auth_rate_limiter
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.intelligence.security.snapshot_crypto import (
    FeatureSnapshotEncryptor,
    canonicalize_json,
    compute_snapshot_digest,
)
from app.models.all_models import (
    AuditLog,
    CaregiverAuthorization,
    Patient,
    RevokedToken,
    User,
)
from app.schemas.patient_journey import CaregiverAuthorizationCreate
from app.services.patient_journey_service import PatientJourneyService


# ---------------------------------------------------------------------------
# 1. PatientJourneyService.record_consent CAREGIVER_ACCESS Regression
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_record_consent_caregiver_suspend_and_selective_reactivation(phase6c_env):
    """
    Regression:
    - Grant CAREGIVER_ACCESS -> active delegations succeed.
    - Suspend global CAREGIVER_ACCESS (granted=False) -> tags active rows with
      [GLOBAL_CONSENT_SUSPENDED], sets is_active=False & revoked_at, blocks access fail-closed.
    - Reactivate global CAREGIVER_ACCESS (granted=True) -> restores ONLY rows carrying
      [GLOBAL_CONSENT_SUSPENDED], while individually revoked delegations stay permanently revoked.
    """
    session_factory = phase6c_env["session_factory"]
    org_a_id = phase6c_env["org_a_id"]
    pat_a_id = phase6c_env["pat_a_id"]
    admin_a_id = phase6c_env["admin_a_id"]

    cg_global_id = str(uuid.uuid4())
    cg_plain_notes_id = str(uuid.uuid4())
    cg_individual_id = str(uuid.uuid4())
    pw = hash_password("CaregiverPass@2026!")

    async with session_factory() as db:
        db.add_all([
            User(
                id=cg_global_id,
                organization_id=org_a_id,
                email="cg.spouse@hospital-a.example.com",
                hashed_password=pw,
                full_name="Spouse Caregiver",
                role="CAREGIVER",
                is_active=True,
            ),
            User(
                id=cg_plain_notes_id,
                organization_id=org_a_id,
                email="cg.sibling@hospital-a.example.com",
                hashed_password=pw,
                full_name="Sibling Caregiver",
                role="CAREGIVER",
                is_active=True,
            ),
            User(
                id=cg_individual_id,
                organization_id=org_a_id,
                email="cg.revoked@hospital-a.example.com",
                hashed_password=pw,
                full_name="Revoked Caregiver",
                role="CAREGIVER",
                is_active=True,
            ),
        ])
        await db.commit()

    async with session_factory() as db:
        # Grant 3 caregiver delegations under CAREGIVER_ACCESS
        sum_global = await PatientJourneyService.grant_caregiver_access(
            db,
            patient_id=pat_a_id,
            organization_id=org_a_id,
            payload=CaregiverAuthorizationCreate(
                caregiver_email="cg.spouse@hospital-a.example.com",
                relationship_type="SPOUSE",
                permissions="FULL_CARE_DELEGATE",
            ),
            actor_user_id=admin_a_id,
        )
        sum_plain = await PatientJourneyService.grant_caregiver_access(
            db,
            patient_id=pat_a_id,
            organization_id=org_a_id,
            payload=CaregiverAuthorizationCreate(
                caregiver_email="cg.sibling@hospital-a.example.com",
                relationship_type="SIBLING",
                permissions="VIEW_TIMELINE",
            ),
            actor_user_id=admin_a_id,
        )
        sum_indiv = await PatientJourneyService.grant_caregiver_access(
            db,
            patient_id=pat_a_id,
            organization_id=org_a_id,
            payload=CaregiverAuthorizationCreate(
                caregiver_email="cg.revoked@hospital-a.example.com",
                relationship_type="CHILD",
                permissions="VIEW_TIMELINE",
            ),
            actor_user_id=admin_a_id,
        )

        # Attach pre-existing delegation_notes to spouse delegation; keep sibling notes=None
        spouse_row = (
            await db.execute(select(CaregiverAuthorization).where(CaregiverAuthorization.id == sum_global.id))
        ).scalars().first()
        assert spouse_row is not None
        spouse_row.delegation_notes = "Primary spouse delegate"
        await db.commit()

        # Individually revoke the third caregiver BEFORE global suspension
        revoked_summary = await PatientJourneyService.revoke_caregiver_access(
            db,
            patient_id=pat_a_id,
            auth_id=sum_indiv.id,
            organization_id=org_a_id,
            actor_user_id=admin_a_id,
        )
        assert revoked_summary.is_active is False

        # Active caregivers succeed via verify_patient_access; individually revoked fails closed (403)
        cg_global_user = (
            await db.execute(select(User).options(selectinload(User.patient)).where(User.id == cg_global_id))
        ).scalars().first()
        cg_plain_user = (
            await db.execute(select(User).options(selectinload(User.patient)).where(User.id == cg_plain_notes_id))
        ).scalars().first()
        cg_indiv_user = (
            await db.execute(select(User).options(selectinload(User.patient)).where(User.id == cg_individual_id))
        ).scalars().first()

        pat_ok = await verify_patient_access(pat_a_id, cg_global_user, db, required_permission="FULL_CARE_DELEGATE")
        assert pat_ok.id == pat_a_id
        with pytest.raises(Exception) as exc_indiv:
            await verify_patient_access(pat_a_id, cg_indiv_user, db, required_permission="VIEW_TIMELINE")
        assert getattr(exc_indiv.value, "status_code", None) == 403

        # Suspend global CAREGIVER_ACCESS (granted=False)
        suspend_res = await PatientJourneyService.record_consent(
            db,
            patient_id=pat_a_id,
            organization_id=org_a_id,
            consent_type="CAREGIVER_ACCESS",
            granted=False,
            notes="Patient temporarily paused caregiver portal access",
            actor_user_id=admin_a_id,
        )
        assert suspend_res.granted is False
        assert suspend_res.revoked_at is not None

        spouse_row = (
            await db.execute(select(CaregiverAuthorization).where(CaregiverAuthorization.id == sum_global.id))
        ).scalars().first()
        sibling_row = (
            await db.execute(select(CaregiverAuthorization).where(CaregiverAuthorization.id == sum_plain.id))
        ).scalars().first()
        indiv_row = (
            await db.execute(select(CaregiverAuthorization).where(CaregiverAuthorization.id == sum_indiv.id))
        ).scalars().first()

        assert spouse_row.is_active is False
        assert spouse_row.revoked_at is not None
        assert spouse_row.delegation_notes == "Primary spouse delegate [GLOBAL_CONSENT_SUSPENDED]"

        assert sibling_row.is_active is False
        assert sibling_row.revoked_at is not None
        assert sibling_row.delegation_notes == "[GLOBAL_CONSENT_SUSPENDED]"

        # Individually revoked caregiver MUST NOT acquire [GLOBAL_CONSENT_SUSPENDED]
        assert indiv_row.is_active is False
        assert indiv_row.revoked_at is not None
        assert "[GLOBAL_CONSENT_SUSPENDED]" not in (indiv_row.delegation_notes or "")

        # Active list is empty and access is fail-closed
        assert await PatientJourneyService.get_caregivers(db, pat_a_id, org_a_id) == []
        with pytest.raises(Exception) as exc_suspended:
            await verify_patient_access(pat_a_id, cg_global_user, db, required_permission="VIEW_TIMELINE")
        assert getattr(exc_suspended.value, "status_code", None) == 403

        # Reactivate global CAREGIVER_ACCESS (granted=True)
        reactivate_res = await PatientJourneyService.record_consent(
            db,
            patient_id=pat_a_id,
            organization_id=org_a_id,
            consent_type="CAREGIVER_ACCESS",
            granted=True,
            notes="Patient restored caregiver access",
            actor_user_id=admin_a_id,
        )
        assert reactivate_res.granted is True
        assert reactivate_res.revoked_at is None

        await db.refresh(spouse_row)
        await db.refresh(sibling_row)
        await db.refresh(indiv_row)

        assert spouse_row.is_active is True
        assert spouse_row.revoked_at is None
        assert spouse_row.delegation_notes == "Primary spouse delegate"

        assert sibling_row.is_active is True
        assert sibling_row.revoked_at is None
        assert sibling_row.delegation_notes is None

        # Individually revoked caregiver remains permanently revoked!
        assert indiv_row.is_active is False
        assert indiv_row.revoked_at is not None

        active_after = await PatientJourneyService.get_caregivers(db, pat_a_id, org_a_id)
        assert {c.caregiver_user_id for c in active_after} == {cg_global_id, cg_plain_notes_id}

        assert (await verify_patient_access(pat_a_id, cg_global_user, db, required_permission="VIEW_TIMELINE")).id == pat_a_id
        assert (await verify_patient_access(pat_a_id, cg_plain_user, db, required_permission="VIEW_TIMELINE")).id == pat_a_id
        with pytest.raises(Exception) as exc_still_revoked:
            await verify_patient_access(pat_a_id, cg_indiv_user, db, required_permission="VIEW_TIMELINE")
        assert getattr(exc_still_revoked.value, "status_code", None) == 403

        consents = await PatientJourneyService.list_consents(db, pat_a_id, org_a_id)
        assert [c.granted for c in consents[:2]] == [True, False]


# ---------------------------------------------------------------------------
# 2. Snapshot Crypto Regression (MVENV1, InvalidTag, Rotation, Missing Keys)
# ---------------------------------------------------------------------------


def test_snapshot_crypto_mvenv1_aad_invalid_tag_rotation_and_errors():
    key_v1 = base64.b64encode(os.urandom(32)).decode("ascii")
    key_v2 = base64.b64encode(os.urandom(32)).decode("ascii")
    ring_json = json.dumps({"v1": key_v1, "v2": key_v2})

    kms = LocalDevKeyManagementProvider(
        key_id="kms-snap-reg",
        active_version="v1",
        master_key_b64=key_v1,
        keyring_json=ring_json,
    )
    enc = FeatureSnapshotEncryptor(
        key_id="kms-snap-reg",
        key_version="v1",
        kms_provider=kms,
        use_envelope=True,
    )

    # Canonicalization with NFD vs NFC Unicode, lists, and float NaN
    payload_nfd = {"note": "Cafe\u0301", "scores": [1.1234567, float("nan")], "hr": 84}
    payload_nfc = {"note": "Caf\u00e9", "scores": [1.123457, None], "hr": 84}
    assert canonicalize_json(payload_nfd) == canonicalize_json(payload_nfc)
    assert compute_snapshot_digest(payload_nfd) == compute_snapshot_digest(payload_nfc)

    features = {"heart_rate": 88.5, "notes": ["stable", "Caf\u00e9"]}
    aad_enc1 = "org=org_alpha|enc=enc_1|model=readmission_30d"
    envelope_v1, digest = enc.encrypt_snapshot(features, aad_context=aad_enc1)
    assert digest == compute_snapshot_digest(features)

    # Verify MVENV1 magic header inside base64 ciphertext
    raw_ct = base64.b64decode(envelope_v1["ciphertext"])
    assert raw_ct.startswith(b"MVENV1")

    # Decrypt without explicit organization_id (parsed from aad_context org=...)
    assert enc.decrypt_snapshot(envelope_v1, aad_context=aad_enc1) == features

    # Same-org AAD mismatch: KMS EncryptionContext matches org_alpha, AES-GCM AAD differs -> InvalidTag
    with pytest.raises(InvalidTag):
        enc.decrypt_snapshot(
            envelope_v1,
            aad_context="org=org_alpha|enc=enc_2|model=readmission_30d",
            organization_id="org_alpha",
        )

    # Cross-org decryption failure -> KeyManagementError from KMS context mismatch
    with pytest.raises(KeyManagementError):
        enc.decrypt_snapshot(
            envelope_v1,
            aad_context="org=org_beta|enc=enc_1|model=readmission_30d",
            organization_id="org_beta",
        )

    # Keyring rotation to v2 and re-wrapping under v2
    assert kms.rotate_key_version(new_version="v2", new_master_key_b64=key_v2) == "v2"
    plain_from_v1 = enc.decrypt_snapshot(envelope_v1, aad_context=aad_enc1, organization_id="org_alpha")
    rewrapped_v2, digest_v2 = enc.encrypt_snapshot(plain_from_v1, aad_context=aad_enc1, organization_id="org_alpha")
    assert digest_v2 == digest
    assert rewrapped_v2["key_version"] == "v2"
    assert enc.decrypt_snapshot(envelope_v1, aad_context=aad_enc1) == features
    assert enc.decrypt_snapshot(rewrapped_v2, aad_context=aad_enc1) == features

    # Missing/disabled key version in fresh provider -> KeyManagementError
    other_kms = LocalDevKeyManagementProvider(
        key_id="kms-snap-reg",
        active_version="v99",
        master_key_b64=base64.b64encode(os.urandom(32)).decode("ascii"),
        keyring_json="{}",
    )
    other_enc = FeatureSnapshotEncryptor(key_id="kms-snap-reg", key_version="v99", kms_provider=other_kms, use_envelope=True)
    with pytest.raises(KeyManagementError, match="unknown key version"):
        other_enc.decrypt_snapshot(envelope_v1, aad_context=aad_enc1, organization_id="org_alpha")

    # Lazy _kms_provider fallback on MVENV1 decrypt + direct AES-256-GCM legacy mode
    direct_key_b64 = base64.b64encode(os.urandom(32)).decode("ascii")
    direct_enc = FeatureSnapshotEncryptor(key_b64=direct_key_b64, use_envelope=False)
    direct_env, _ = direct_enc.encrypt_snapshot(features, aad_context=aad_enc1)
    assert not base64.b64decode(direct_env["ciphertext"]).startswith(b"MVENV1")
    assert direct_enc.decrypt_snapshot(direct_env, aad_context=aad_enc1) == features

    # Invalid direct key length raises ValueError
    with pytest.raises(ValueError, match="32 bytes"):
        FeatureSnapshotEncryptor(key_b64=base64.b64encode(b"too-short").decode("ascii"))

    # MVENV1 envelope decryption when _kms_provider is None falls back to get_kms_provider()
    get_kms_provider(reset=True)
    default_env_enc = FeatureSnapshotEncryptor(use_envelope=True)
    default_env, _ = default_env_enc.encrypt_snapshot(features, aad_context=aad_enc1, organization_id="org_alpha")
    lazy_enc = FeatureSnapshotEncryptor(key_b64=direct_key_b64, use_envelope=False)
    lazy_enc._kms_provider = None
    assert lazy_enc.decrypt_snapshot(default_env, aad_context=aad_enc1, organization_id="org_alpha") == features


# ---------------------------------------------------------------------------
# 3. kms_secrets.py Uncovered Branches
# ---------------------------------------------------------------------------


def test_kms_secrets_providers_audit_ring_and_redaction(monkeypatch):
    # Canonical empty AAD
    assert canonical_encryption_context_aad(None) == b"{}"
    assert canonical_encryption_context_aad({}) == b"{}"

    # Invalid keyring & invalid master key
    with pytest.raises(KeyManagementError, match="32 bytes"):
        LocalDevKeyManagementProvider(keyring_json=json.dumps({"bad": base64.b64encode(b"123").decode()}))
    with pytest.raises(KeyManagementError, match="32 bytes"):
        LocalDevKeyManagementProvider(master_key_b64=base64.b64encode(b"short").decode())

    kms = LocalDevKeyManagementProvider(key_id="kms-test", active_version="v1")
    # Missing organization_id -> DENIED_CONTEXT
    with pytest.raises(KeyManagementError, match="organization_id"):
        kms.generate_data_key("kms-test", {})
    assert any(e.status == "DENIED_CONTEXT" for e in get_key_access_audit_events())

    # Malformed wrapped DEK blob -> KeyManagementError
    with pytest.raises(KeyManagementError, match="Malformed wrapped DEK blob"):
        kms.decrypt_data_key(b"not-json-blob", {"organization_id": "org-1"})

    # Auto-generated version rotation & invalid rotated key length
    auto_ver = kms.rotate_key_version()
    assert auto_ver.startswith("v2-")
    with pytest.raises(KeyManagementError, match="32 bytes"):
        kms.rotate_key_version(new_version="v-bad", new_master_key_b64=base64.b64encode(b"bad").decode())

    # Active version missing from keyring
    kms.active_version = "v-missing"
    with pytest.raises(KeyManagementError, match="missing from keyring"):
        kms.generate_data_key("kms-test", {"organization_id": "org-1"})

    # AwsKmsKeyManagementProvider & AwsSecretsManagerProvider via boto3 client stub
    calls: List[str] = []
    fake_dek = os.urandom(32)
    fake_wrapped = b"aws-wrapped-dek-blob"

    class FakeKmsClient:
        def generate_data_key(self, KeyId: str, KeySpec: str, EncryptionContext: Dict[str, str]):
            calls.append(f"kms:gen:{KeyId}:{KeySpec}:{EncryptionContext['organization_id']}")
            return {"Plaintext": fake_dek, "CiphertextBlob": fake_wrapped}

        def decrypt(self, CiphertextBlob: bytes, EncryptionContext: Dict[str, str]):
            calls.append(f"kms:dec:{EncryptionContext['organization_id']}")
            return {"Plaintext": fake_dek, "KeyId": "arn:aws:kms:ap-south-1:111:key/test"}

    class FakeSecretsClient:
        def __init__(self) -> None:
            self.fetch_count = 0

        def get_secret_value(self, SecretId: str):
            self.fetch_count += 1
            calls.append(f"sm:get:{SecretId}")
            return {"SecretString": json.dumps({"DB_PASS": "s3cr3t-value", "API_KEY": "k-999"})}

    fake_sm_client = FakeSecretsClient()
    fake_boto3 = types.SimpleNamespace(
        client=lambda service, region_name=None: FakeKmsClient() if service == "kms" else fake_sm_client
    )
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)

    aws_kms = AwsKmsKeyManagementProvider(key_id="arn:aws:kms:ap-south-1:111:key/test", region_name="ap-south-1")
    with pytest.raises(KeyManagementError, match="organization_id"):
        aws_kms.generate_data_key("key-1", {})
    pt, ct_blob, ver = aws_kms.generate_data_key("", {"organization_id": "org-aws"})
    assert pt == fake_dek and ct_blob == fake_wrapped and ver
    assert aws_kms.decrypt_data_key(ct_blob, {"organization_id": "org-aws"}) == fake_dek
    with pytest.raises(KeyManagementError, match="Terraform"):
        aws_kms.rotate_key_version("v2")
    summary = aws_kms.status_summary()
    assert summary["provider"] == "aws_kms"
    assert summary["aws_kms_verified"] is True

    # get_kms_provider aws_kms switch and cleanup reset
    monkeypatch.setattr(settings, "KMS_PROVIDER", "aws_kms")
    try:
        assert isinstance(get_kms_provider(reset=True), AwsKmsKeyManagementProvider)
    finally:
        monkeypatch.setattr(settings, "KMS_PROVIDER", "local")
        get_kms_provider(reset=True)

    # LocalEnvSecretProvider
    monkeypatch.setenv("MEDIVORA_TEST_ENV_SECRET", "env-secret-ok")
    local_secrets = LocalEnvSecretProvider()
    assert local_secrets.get_secret("MEDIVORA_TEST_ENV_SECRET") == "env-secret-ok"
    assert local_secrets.get_secret("PROJECT_NAME") == settings.PROJECT_NAME
    assert local_secrets.get_secret("NONEXISTENT_SECRET_XYZ") is None

    # AwsSecretsManagerProvider missing secret_name + cached fetch
    with pytest.raises(KeyManagementError, match="AWS_SECRET_NAME"):
        AwsSecretsManagerProvider(secret_name="").get_secret("DB_PASS")

    sm_provider = AwsSecretsManagerProvider(secret_name="medivora/prod/app", region_name="ap-south-1")
    assert sm_provider.get_secret("DB_PASS") == "s3cr3t-value"
    assert sm_provider.get_secret("API_KEY") == "k-999"
    assert sm_provider.get_secret("MISSING") is None
    assert fake_sm_client.fetch_count == 1  # cached after initial load

    monkeypatch.setattr(settings, "SECRET_PROVIDER", "aws_secrets_manager")
    assert isinstance(get_secret_provider(), AwsSecretsManagerProvider)
    monkeypatch.setattr(settings, "SECRET_PROVIDER", "env")
    assert isinstance(get_secret_provider(), LocalEnvSecretProvider)

    # Ring buffer trim (> 1000 entries trims to 500) without leaving stale test spam
    with kms_secrets._AUDIT_LOCK:
        saved_log = list(kms_secrets._KEY_ACCESS_AUDIT_LOG)
    try:
        for i in range(1005):
            record_key_access_event("local_dev_kms", "GenerateDataKey", f"k-{i}", "v1", {"organization_id": "org-ring"}, "SUCCESS")
        with kms_secrets._AUDIT_LOCK:
            total_len = len(kms_secrets._KEY_ACCESS_AUDIT_LOG)
        assert total_len <= 1000
        events_ring = get_key_access_audit_events(organization_id="org-ring")
        ring_key_ids = {e.key_id for e in events_ring}
        assert "k-0" not in ring_key_ids
        assert "k-1004" in ring_key_ids
    finally:
        with kms_secrets._AUDIT_LOCK:
            kms_secrets._KEY_ACCESS_AUDIT_LOG[:] = saved_log

    # SensitiveLogRedactionFilter across all supported secret patterns + formatting edge case
    redactor = SensitiveLogRedactionFilter()
    rec = logging.LogRecord(
        name="medivora.test",
        level=logging.WARNING,
        pathname=__file__,
        lineno=1,
        msg=(
            "Bearer hdr.pay.sig secret_key=sk_live_999 signing_secret='sig_abc' "
            "refresh_token=rt_123 access_token=at_456 password=PassWord99! "
            "db=postgresql+asyncpg://admin:SuperDbPass@rds:5432/db ssn=987-65-4321"
        ),
        args=(),
        exc_info=None,
    )
    assert redactor.filter(rec) is True
    for leaked in ("hdr.pay.sig", "sk_live_999", "sig_abc", "rt_123", "at_456", "PassWord99!", "SuperDbPass", "987-65-4321"):
        assert leaked not in rec.msg
    assert "[REDACTED_JWT]" in rec.msg
    assert "[REDACTED_CRED]" in rec.msg
    assert "[REDACTED_GOV_ID]" in rec.msg

    # Formatting error in LogRecord returns True safely without raising
    bad_rec = logging.LogRecord("medivora.test", logging.INFO, __file__, 1, "bad %s %s", ("only_one",), None)
    assert redactor.filter(bad_rec) is True


# ---------------------------------------------------------------------------
# 4. rate_limiter.py Uncovered Branches
# ---------------------------------------------------------------------------


def test_rate_limiter_sliding_window_lockout_and_redis_fallback(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(rate_limiter.time, "monotonic", lambda: clock[0])

    mem = InMemoryAuthRateLimiter()
    assert mem.check_ip_burst("10.0.0.1", max_requests=2, window_seconds=30) == (True, 0)
    assert mem.check_ip_burst("10.0.0.1", max_requests=2, window_seconds=30) == (True, 0)
    blocked, retry = mem.check_ip_burst("10.0.0.1", max_requests=2, window_seconds=30)
    assert blocked is False and retry >= 1

    # Advance past window -> _prune clears old timestamps
    clock[0] += 35.0
    assert mem.check_ip_burst("10.0.0.1", max_requests=2, window_seconds=30) == (True, 0)

    # Login failure lockout & clearing
    mem.record_login_failure("10.0.0.1", "Dr@Hospital.org", window_seconds=60)
    mem.record_login_failure("10.0.0.1", "dr@hospital.org", window_seconds=60)
    assert mem.is_login_blocked("10.0.0.1", "dr@hospital.org", max_failures=2, window_seconds=60)[0] is True
    mem.clear_login_failures("10.0.0.1", "dr@hospital.org")
    assert mem.is_login_blocked("10.0.0.1", "dr@hospital.org", max_failures=2, window_seconds=60) == (False, 0)

    # Expiration pruning of failed logins
    mem.record_login_failure("10.0.0.2", "u@h.org", window_seconds=10)
    clock[0] += 15.0
    mem.record_login_failure("10.0.0.2", "u@h.org", window_seconds=10)
    assert mem.is_login_blocked("10.0.0.2", "u@h.org", max_failures=2, window_seconds=10) == (False, 0)

    # HybridRedisAuthRateLimiter with working Redis stub -> then raising Redis errors -> fallback
    store: Dict[str, int] = {}
    ttls: Dict[str, int] = {}
    raise_on_ops = [False]

    class FakeRedisClient:
        def ping(self):
            return True

        def incr(self, key: str):
            if raise_on_ops[0]:
                raise ConnectionError("redis down")
            store[key] = store.get(key, 0) + 1
            return store[key]

        def expire(self, key: str, seconds: int):
            ttls[key] = seconds

        def ttl(self, key: str):
            return ttls.get(key, 10)

        def get(self, key: str):
            if raise_on_ops[0]:
                raise ConnectionError("redis down")
            return str(store[key]) if key in store else None

        def delete(self, key: str):
            if raise_on_ops[0]:
                raise ConnectionError("redis down")
            store.pop(key, None)

    monkeypatch.setitem(sys.modules, "redis", types.SimpleNamespace(Redis=lambda **kw: FakeRedisClient()))
    monkeypatch.setattr(settings, "REQUIRE_REDIS_READINESS", True)

    hybrid = HybridRedisAuthRateLimiter()
    assert hybrid.check_ip_burst("10.1.1.1", max_requests=1, window_seconds=45) == (True, 0)
    assert hybrid.check_ip_burst("10.1.1.1", max_requests=1, window_seconds=45) == (False, 45)
    assert hybrid.is_login_blocked("10.1.1.1", "a@b.com", max_failures=2, window_seconds=60) == (False, 0)
    hybrid.record_login_failure("10.1.1.1", "a@b.com", window_seconds=60)
    hybrid.record_login_failure("10.1.1.1", "a@b.com", window_seconds=60)
    assert hybrid.is_login_blocked("10.1.1.1", "a@b.com", max_failures=2, window_seconds=60) == (True, 60)
    hybrid.clear_login_failures("10.1.1.1", "a@b.com")
    assert hybrid.is_login_blocked("10.1.1.1", "a@b.com", max_failures=2, window_seconds=60) == (False, 0)

    # Redis runtime failure -> automatic in-memory fallback
    raise_on_ops[0] = True
    assert hybrid.check_ip_burst("10.1.1.2", max_requests=1, window_seconds=30) == (True, 0)
    assert hybrid.check_ip_burst("10.1.1.2", max_requests=1, window_seconds=30)[0] is False
    hybrid.record_login_failure("10.1.1.2", "fb@b.com", window_seconds=30)
    assert hybrid.is_login_blocked("10.1.1.2", "fb@b.com", max_failures=1, window_seconds=30)[0] is True
    hybrid.clear_login_failures("10.1.1.2", "fb@b.com")
    assert hybrid.is_login_blocked("10.1.1.2", "fb@b.com", max_failures=1, window_seconds=30) == (False, 0)

    # Redis ping failure on init -> _redis_client is None
    class FailingPingRedis:
        def ping(self):
            raise ConnectionError("ping failed")

    monkeypatch.setitem(sys.modules, "redis", types.SimpleNamespace(Redis=lambda **kw: FailingPingRedis()))
    hybrid.reset()
    assert hybrid._get_redis() is None


# ---------------------------------------------------------------------------
# 5. security.py Uncovered Branches
# ---------------------------------------------------------------------------


def test_security_password_hashing_and_jwt_branches(monkeypatch):
    # Argon2id path
    h_argon = hash_password("StrongMedPass#2026")
    assert verify_password("StrongMedPass#2026", h_argon) is True
    assert verify_password("WrongPass", h_argon) is False
    assert verify_password("StrongMedPass#2026", "corrupted-argon-hash") is False

    # PBKDF2 fallback path
    monkeypatch.setattr(security, "_HAS_ARGON2", False)
    h_pbkdf2 = hash_password("FallbackPass#2026")
    assert h_pbkdf2.startswith("pbkdf2:sha256:100000$")
    assert verify_password("FallbackPass#2026", h_pbkdf2) is True
    assert verify_password("WrongPass", h_pbkdf2) is False
    assert verify_password("FallbackPass#2026", "pbkdf2:malformed") is False
    assert verify_password("FallbackPass#2026", "unknown_format") is False

    # PyJWT refresh token fid + expired + wrong alg + missing claims
    rf_tok, rf_jti = create_refresh_token("user-123", family_id="fam-abc")
    rf_payload = decode_token(rf_tok)
    assert rf_payload is not None
    assert rf_payload["jti"] == rf_jti
    assert rf_payload["fid"] == "fam-abc"
    assert rf_payload["type"] == "refresh"

    expired_tok, _ = create_access_token("user-123", expires_delta=timedelta(seconds=-10))
    assert decode_token(expired_tok) is None

    wrong_alg_tok = jwt.encode(
        {"sub": "user-123", "exp": int((datetime.now(timezone.utc) + timedelta(minutes=5)).timestamp())},
        settings.SECRET_KEY,
        algorithm="HS512",
    )
    assert decode_token(wrong_alg_tok) is None

    no_sub_tok = jwt.encode(
        {"exp": int((datetime.now(timezone.utc) + timedelta(minutes=5)).timestamp())},
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    assert decode_token(no_sub_tok) is None

    # Pure HMAC fallback (_HAS_JOSE=False)
    monkeypatch.setattr(security, "_HAS_JOSE", False)
    hmac_access, _ = create_access_token("user-hmac")
    hmac_refresh, _ = create_refresh_token("user-hmac", family_id="fam-hmac")
    assert decode_token(hmac_access)["sub"] == "user-hmac"
    assert decode_token(hmac_refresh)["fid"] == "fam-hmac"
    assert decode_token("invalid.token") is None
    assert decode_token(hmac_access[:-3] + "xyz") is None
    expired_hmac, _ = create_access_token("user-hmac", expires_delta=timedelta(seconds=-5))
    assert decode_token(expired_hmac) is None
    assert decode_token(wrong_alg_tok) is None


# ---------------------------------------------------------------------------
# 6. privacy_security.py Uncovered Branches
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_privacy_security_rls_helpers_masking_and_audit_chain(phase6c_env):
    # Masking & redaction edge cases
    assert mask_phone(None) is None
    assert mask_phone("1234") == "****"
    assert mask_phone("+91-9876501122") == "**********1122"

    assert mask_email(None) is None
    assert mask_email("not-an-email") is None
    assert mask_email("a@medivora.health") == "a***@medivora.health"
    assert mask_email("aarav@medivora.health") == "aa***@medivora.health"

    redacted = redact_dict_sensitive_fields({
        "password": "secret",
        "nested": {"access_token": "tok", "safe": "ok"},
    })
    assert redacted == {"password": "[REDACTED]", "nested": {"access_token": "[REDACTED]", "safe": "ok"}}

    # PostgreSQL dialect RLS context helpers
    executed: List[tuple[str, Any]] = []

    class FakePgSession:
        def get_bind(self):
            return types.SimpleNamespace(dialect=types.SimpleNamespace(name="postgresql"))

        async def execute(self, stmt, params=None):
            executed.append((str(stmt), params))

    pg_sess = FakePgSession()
    await set_tenant_rls_context(pg_sess, "org-pg-1")
    await clear_tenant_rls_context(pg_sess)
    assert len(executed) == 2
    assert "current_organization_id" in executed[0][0] and executed[0][1] == {"org_id": "org-pg-1"}
    assert "''" in executed[1][0]

    # Audit chain valid -> broken prev_event_hash -> tamper detected
    session_factory = phase6c_env["session_factory"]
    org_a_id = phase6c_env["org_a_id"]
    admin_a_id = phase6c_env["admin_a_id"]

    async with session_factory() as db:
        e1 = await append_tamper_evident_audit(
            db, organization_id=org_a_id, user_id=admin_a_id, action="E1", resource_type="TEST", details={"password": "hide"}
        )
        await db.flush()
        assert e1.details["password"] == "[REDACTED]"
        e2 = await append_tamper_evident_audit(
            db, organization_id=org_a_id, user_id=admin_a_id, action="E2", resource_type="TEST"
        )
        await db.commit()

        ok = await verify_tenant_audit_chain(db, org_a_id)
        assert ok["valid"] is True and ok["checked_records"] == 2

        # Break prev_event_hash link
        e2.prev_event_hash = "f" * 64
        await db.commit()
        broken = await verify_tenant_audit_chain(db, org_a_id)
        assert broken["valid"] is False
        assert broken["reason"] == "prev_event_hash_mismatch"
        assert broken["broken_record_id"] == e2.id


# ---------------------------------------------------------------------------
# 7. security_privacy.py Endpoints Coverage
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_security_privacy_break_glass_caps_reviews_kms_and_deletion_lifecycle(phase6c_env, monkeypatch):
    client = phase6c_env["client"]
    pat_a_id = phase6c_env["pat_a_id"]

    dr_a_tok = (
        await client.post("/api/v1/auth/login", json={"email": "dr.alpha@hospital-a.example.com", "password": "SecurePass@2026!"})
    ).json()["access_token"]
    admin_a_tok = (
        await client.post("/api/v1/auth/login", json={"email": "admin.alpha@hospital-a.example.com", "password": "SecurePass@2026!"})
    ).json()["access_token"]
    pat_a_tok = (
        await client.post("/api/v1/auth/login", json={"email": "pat.alpha@hospital-a.example.com", "password": "SecurePass@2026!"})
    ).json()["access_token"]
    admin_b_tok = (
        await client.post("/api/v1/auth/login", json={"email": "admin.beta@hospital-b.example.com", "password": "SecurePass@2026!"})
    ).json()["access_token"]

    # Invalid reason_code -> 400
    bad_code = await client.post(
        "/api/v1/security/break-glass",
        headers={"Authorization": f"Bearer {dr_a_tok}"},
        json={
            "patient_id": pat_a_id,
            "reason_code": "INVALID_CODE",
            "clinical_justification": "Testing invalid reason code validation gate.",
            "duration_minutes": 30,
        },
    )
    assert bad_code.status_code == 400

    # Policy max duration cap enforcement -> 400
    monkeypatch.setattr(settings, "BREAK_GLASS_MAX_DURATION_MINUTES", 30)
    over_cap = await client.post(
        "/api/v1/security/break-glass",
        headers={"Authorization": f"Bearer {dr_a_tok}"},
        json={
            "patient_id": pat_a_id,
            "reason_code": "EMERGENCY_TRIAGE",
            "clinical_justification": "Testing policy duration cap enforcement.",
            "duration_minutes": 60,
        },
    )
    assert over_cap.status_code == 400
    monkeypatch.setattr(settings, "BREAK_GLASS_MAX_DURATION_MINUTES", 240)

    # Missing patient -> 404
    not_found = await client.post(
        "/api/v1/security/break-glass",
        headers={"Authorization": f"Bearer {dr_a_tok}"},
        json={
            "patient_id": str(uuid.uuid4()),
            "reason_code": "EMERGENCY_TRIAGE",
            "clinical_justification": "Testing missing patient handling.",
            "duration_minutes": 15,
        },
    )
    assert not_found.status_code == 404

    # Create valid break-glass grant & list reviews scoped by organization
    bg = await client.post(
        "/api/v1/security/break-glass",
        headers={"Authorization": f"Bearer {dr_a_tok}"},
        json={
            "patient_id": pat_a_id,
            "reason_code": "UNRESPONSIVE_PATIENT",
            "clinical_justification": "Unresponsive arrival in ED requiring immediate chart lookup.",
            "duration_minutes": 20,
        },
    )
    assert bg.status_code == 201
    grant_id = bg.json()["grant_id"]

    reviews_a = await client.get("/api/v1/security/break-glass/reviews", headers={"Authorization": f"Bearer {admin_a_tok}"})
    assert reviews_a.status_code == 200
    assert any(r["id"] == grant_id for r in reviews_a.json())

    reviews_b = await client.get("/api/v1/security/break-glass/reviews", headers={"Authorization": f"Bearer {admin_b_tok}"})
    assert reviews_b.status_code == 200
    assert all(r["id"] != grant_id for r in reviews_b.json())

    # Unknown grant review -> 404; cross-org review -> 403; FLAGGED_VIOLATION -> 200
    assert (
        await client.post(
            f"/api/v1/security/break-glass/{uuid.uuid4()}/review",
            headers={"Authorization": f"Bearer {admin_a_tok}"},
            json={"review_status": "APPROVED"},
        )
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/security/break-glass/{grant_id}/review",
            headers={"Authorization": f"Bearer {admin_b_tok}"},
            json={"review_status": "APPROVED"},
        )
    ).status_code == 403
    flagged = await client.post(
        f"/api/v1/security/break-glass/{grant_id}/review",
        headers={"Authorization": f"Bearer {admin_a_tok}"},
        json={"review_status": "FLAGGED_VIOLATION", "review_notes": "Escalated to privacy officer"},
    )
    assert flagged.status_code == 200
    assert flagged.json()["review_status"] == "FLAGGED_VIOLATION"

    # KMS rotate-key KeyManagementError -> 400
    fake_boto3 = types.SimpleNamespace(client=lambda *a, **kw: object())
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)
    monkeypatch.setattr(settings, "KMS_PROVIDER", "aws_kms")
    get_kms_provider(reset=True)
    try:
        rot_err = await client.post(
            "/api/v1/security/kms/rotate-key",
            headers={"Authorization": f"Bearer {admin_a_tok}"},
            json={"new_version": "v-aws"},
        )
        assert rot_err.status_code == 400
    finally:
        monkeypatch.setattr(settings, "KMS_PROVIDER", "local")
        get_kms_provider(reset=True)

    # Deletion request lifecycle (patient creates -> admin lists tenant-scoped -> non-admin forbidden)
    del_pat = await client.post(
        "/api/v1/security/privacy/deletion-requests",
        headers={"Authorization": f"Bearer {pat_a_tok}"},
        json={"patient_id": pat_a_id, "reason": "Patient submitted privacy erasure request"},
    )
    assert del_pat.status_code == 201
    req_id = del_pat.json()["request_id"]
    assert del_pat.json()["status"] == "PENDING_COMPLIANCE_REVIEW"

    list_a = await client.get("/api/v1/security/privacy/deletion-requests", headers={"Authorization": f"Bearer {admin_a_tok}"})
    assert list_a.status_code == 200
    assert any(r["id"] == req_id for r in list_a.json())

    list_b = await client.get("/api/v1/security/privacy/deletion-requests", headers={"Authorization": f"Bearer {admin_b_tok}"})
    assert list_b.status_code == 200
    assert all(r["id"] != req_id for r in list_b.json())

    assert (
        await client.get("/api/v1/security/privacy/deletion-requests", headers={"Authorization": f"Bearer {pat_a_tok}"})
    ).status_code == 403
    assert (
        await client.get("/api/v1/security/audit-chain/verify", headers={"Authorization": f"Bearer {dr_a_tok}"})
    ).status_code == 403


# ---------------------------------------------------------------------------
# 8. deps.py & auth.py Uncovered Branches
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_deps_and_auth_revocations_lockouts_oidc_and_caregiver_gates(phase6c_env, monkeypatch):
    client = phase6c_env["client"]
    session_factory = phase6c_env["session_factory"]
    org_a_id = phase6c_env["org_a_id"]
    pat_a_id = phase6c_env["pat_a_id"]
    pat_b_id = phase6c_env["pat_b_id"]
    dr_a_id = phase6c_env["dr_a_id"]

    # Invalid / refresh token as Bearer access -> 401
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"})).status_code == 401
    rf_as_access, _ = create_refresh_token(dr_a_id)
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {rf_as_access}"})).status_code == 401

    # Non-existent user sub -> 401
    ghost_access, _ = create_access_token(str(uuid.uuid4()))
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {ghost_access}"})).status_code == 401

    # Login wrong password & unknown email -> 401 + LOGIN_FAILURE audit, then lockout -> 429
    assert (
        await client.post("/api/v1/auth/login", json={"email": "nobody@hospital-a.example.com", "password": "Bad"})
    ).status_code == 401

    monkeypatch.setattr(settings, "AUTH_RATE_LIMIT_MAX_FAILURES", 2)
    for _ in range(2):
        assert (
            await client.post(
                "/api/v1/auth/login",
                json={"email": "dr.alpha@hospital-a.example.com", "password": "WrongPassword!"},
            )
        ).status_code == 401
    locked_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "dr.alpha@hospital-a.example.com", "password": "SecurePass@2026!"},
    )
    assert locked_res.status_code == 429
    assert "Retry-After" in locked_res.headers
    auth_rate_limiter.reset()
    monkeypatch.setattr(settings, "AUTH_RATE_LIMIT_MAX_FAILURES", 5)

    # Normal login -> /logout revokes BOTH access token and refresh token
    login_ok = await client.post(
        "/api/v1/auth/login",
        json={"email": "dr.alpha@hospital-a.example.com", "password": "SecurePass@2026!"},
    )
    assert login_ok.status_code == 200
    acc_tok = login_ok.json()["access_token"]
    ref_tok = login_ok.json()["refresh_token"]

    logout_res = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {acc_tok}"},
        json={"refresh_token": ref_tok},
    )
    assert logout_res.status_code == 200
    # Revoked access token rejected by deps.get_current_user
    revoked_me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {acc_tok}"})
    assert revoked_me.status_code == 401
    assert "revoked" in revoked_me.json()["detail"].lower()
    # Revoked refresh token rejected by /refresh
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": ref_tok})).status_code == 401
    # Verify RevokedToken and LOGIN_FAILURE AuditLog rows persisted
    async with session_factory() as db:
        revoked_rows = (await db.execute(select(RevokedToken).where(RevokedToken.user_id == dr_a_id))).scalars().all()
        assert len(revoked_rows) >= 2
        fail_audits = (
            await db.execute(select(AuditLog).where(AuditLog.action == "LOGIN_FAILURE"))
        ).scalars().all()
        assert len(fail_audits) >= 2

    # /refresh error cases: access token as refresh, missing jti, post-logout-all refresh
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": acc_tok})).status_code == 401
    no_jti_rf = jwt.encode(
        {
            "sub": dr_a_id,
            "type": "refresh",
            "exp": int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp()),
        },
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": no_jti_rf})).status_code == 401

    login2 = (
        await client.post("/api/v1/auth/login", json={"email": "dr.alpha@hospital-a.example.com", "password": "SecurePass@2026!"})
    ).json()
    login2_concurrent = (
        await client.post("/api/v1/auth/login", json={"email": "dr.alpha@hospital-a.example.com", "password": "SecurePass@2026!"})
    ).json()
    assert (
        await client.post("/api/v1/auth/logout-all", headers={"Authorization": f"Bearer {login2['access_token']}"})
    ).status_code == 200
    # Concurrent access token (not in RevokedToken table) MUST fail via session_revoked_after (deps.py)
    sess_rev_me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {login2_concurrent['access_token']}"},
    )
    assert sess_rev_me.status_code == 401
    assert "globally revoked" in sess_rev_me.json()["detail"].lower()
    # Refresh token issued before session_revoked_after MUST fail 401
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": login2["refresh_token"]})).status_code == 401

    # Inactive user rejected in deps.get_current_user (400) and /refresh (401)
    inactive_id = str(uuid.uuid4())
    async with session_factory() as db:
        db.add(
            User(
                id=inactive_id,
                organization_id=org_a_id,
                email="inactive@hospital-a.example.com",
                hashed_password=hash_password("Pass@2026!"),
                full_name="Inactive User",
                role="DOCTOR",
                is_active=False,
            )
        )
        await db.commit()
    inact_acc, _ = create_access_token(inactive_id)
    inact_ref, _ = create_refresh_token(inactive_id)
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {inact_acc}"})).status_code == 400
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": inact_ref})).status_code == 401

    # verify_patient_access edge cases: unknown patient (404), patient self vs other (403),
    # insufficient caregiver permission (403), unsupported role (403)
    low_cg_id = str(uuid.uuid4())
    billing_id = str(uuid.uuid4())
    async with session_factory() as db:
        db.add_all([
            User(
                id=low_cg_id,
                organization_id=org_a_id,
                email="cg.low@hospital-a.example.com",
                hashed_password=hash_password("Pass@2026!"),
                full_name="Appointments Caregiver",
                role="CAREGIVER",
                is_active=True,
            ),
            User(
                id=billing_id,
                organization_id=org_a_id,
                email="billing@hospital-a.example.com",
                hashed_password=hash_password("Pass@2026!"),
                full_name="Billing Clerk",
                role="BILLING",
                is_active=True,
            ),
            CaregiverAuthorization(
                id=str(uuid.uuid4()),
                organization_id=org_a_id,
                patient_id=pat_a_id,
                caregiver_user_id=low_cg_id,
                relationship_type="CHILD",
                permissions="APPOINTMENTS_ONLY",
                is_active=True,
                expires_at=None,
            ),
        ])
        await db.commit()

        pat_user = (
            await db.execute(
                select(User).options(selectinload(User.patient)).where(User.email == "pat.alpha@hospital-a.example.com")
            )
        ).scalars().first()
        low_cg = (await db.execute(select(User).options(selectinload(User.patient)).where(User.id == low_cg_id))).scalars().first()
        billing_u = (await db.execute(select(User).options(selectinload(User.patient)).where(User.id == billing_id))).scalars().first()

        # Unknown patient -> 404
        with pytest.raises(Exception) as e404:
            await verify_patient_access(str(uuid.uuid4()), pat_user, db)
        assert getattr(e404.value, "status_code", None) == 404

        # Patient self-access succeeds
        assert (await verify_patient_access(pat_a_id, pat_user, db)).id == pat_a_id

        # Cross-tenant patient -> 403
        with pytest.raises(Exception) as e_cross:
            await verify_patient_access(pat_b_id, pat_user, db)
        assert getattr(e_cross.value, "status_code", None) == 403

        # Same-org another patient accessed by PATIENT -> 403
        pat_a2_id = str(uuid.uuid4())
        db.add(
            Patient(
                id=pat_a2_id,
                organization_id=org_a_id,
                mrn="MRN-ALPHA-OTHER",
                first_name="Other",
                last_name="Alpha",
                date_of_birth="1992-01-01",
                gender="FEMALE",
            )
        )
        await db.commit()
        with pytest.raises(Exception) as e_pat_other:
            await verify_patient_access(pat_a2_id, pat_user, db)
        assert getattr(e_pat_other.value, "status_code", None) == 403

        # Insufficient caregiver permission -> 403
        with pytest.raises(Exception) as e_perm:
            await verify_patient_access(pat_a_id, low_cg, db, required_permission="FULL_CARE_DELEGATE")
        assert getattr(e_perm.value, "status_code", None) == 403
        assert "insufficient" in str(getattr(e_perm.value, "detail", "")).lower()

        # Unsupported role -> 403
        with pytest.raises(Exception) as e_role:
            await verify_patient_access(pat_a_id, billing_u, db)
        assert getattr(e_role.value, "status_code", None) == 403

    # OIDC exchange email fallback (binds oidc_subject when None) & unprovisioned user (401)
    priv, pub_jwk = rsa.generate_private_key(public_exponent=65537, key_size=2048), None
    pub_jwk = json.loads(RSAAlgorithm.to_jwk(priv.public_key()))
    pub_jwk.update({"kid": "kid-email", "use": "sig", "alg": "RS256"})
    issuer = "https://idp.hospital-alpha.example"
    audience = "medivora-saas-api"

    def fake_get(url: str, timeout: float = 5.0):
        req = httpx.Request("GET", url)
        return httpx.Response(200, request=req, json={"keys": [pub_jwk]})

    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(settings, "INSTITUTIONAL_IDP_ISSUER", issuer)
    monkeypatch.setattr(settings, "INSTITUTIONAL_IDP_AUDIENCE", audience)
    monkeypatch.setattr(settings, "INSTITUTIONAL_IDP_DISCOVERY_URL", None)
    monkeypatch.setattr(settings, "INSTITUTIONAL_IDP_JWKS_URL", f"{issuer}/jwks.json")
    monkeypatch.setattr(settings, "INSTITUTIONAL_IDP_JWKS_JSON", None)
    monkeypatch.setattr(settings, "OIDC_REQUIRE_MFA", False)

    now_ts = int(datetime.now(timezone.utc).timestamp())
    email_tok = jwt.encode(
        {
            "iss": issuer,
            "aud": audience,
            "sub": "new-oidc-sub-admin-alpha",
            "email": "admin.alpha@hospital-a.example.com",
            "custom:organization_id": org_a_id,
            "iat": now_ts,
            "exp": now_ts + 300,
        },
        priv,
        algorithm="RS256",
        headers={"kid": "kid-email"},
    )
    exch_ok = await client.post("/api/v1/auth/oidc/exchange", json={"id_token": email_tok})
    assert exch_ok.status_code == 200
    assert exch_ok.json()["organization_id"] == org_a_id

    unknown_tok = jwt.encode(
        {"iss": issuer, "aud": audience, "sub": "unknown-sub", "email": "ghost@nowhere.org", "iat": now_ts, "exp": now_ts + 300},
        priv,
        algorithm="RS256",
        headers={"kid": "kid-email"},
    )
    assert (await client.post("/api/v1/auth/oidc/exchange", json={"id_token": unknown_tok})).status_code == 401

    # IP burst limit on /login, /refresh, /oidc/exchange -> 429
    monkeypatch.setattr(settings, "AUTH_IP_BURST_LIMIT", 1)
    auth_rate_limiter.reset()
    await client.post("/api/v1/auth/login", json={"email": "nobody@hospital-a.example.com", "password": "x"})
    assert (
        await client.post("/api/v1/auth/login", json={"email": "nobody@hospital-a.example.com", "password": "x"})
    ).status_code == 429
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": "x"})).status_code == 429
    assert (await client.post("/api/v1/auth/oidc/exchange", json={"id_token": email_tok})).status_code == 429
    auth_rate_limiter.reset()
    monkeypatch.setattr(settings, "AUTH_IP_BURST_LIMIT", 120)
