"""
Phase 6E HL7 v2 Ingestion, ACK/NACK, MSH-10 Idempotency, DLQ Replay,
and External SMART on FHIR OIDC Scope & Cross-Tenant Security Tests.
"""
from __future__ import annotations

import json
import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm
from sqlalchemy import func
from sqlalchemy.future import select

from app.core.config import settings
from app.models.all_models import AuditLog, Encounter, LabOrder, LabResult, Patient
from app.models.interoperability_models import ExternalIdentifierMapping, InteroperabilityMessageEvent
from tests_phase6e.conftest import make_auth_headers


def _make_rsa_jwk(kid: str):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = json.loads(RSAAlgorithm.to_jwk(private_key.public_key()))
    public_jwk["kid"] = kid
    public_jwk["use"] = "sig"
    public_jwk["alg"] = "RS256"
    return private_key, public_jwk


@pytest.mark.asyncio
async def test_hl7_adt_oru_ingestion_ack_and_idempotency(seeded_interop_context, client):
    ctx = seeded_interop_context
    db = ctx["db"]
    headers = make_auth_headers(ctx["lab_a"].id)

    # 1. ADT^A01 Admit -> creates Patient, Encounter, ExternalIdentifierMapping & returns MSA|AA
    adt_a01 = (
        "MSH|^~\\&|EXT_ADT|HOSP_EXT|MEDIVORA|ORG_A|20261126100000||ADT^A01|MSG-A01-1001|P|2.5.1\r"
        "EVN|A01|20261126100000\r"
        "PID|1||EXT-PAT-9001^^^EXT_HOSP^MR||Mehta^Kavita||19820915|F|||12 MG Road^^Bengaluru^KA^560001||9876500001\r"
        "PV1|1|I|WARD-3A^^^HOSP_EXT||||DR-101||||||||||||VN-9001|||||||||||||||||||||||||20261126095500"
    )
    res_a01 = await client.post("/api/v1/interoperability/hl7/ingest", headers=headers, json={"raw_message": adt_a01})
    assert res_a01.status_code == 200, res_a01.text
    b_a01 = res_a01.json()
    assert b_a01["status"] == "PROCESSED"
    assert b_a01["ack_code"] == "AA"
    assert "MSA|AA|MSG-A01-1001" in b_a01["ack_payload"]

    # Verify ExternalIdentifierMapping + Patient + Encounter created
    ext = (
        await db.execute(
            select(ExternalIdentifierMapping).where(
                ExternalIdentifierMapping.organization_id == ctx["org_a"].id,
                ExternalIdentifierMapping.external_value == "EXT-PAT-9001",
            )
        )
    ).scalars().first()
    assert ext is not None
    pat = (await db.execute(select(Patient).where(Patient.id == ext.internal_resource_id))).scalars().first()
    assert pat is not None and pat.first_name == "Kavita" and pat.last_name == "Mehta"
    enc = (
        await db.execute(select(Encounter).where(Encounter.patient_id == pat.id, Encounter.organization_id == ctx["org_a"].id))
    ).scalars().first()
    assert enc is not None and enc.status == "IN_PROGRESS"

    # 2. MSH-10 Duplicate Idempotency -> DUPLICATE_SKIPPED + MSA|AA + no duplicate Encounter
    res_dup = await client.post("/api/v1/interoperability/hl7/ingest", headers=headers, json={"raw_message": adt_a01})
    assert res_dup.status_code == 200
    b_dup = res_dup.json()
    assert b_dup["status"] == "DUPLICATE_SKIPPED"
    assert b_dup["ack_code"] == "AA"
    enc_cnt = (
        await db.execute(select(func.count(Encounter.id)).where(Encounter.patient_id == pat.id))
    ).scalar()
    assert enc_cnt == 1

    # 3. ADT^A08 Demographics Update
    adt_a08 = (
        "MSH|^~\\&|EXT_ADT|HOSP_EXT|MEDIVORA|ORG_A|20261126110000||ADT^A08|MSG-A08-1002|P|2.5.1\r"
        "EVN|A08|20261126110000\r"
        "PID|1||EXT-PAT-9001^^^EXT_HOSP^MR||Mehta^Kavita-Rao||19820915|F|||||9876599999\r"
        "PV1|1|I|WARD-3B|||||||||||||||VN-9001"
    )
    res_a08 = await client.post("/api/v1/interoperability/hl7/ingest", headers=headers, json={"raw_message": adt_a08})
    assert res_a08.status_code == 200 and res_a08.json()["ack_code"] == "AA"
    await db.refresh(pat)
    assert pat.first_name == "Kavita-Rao"

    # 4. ADT^A03 Discharge -> COMPLETED
    adt_a03 = (
        "MSH|^~\\&|EXT_ADT|HOSP_EXT|MEDIVORA|ORG_A|20261126150000||ADT^A03|MSG-A03-1003|P|2.5.1\r"
        "EVN|A03|20261126150000\r"
        "PID|1||EXT-PAT-9001^^^EXT_HOSP^MR||Mehta^Kavita-Rao||19820915|F\r"
        "PV1|1|I|WARD-3B|||||||||||||||VN-9001||||||||||||||||||||||||||20261126145000"
    )
    res_a03 = await client.post("/api/v1/interoperability/hl7/ingest", headers=headers, json={"raw_message": adt_a03})
    assert res_a03.status_code == 200 and res_a03.json()["ack_code"] == "AA"
    await db.refresh(enc)
    assert enc.status == "COMPLETED"

    # 5. ORU^R01 Lab Result ingestion -> LabOrder + LabResult with critical flag
    oru_r01 = (
        "MSH|^~\\&|LAB_SYS|HOSP_EXT|MEDIVORA|ORG_A|20261126160000||ORU^R01|MSG-ORU-1004|P|2.5.1\r"
        "PID|1||EXT-PAT-9001^^^EXT_HOSP^MR||Mehta^Kavita-Rao||19820915|F\r"
        "ORC|RE|PL1001|FL1001\r"
        "OBR|1|PL1001|FL1001|2823-3^Potassium^LN|||20261126155000\r"
        "OBX|1|NM|2823-3^Potassium^LN||6.4|mmol/L|3.5-5.1|HH|||F"
    )
    res_oru = await client.post("/api/v1/interoperability/hl7/ingest", headers=headers, json={"raw_message": oru_r01})
    assert res_oru.status_code == 200
    b_oru = res_oru.json()
    assert b_oru["status"] == "PROCESSED"
    assert b_oru["ack_code"] == "AA"

    orders = (
        await db.execute(select(LabOrder).where(LabOrder.patient_id == pat.id, LabOrder.organization_id == ctx["org_a"].id))
    ).scalars().all()
    assert len(orders) >= 1
    results = (
        await db.execute(select(LabResult).where(LabResult.order_id.in_([o.id for o in orders])))
    ).scalars().all()
    assert any(r.test_name == "Potassium" and r.is_critical and r.is_abnormal for r in results)


