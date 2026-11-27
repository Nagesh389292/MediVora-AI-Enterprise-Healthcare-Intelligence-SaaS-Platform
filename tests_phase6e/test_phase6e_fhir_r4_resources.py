"""
Phase 6E FHIR R4 Verification Suite:
- CapabilityStatement discovery & honest SurgicalCase -> Procedure scope
- All 15 FHIR R4 resource projections against authoritative ORM records
- Search parameters, _count/_offset pagination, ETag / If-Match optimistic locking (412)
- Transaction Bundle atomic rollback & Batch Bundle partial OperationOutcome handling
- PATIENT / CAREGIVER consent boundaries & cross-tenant OperationOutcome isolation
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm
from sqlalchemy import func
from sqlalchemy.future import select

from app.core.config import settings
from app.interoperability.fhir.mappers import SUPPORTED_RESOURCE_TYPES
from app.models.all_models import Patient, PatientConsentRecord
from tests_phase6e.conftest import make_auth_headers


def _make_rsa_jwk(kid: str):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = json.loads(RSAAlgorithm.to_jwk(private_key.public_key()))
    public_jwk["kid"] = kid
    public_jwk["use"] = "sig"
    public_jwk["alg"] = "RS256"
    return private_key, public_jwk


@pytest.mark.asyncio
async def test_capability_statement_and_all_15_resource_projections(seeded_interop_context, client):
    ctx = seeded_interop_context
    headers = make_auth_headers(ctx["admin_a"].id)
    doc_headers = make_auth_headers(ctx["doc_a"].id)

    # 1. CapabilityStatement (unauthenticated metadata discovery)
    meta_res = await client.get("/api/v1/fhir/metadata")
    assert meta_res.status_code == 200
    assert "application/fhir+json" in meta_res.headers["content-type"]
    cap = meta_res.json()
    assert cap["resourceType"] == "CapabilityStatement"
    assert cap["fhirVersion"] == settings.FHIR_SERVER_VERSION
    declared_types = {r["type"] for r in cap["rest"][0]["resource"]}
    assert declared_types == set(SUPPORTED_RESOURCE_TYPES)
    assert len(declared_types) == 15
    proc_meta = next(r for r in cap["rest"][0]["resource"] if r["type"] == "Procedure")
    assert "surgical_cases" in proc_meta["documentation"]

    # 2. Verify all 15 resource projections round-trip cleanly from ORM
    checks = [
        ("Patient", ctx["pat_a"].id),
        ("Practitioner", ctx["doc_a"].id),
        ("Organization", ctx["org_a"].id),
        ("Encounter", ctx["enc_a"].id),
        ("Observation", f"vital-{ctx['vital_a'].id}"),
        ("Observation", f"lab-{ctx['lr_a'].id}"),
        ("Condition", ctx["cond_a"].id),
        ("DiagnosticReport", ctx["lo_a"].id),
        ("MedicationRequest", ctx["rx_a"].id),
        ("AllergyIntolerance", ctx["alg_a"].id),
        ("Appointment", ctx["appt_a"].id),
        ("Procedure", ctx["surg_a"].id),
        ("CarePlan", ctx["instr_a"].id),
        ("Consent", ctx["consent_a"].id),
        ("Provenance", f"ev-{ctx['ev_a'].id}"),
        ("AuditEvent", str(ctx["audit_a"].id)),
    ]
    for rtype, rid in checks:
        res = await client.get(f"/api/v1/fhir/{rtype}/{rid}", headers=headers)
        assert res.status_code == 200, f"Failed GET {rtype}/{rid}: {res.text}"
        body = res.json()
        assert body["resourceType"] == rtype
        assert body["id"] == rid
        assert "ETag" in res.headers

    # Verify SurgicalCase -> Procedure mapping fidelity (no fabricated codes)
    proc_res = await client.get(f"/api/v1/fhir/Procedure/{ctx['surg_a'].id}", headers=headers)
    proc = proc_res.json()
    assert proc["status"] == "completed"
    assert proc["location"]["display"] == "OT-2"
    assert proc["code"]["text"] == "Appendectomy"
    assert proc["code"]["coding"][0]["code"] == "80146002"

    # Verify VitalSign Observation carries curated LOINC codes (readable by Doctor SMART scope)
    obs_res = await client.get(f"/api/v1/fhir/Observation/vital-{ctx['vital_a'].id}", headers=doc_headers)
    assert obs_res.status_code == 200
    obs = obs_res.json()
    assert obs["code"]["coding"][0]["code"] == "85353-1"
    comp_codes = {c["code"]["coding"][0]["code"] for c in obs["component"]}
    assert {"8480-6", "8462-4", "8867-4", "9279-1", "8310-5", "59408-5", "39156-5"}.issubset(comp_codes)


@pytest.mark.asyncio
async def test_fhir_search_pagination_etag_history_and_412_conflict(seeded_interop_context, client):
    ctx = seeded_interop_context
    admin_headers = make_auth_headers(ctx["admin_a"].id)

    # Search with identifier & pagination
    s_res = await client.get(
        "/api/v1/fhir/Patient?identifier=MRN-P6E-101&_count=10&_offset=0",
        headers=admin_headers,
    )
    assert s_res.status_code == 200
    bundle = s_res.json()
    assert bundle["resourceType"] == "Bundle"
    assert bundle["type"] == "searchset"
    assert bundle["total"] == 1
    assert bundle["entry"][0]["resource"]["id"] == ctx["pat_a"].id

    # Pagination offset beyond total returns empty entry while preserving total
    p_res = await client.get(
        "/api/v1/fhir/Observation?category=vital-signs&_count=1&_offset=5",
        headers=admin_headers,
    )
    assert p_res.status_code == 200
    assert p_res.json()["entry"] == []

    # Create Patient -> 201 + ETag W/"1"
    create_res = await client.post(
        "/api/v1/fhir/Patient",
        headers=admin_headers,
        json={
            "resourceType": "Patient",
            "name": [{"family": "Kulkarni", "given": ["Ananya"]}],
            "gender": "female",
            "birthDate": "1991-04-20",
        },
    )
    assert create_res.status_code == 201
    assert create_res.headers["ETag"] == 'W/"1"'
    new_pat = create_res.json()
    new_id = new_pat["id"]

    # Update with matching If-Match: W/"1" -> 200 + ETag W/"2"
    upd_res = await client.put(
        f"/api/v1/fhir/Patient/{new_id}",
        headers={**admin_headers, "If-Match": 'W/"1"'},
        json={
            "resourceType": "Patient",
            "id": new_id,
            "name": [{"family": "Kulkarni", "given": ["Ananya", "R"]}],
            "gender": "female",
            "birthDate": "1991-04-20",
        },
    )
    assert upd_res.status_code == 200
    assert upd_res.headers["ETag"] == 'W/"2"'

    # Stale If-Match: W/"1" -> 412 Precondition Failed OperationOutcome
    stale_res = await client.put(
        f"/api/v1/fhir/Patient/{new_id}",
        headers={**admin_headers, "If-Match": 'W/"1"'},
        json={
            "resourceType": "Patient",
            "id": new_id,
            "name": [{"family": "Stale"}],
            "gender": "female",
            "birthDate": "1991-04-20",
        },
    )
    assert stale_res.status_code == 412
    assert stale_res.json()["resourceType"] == "OperationOutcome"

    # _history Bundle contains versions 2 and 1
    hist_res = await client.get(f"/api/v1/fhir/Patient/{new_id}/_history", headers=admin_headers)
    assert hist_res.status_code == 200
    hist = hist_res.json()
    assert hist["type"] == "history"
    assert hist["total"] == 2


@pytest.mark.asyncio
async def test_fhir_bundle_transaction_rollback_and_batch_partial_results(seeded_interop_context, client):
    ctx = seeded_interop_context
    db = ctx["db"]
    admin_headers = make_auth_headers(ctx["admin_a"].id)

    before_cnt = (
        await db.execute(select(func.count(Patient.id)).where(Patient.organization_id == ctx["org_a"].id))
    ).scalar()

    # Transaction Bundle with valid Patient + invalid Condition (missing subject) must roll back atomically
    tx_res = await client.post(
        "/api/v1/fhir/Bundle",
        headers=admin_headers,
        json={
            "resourceType": "Bundle",
            "type": "transaction",
            "entry": [
                {
                    "fullUrl": "urn:uuid:tx-pat-1",
                    "request": {"method": "POST", "url": "Patient"},
                    "resource": {
                        "resourceType": "Patient",
                        "name": [{"family": "Rollback", "given": ["Zero"]}],
                        "gender": "male",
                        "birthDate": "1988-02-10",
                    },
                },
                {
                    "request": {"method": "POST", "url": "Condition"},
                    "resource": {
                        "resourceType": "Condition",
                        "code": {"text": "Missing subject must abort tx"},
                    },
                },
            ],
        },
    )
    assert tx_res.status_code in {400, 422}
    assert tx_res.json()["resourceType"] == "OperationOutcome"

    after_tx_cnt = (
        await db.execute(select(func.count(Patient.id)).where(Patient.organization_id == ctx["org_a"].id))
    ).scalar()
    assert after_tx_cnt == before_cnt

    # Batch Bundle succeeds on valid entry and returns OperationOutcome on invalid entry
    batch_res = await client.post(
        "/api/v1/fhir/Bundle",
        headers=admin_headers,
        json={
            "resourceType": "Bundle",
            "type": "batch",
            "entry": [
                {
                    "request": {"method": "POST", "url": "Patient"},
                    "resource": {
                        "resourceType": "Patient",
                        "name": [{"family": "Batch", "given": ["Good"]}],
                        "gender": "female",
                        "birthDate": "1990-07-07",
                    },
                },
                {
                    "request": {"method": "POST", "url": "Condition"},
                    "resource": {"resourceType": "Condition", "code": {"text": "Invalid no subject"}},
                },
            ],
        },
    )
    assert batch_res.status_code == 200
    b_body = batch_res.json()
    assert b_body["type"] == "batch-response"
    assert b_body["entry"][0]["response"]["status"].startswith("201")
    assert b_body["entry"][1]["resource"]["resourceType"] == "OperationOutcome"


@pytest.mark.asyncio
async def test_consent_caregiver_and_cross_tenant_operation_outcome(seeded_interop_context, client, monkeypatch):
    ctx = seeded_interop_context
    db = ctx["db"]

    # 1. Cross-tenant doctor B reading or searching Tenant A patient -> 403/404 OperationOutcome
    doc_b_headers = make_auth_headers(ctx["doc_b"].id)
    ct_search = await client.get(
        f"/api/v1/fhir/Encounter?patient=Patient/{ctx['pat_a'].id}",
        headers=doc_b_headers,
    )
    assert ct_search.status_code == 403
    assert ct_search.json()["resourceType"] == "OperationOutcome"

    ct_read = await client.get(f"/api/v1/fhir/Patient/{ctx['pat_a'].id}", headers=doc_b_headers)
    assert ct_read.status_code in {403, 404}
    assert ct_read.json()["resourceType"] == "OperationOutcome"

    # 2. CAREGIVER can read delegated CarePlan, but cannot read Consent (allow_caregiver=False)
    cg_headers = make_auth_headers(ctx["cg_user_a"].id)
    cg_cp = await client.get(f"/api/v1/fhir/CarePlan/{ctx['instr_a'].id}", headers=cg_headers)
    assert cg_cp.status_code == 200
    cg_cons = await client.get(f"/api/v1/fhir/Consent/{ctx['consent_a'].id}", headers=cg_headers)
    assert cg_cons.status_code == 403
    assert cg_cons.json()["resourceType"] == "OperationOutcome"

    # 3. PATIENT can read own Patient resource
    pat_headers = make_auth_headers(ctx["pat_user_a"].id)
    pat_own = await client.get(f"/api/v1/fhir/Patient/{ctx['pat_a'].id}", headers=pat_headers)
    assert pat_own.status_code == 200

    # 4. Revoke DATA_SHARING_PASSPORT -> external SMART OIDC client is blocked with 403 OperationOutcome
    rev = PatientConsentRecord(
        id="cons-p6e-rev",
        organization_id=ctx["org_a"].id,
        patient_id=ctx["pat_a"].id,
        consent_type="DATA_SHARING_PASSPORT",
        granted=False,
        granted_at=datetime.now(timezone.utc),
        revoked_at=datetime.now(timezone.utc),
        effective_seq=2,
        event_action="REVOKE",
        created_by_user_id=ctx["pat_user_a"].id,
    )
    db.add(rev)
    await db.commit()

    priv, pub_jwk = _make_rsa_jwk("kid-consent-1")
    issuer = "https://smart.medivora.example"
    audience = "medivora-fhir-api"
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
    smart_tok = jwt.encode(
        {
            "iss": issuer,
            "aud": audience,
            "sub": "smart-sub-doc-a",
            "organization_id": ctx["org_a"].id,
            "scope": "user/Patient.read user/Consent.read",
            "iat": now,
            "exp": now + 300,
        },
        priv,
        algorithm="RS256",
        headers={"kid": "kid-consent-1"},
    )
    revoked_read = await client.get(
        f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
        headers={"Authorization": f"Bearer {smart_tok}"},
    )
    assert revoked_read.status_code == 403
    assert revoked_read.json()["resourceType"] == "OperationOutcome"
    assert "DATA_SHARING_PASSPORT" in revoked_read.json()["issue"][0]["diagnostics"]
