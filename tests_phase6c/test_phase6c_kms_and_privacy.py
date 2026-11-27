"""
Phase 6C Tasks 6C.5 & 6C.7 Verification:
KMS Envelope Encryption, Multi-Version Key Rotation, EncryptionContext AAD Binding,
Log Redaction, Emergency Break-Glass Review, Tamper-Evident Audit Chain & PHI Export Masking.
"""
from __future__ import annotations

import logging
import re

import pytest
from sqlalchemy.future import select

from app.core.kms_secrets import (
    KeyManagementError,
    LocalDevKeyManagementProvider,
    SensitiveLogRedactionFilter,
    get_key_access_audit_events,
    get_kms_provider,
)
from app.intelligence.security.snapshot_crypto import FeatureSnapshotEncryptor
from app.models.all_models import AuditLog


def test_envelope_encryption_key_rotation_and_context_aad():
    kms = LocalDevKeyManagementProvider(key_id="kms-snap-6c", active_version="v1")
    enc = FeatureSnapshotEncryptor(kms_provider=kms, use_envelope=True, key_id="kms-snap-6c", key_version="v1")

    features = {"heart_rate": 98.0, "egfr": 54.0, "prior_admissions": 2}
    aad_org_a = "org=org_a|enc=enc_1|model=readmission_30d"

    envelope_v1, digest = enc.encrypt_snapshot(features, aad_context=aad_org_a, organization_id="org_a")
    assert set(envelope_v1.keys()) == {"key_id", "key_version", "algorithm", "nonce", "ciphertext", "auth_tag"}
    assert envelope_v1["algorithm"] == "AES-256-GCM"
    assert envelope_v1["key_version"] == "v1"
    assert re.match(r"^[A-Za-z0-9+/]{16}$", envelope_v1["nonce"])
    assert re.match(r"^[A-Za-z0-9+/=]+$", envelope_v1["ciphertext"])
    assert re.match(r"^[A-Za-z0-9+/]{22}==$", envelope_v1["auth_tag"])
    assert len(digest) == 64

    # Valid unwrap
    assert enc.decrypt_snapshot(envelope_v1, aad_context=aad_org_a, organization_id="org_a") == features

    # Cross-tenant EncryptionContext mismatch MUST fail closed
    with pytest.raises((KeyManagementError, Exception)):
        enc.decrypt_snapshot(envelope_v1, aad_context="org=org_b|enc=enc_1|model=readmission_30d", organization_id="org_b")

    # Rotate KEK to v2 -> historical v1 remains decryptable while new envelopes use v2
    new_ver = kms.rotate_key_version(new_version="v2")
    assert new_ver == "v2"
    envelope_v2, _ = enc.encrypt_snapshot(features, aad_context=aad_org_a, organization_id="org_a")
    assert envelope_v2["key_version"] == "v2"
    assert envelope_v2["ciphertext"] != envelope_v1["ciphertext"]
    assert enc.decrypt_snapshot(envelope_v1, aad_context=aad_org_a, organization_id="org_a") == features
    assert enc.decrypt_snapshot(envelope_v2, aad_context=aad_org_a, organization_id="org_a") == features

    audit_events = get_key_access_audit_events(organization_id="org_a")
    assert any(e.operation == "GenerateDataKey" and e.status == "SUCCESS" for e in audit_events)


def test_sensitive_log_redaction_filter():
    f = SensitiveLogRedactionFilter()
    rec = logging.LogRecord(
        name="medivora.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Auth header Bearer aaa.bbb.ccc failed with password=MySecret123 dsn=postgresql+asyncpg://medivora:TopSecret@db:5432/medivora_db ssn=123-45-6789",
        args=(),
        exc_info=None,
    )
    assert f.filter(rec) is True
    assert "aaa.bbb.ccc" not in rec.msg
    assert "MySecret123" not in rec.msg
    assert "TopSecret" not in rec.msg
    assert "123-45-6789" not in rec.msg
    assert "[REDACTED_JWT]" in rec.msg
    assert "[REDACTED_GOV_ID]" in rec.msg