@pytest.mark.asyncio
async def test_hl7_malformed_nack_dlq_exhaustion_and_audited_replay(seeded_interop_context, client):
    ctx = seeded_interop_context
    db = ctx["db"]
    admin_headers = make_auth_headers(ctx["admin_a"].id)

    # 1. Missing MSH-10 / unknown message -> AR NACK
    bad_no_id = "MSH|^~\\&|EXT|HOSP|MEDIVORA|ORG_A|20261126||FOO^BAR||P|2.5.1\rPID|1||123"
    r_ar = await client.post("/api/v1/interoperability/hl7/ingest", headers=admin_headers, json={"raw_message": bad_no_id})
    assert r_ar.status_code == 200
    assert r_ar.json()["ack_code"] == "AR"
    assert r_ar.json()["status"] in {"FAILED", "DEAD_LETTER"}

    # 2. Malformed PID-7 DOB with valid MSH-10 -> AE NACK, exhaust HL7_MAX_RETRIES -> DEAD_LETTER
    bad_dob = (
        "MSH|^~\\&|EXT_ADT|HOSP_EXT|MEDIVORA|ORG_A|20261126120000||ADT^A01|MSG-DLQ-777|P|2.5.1\r"
        "PID|1||EXT-DLQ-1^^^EXT^MR||Doe^Jane||NOT_A_DOB|F\r"
        "PV1|1|I|ICU"
    )
    last_resp = None
    for _ in range(settings.HL7_MAX_RETRIES):
        last_resp = await client.post(
            "/api/v1/interoperability/hl7/ingest",
            headers=admin_headers,
            json={"raw_message": bad_dob},
        )
        assert last_resp.status_code == 200
        assert last_resp.json()["ack_code"] == "AE"

    assert last_resp is not None
    dlq_body = last_resp.json()
    assert dlq_body["status"] == "DEAD_LETTER"
    event_id = dlq_body["event_id"]

    # 3. Replay DEAD_LETTER event with corrected payload -> REPLAYED + AA + audit trail
    fixed_msg = (
        "MSH|^~\\&|EXT_ADT|HOSP_EXT|MEDIVORA|ORG_A|20261126120500||ADT^A01|MSG-DLQ-777|P|2.5.1\r"
        "PID|1||EXT-DLQ-1^^^EXT^MR||Doe^Jane||19900512|F\r"
        "PV1|1|I|ICU"
    )
    rep_res = await client.post(
        f"/api/v1/interoperability/events/{event_id}/replay",
        headers=admin_headers,
        json={"raw_payload_override": fixed_msg, "reason": "Corrected malformed PID-7 birth date"},
    )
    assert rep_res.status_code == 200, rep_res.text
    rep_body = rep_res.json()
    assert rep_body["status"] == "REPLAYED"
    assert rep_body["ack_code"] == "AA"

    ev_row = (
        await db.execute(select(InteroperabilityMessageEvent).where(InteroperabilityMessageEvent.id == event_id))
    ).scalars().first()
    assert ev_row is not None and ev_row.status == "REPLAYED"

    aud = (
        await db.execute(
            select(AuditLog).where(
                AuditLog.organization_id == ctx["org_a"].id,
                AuditLog.action == "HL7_EVENT_REPLAYED",
            )
        )
    ).scalars().all()
    assert len(aud) >= 1