@pytest.mark.asyncio
async def test_break_glass_audit_chain_kms_rotation_and_privacy_export(phase6c_env):
    client = phase6c_env["client"]
    session_factory = phase6c_env["session_factory"]
    org_b_id = phase6c_env["org_b_id"]
    pat_a_id = phase6c_env["pat_a_id"]
    pat_b_id = phase6c_env["pat_b_id"]

    # Authenticate Hospital A doctor & admin, plus Hospital B doctor
    dr_a_tok = (
        await client.post("/api/v1/auth/login", json={"email": "dr.alpha@hospital-a.example.com", "password": "SecurePass@2026!"})
    ).json()["access_token"]
    admin_a_tok = (
        await client.post("/api/v1/auth/login", json={"email": "admin.alpha@hospital-a.example.com", "password": "SecurePass@2026!"})
    ).json()["access_token"]
    dr_b_tok = (
        await client.post("/api/v1/auth/login", json={"email": "dr.beta@hospital-b.example.com", "password": "SecurePass@2026!"})
    ).json()["access_token"]

    # 1. Cross-tenant break-glass attempt MUST return 403
    cross_bg = await client.post(
        "/api/v1/security/break-glass",
        headers={"Authorization": f"Bearer {dr_b_tok}"},
        json={
            "patient_id": pat_a_id,
            "reason_code": "EMERGENCY_TRIAGE",
            "clinical_justification": "Attempted cross-hospital emergency override",
            "duration_minutes": 30,
        },
    )
    assert cross_bg.status_code == 403

    # 2. Same-tenant break-glass succeeds -> pending review
    bg_res = await client.post(
        "/api/v1/security/break-glass",
        headers={"Authorization": f"Bearer {dr_a_tok}"},
        json={
            "patient_id": pat_a_id,
            "reason_code": "ICU_RESUSCITATION",
            "clinical_justification": "Patient arrived unresponsive in emergency ICU triage requiring immediate chart review.",
            "duration_minutes": 45,
        },
    )
    assert bg_res.status_code == 201, bg_res.text
    grant_id = bg_res.json()["grant_id"]
    assert bg_res.json()["review_status"] == "PENDING_REVIEW"

    # Admin A approves independent doctor's break-glass grant
    rev_ok = await client.post(
        f"/api/v1/security/break-glass/{grant_id}/review",
        headers={"Authorization": f"Bearer {admin_a_tok}"},
        json={"review_status": "APPROVED", "review_notes": "Verified ICU emergency attendance"},
    )
    assert rev_ok.status_code == 200
    assert rev_ok.json()["review_status"] == "APPROVED"

    # Self-review blocked (Admin grants for Pat A then tries self-review -> 403)
    bg_self = await client.post(
        "/api/v1/security/break-glass",
        headers={"Authorization": f"Bearer {admin_a_tok}"},
        json={
            "patient_id": pat_a_id,
            "reason_code": "EMERGENCY_TRIAGE",
            "clinical_justification": "Administrative emergency audit override requiring second administrator approval.",
            "duration_minutes": 30,
        },
    )
    assert bg_self.status_code == 201
    self_rev = await client.post(
        f"/api/v1/security/break-glass/{bg_self.json()['grant_id']}/review",
        headers={"Authorization": f"Bearer {admin_a_tok}"},
        json={"review_status": "APPROVED"},
    )
    assert self_rev.status_code == 403

    # 3. Minimum-necessary redacted PHI export & Deletion Request
    exp_res = await client.get(
        f"/api/v1/security/privacy/patient-export/{pat_a_id}",
        headers={"Authorization": f"Bearer {admin_a_tok}"},
    )
    assert exp_res.status_code == 200
    exp_body = exp_res.json()
    assert exp_body["phone_masked"] == "**********1122"
    assert exp_body["email_masked"] == "aa***@example.com"
    assert "+91-9876501122" not in str(exp_body)

    # Cross-tenant export blocked
    assert (
        await client.get(
            f"/api/v1/security/privacy/patient-export/{pat_b_id}",
            headers={"Authorization": f"Bearer {admin_a_tok}"},
        )
    ).status_code == 403

    del_res = await client.post(
        "/api/v1/security/privacy/deletion-requests",
        headers={"Authorization": f"Bearer {admin_a_tok}"},
        json={"patient_id": pat_a_id, "reason": "Statutory erasure workflow verification under clinical retention hold"},
    )
    assert del_res.status_code == 201
    assert del_res.json()["status"] == "PENDING_COMPLIANCE_REVIEW"

    # 4. KMS status + rotation API (reset singleton cleanly after test)
    get_kms_provider(reset=True)
    rot_res = await client.post(
        "/api/v1/security/kms/rotate-key",
        headers={"Authorization": f"Bearer {admin_a_tok}"},
        json={"new_version": "v6c-rotated"},
    )
    assert rot_res.status_code == 200
    assert rot_res.json()["rotated_to_version"] == "v6c-rotated"
    assert (await client.get("/api/v1/security/kms/status", headers={"Authorization": f"Bearer {admin_a_tok}"})).status_code == 200

    # 5. Tamper-evident audit chain verification -> passes first, then detects tampering!
    verify_ok = await client.get(
        "/api/v1/security/audit-chain/verify",
        headers={"Authorization": f"Bearer {admin_a_tok}"},
    )
    assert verify_ok.status_code == 200
    assert verify_ok.json()["valid"] is True
    assert verify_ok.json()["checked_records"] >= 4

    # Simulate direct DB log manipulation on one chained audit record
    async with session_factory() as db:
        row = (
            await db.execute(select(AuditLog).where(AuditLog.event_hash.is_not(None)).limit(1))
        ).scalars().first()
        assert row is not None
        row.details = {**(row.details or {}), "tampered": True}
        await db.commit()

    verify_tampered = await client.get(
        "/api/v1/security/audit-chain/verify",
        headers={"Authorization": f"Bearer {admin_a_tok}"},
    )
    assert verify_tampered.status_code == 200
    assert verify_tampered.json()["valid"] is False
    assert verify_tampered.json()["reason"] == "event_hash_tamper_detected"
    assert verify_tampered.json()["organization_id"] != org_b_id