@pytest.mark.asyncio
async def test_smart_oidc_jwks_scope_enforcement_and_tenant_isolation(seeded_interop_context, client, monkeypatch):
    ctx = seeded_interop_context
    priv, pub_jwk = _make_rsa_jwk("kid-smart-1")
    issuer = "https://smart-idp.hospital-a.example"
    audience = "medivora-fhir-r4"

    monkeypatch.setattr(settings, "SMART_ENABLED", True)
    monkeypatch.setattr(settings, "SMART_ISSUER", issuer)
    monkeypatch.setattr(settings, "INSTITUTIONAL_IDP_AUDIENCE", audience)
    monkeypatch.setattr(settings, "INSTITUTIONAL_IDP_JWKS_URL", f"{issuer}/jwks.json")
    monkeypatch.setattr(settings, "INSTITUTIONAL_IDP_DISCOVERY_URL", None)
    monkeypatch.setattr(settings, "INSTITUTIONAL_IDP_JWKS_JSON", None)
    monkeypatch.setattr(
        httpx,
        "get",
        lambda url, timeout=5.0: httpx.Response(200, request=httpx.Request("GET", url), json={"keys": [pub_jwk]}),
    )

    now = int(time.time())

    # 1. SMART token with ONLY Patient.read -> Patient succeeds (200), Observation denied (403)
    patient_only_tok = jwt.encode(
        {
            "iss": issuer,
            "aud": audience,
            "sub": "smart-sub-doc-a",
            "organization_id": ctx["org_a"].id,
            "scope": "user/Patient.read",
            "iat": now,
            "exp": now + 300,
        },
        priv,
        algorithm="RS256",
        headers={"kid": "kid-smart-1"},
    )
    ok_pat = await client.get(
        f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
        headers={"Authorization": f"Bearer {patient_only_tok}"},
    )
    assert ok_pat.status_code == 200, ok_pat.text

    denied_obs = await client.get(
        "/api/v1/fhir/Observation?category=vital-signs",
        headers={"Authorization": f"Bearer {patient_only_tok}"},
    )
    assert denied_obs.status_code == 403

    # 2. Cross-tenant SMART token (org_b doctor trying to read org_a patient or search) -> 403/404
    cross_tenant_tok = jwt.encode(
        {
            "iss": issuer,
            "aud": audience,
            "sub": "smart-sub-doc-b",
            "organization_id": ctx["org_b"].id,
            "scope": "user/Patient.read user/Observation.read user/Encounter.read",
            "iat": now,
            "exp": now + 300,
        },
        priv,
        algorithm="RS256",
        headers={"kid": "kid-smart-1"},
    )
    ct_res = await client.get(
        f"/api/v1/fhir/Encounter?patient=Patient/{ctx['pat_a'].id}",
        headers={"Authorization": f"Bearer {cross_tenant_tok}"},
    )
    assert ct_res.status_code == 403
    assert ct_res.json()["resourceType"] == "OperationOutcome"

    # 3. Token claiming wrong organization_id for doc_a -> 403
    spoofed_org_tok = jwt.encode(
        {
            "iss": issuer,
            "aud": audience,
            "sub": "smart-sub-doc-a",
            "organization_id": ctx["org_b"].id,
            "scope": "user/*.read",
            "iat": now,
            "exp": now + 300,
        },
        priv,
        algorithm="RS256",
        headers={"kid": "kid-smart-1"},
    )
    spoof_res = await client.get(
        f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
        headers={"Authorization": f"Bearer {spoofed_org_tok}"},
    )
    assert spoof_res.status_code == 403
