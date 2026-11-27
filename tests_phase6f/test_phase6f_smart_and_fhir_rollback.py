"""
Phase 6F Security & Transactional Coverage Hardening:
- SMART on FHIR v1/v2 authorization (`app/interoperability/auth/smart.py`)
- FHIR R4 Bundle atomic transaction rollback, batch partial errors, If-Match ETag
  optimistic locking, history, search filters, and consent enforcement (`app/interoperability/fhir/bundle_service.py`)
"""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm
from sqlalchemy import func
from sqlalchemy.future import select

from app.core.config import settings
from app.core.security import create_access_token
from app.interoperability.auth.smart import (
    _parse_scope_claims,
    _scope_grants,
    has_smart_scope,
    require_smart_scope,
)
from app.models.all_models import (
    Encounter,
    Patient,
    PatientConsentRecord,
    RevokedToken,
)
from app.models.interoperability_models import (
    FhirResourceVersion,
    InteroperabilityMessageEvent,
)
from tests_phase6f.conftest import make_auth_headers


def _make_rsa_jwk(kid: str):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = json.loads(RSAAlgorithm.to_jwk(private_key.public_key()))
    public_jwk["kid"] = kid
    public_jwk["use"] = "sig"
    public_jwk["alg"] = "RS256"
    return private_key, public_jwk


def test_smart_scope_claim_parsing_and_v2_cruds_matching():
    claims = {
        "scope": "user/Patient.read patient/Observation.rs user/Patient.read",
        "scp": ["user/Condition.cud", "system/Bundle.write"],
    }
    parsed = _parse_scope_claims(claims)
    assert parsed == (
        "user/Patient.read",
        "patient/Observation.rs",
        "user/Condition.cud",
        "system/Bundle.write",
    )
    assert _parse_scope_claims({"scope": ["user/Encounter.read"], "scp": "user/Encounter.read user/Allergy.r"}) == (
        "user/Encounter.read",
        "user/Allergy.r",
    )

    assert _scope_grants("user/*.read", "Patient", "read") is True
    assert _scope_grants("user/*.read", "Patient", "write") is False
    assert _scope_grants("system/Patient.*", "Patient", "write") is True
    assert _scope_grants("patient/Observation.rs", "Observation", "read") is True
    assert _scope_grants("patient/Observation.rs", "Observation", "write") is False
    assert _scope_grants("user/Condition.cud", "Condition", "write") is True
    assert _scope_grants("user/Condition.cud", "Condition", "read") is False
    assert _scope_grants("invalid_scope", "Patient", "read") is False
    assert _scope_grants("badctx/Patient.read", "Patient", "read") is False
    assert _scope_grants("user/Patient.unknown", "Patient", "read") is False
    assert has_smart_scope(parsed, "Condition", "write") is True

    with pytest.raises(ValueError, match="Unsupported SMART action"):
        require_smart_scope("Patient", "delete")


@pytest.mark.asyncio
async def test_smart_internal_jwt_revocations_inactive_and_explicit_scope_restrictions(
    seeded_phase6f_context,
    client,
):
    ctx = seeded_phase6f_context
    db = ctx["db"]

    # 1. Malformed bearer token header -> 401
    bad_hdr = await client.get(
        f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
        headers={"Authorization": "Bearer not.a.jwt"},
    )
    assert bad_hdr.status_code == 401

    # 2. Invalid signature / missing claims -> 401
    bad_sig = jwt.encode(
        {"sub": ctx["doc_a"].id, "type": "access", "jti": "j1"},
        "wrong-secret-key-not-matching-server-key",
        algorithm="HS256",
    )
    assert (
        await client.get(
            f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
            headers={"Authorization": f"Bearer {bad_sig}"},
        )
    ).status_code == 401

    # Refresh token passed as access token -> 401
    wrong_type_hdrs = make_auth_headers(ctx["doc_a"].id, extra_claims={"type": "refresh"})
    assert (
        await client.get(
            f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
            headers=wrong_type_hdrs,
        )
    ).status_code == 401

    # 3. Revoked token -> 401
    rev_tok, rev_jti = create_access_token(subject=ctx["doc_a"].id)
    db.add(
        RevokedToken(
            jti=rev_jti,
            user_id=ctx["doc_a"].id,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
    )
    await db.commit()
    rev_resp = await client.get(
        f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
        headers={"Authorization": f"Bearer {rev_tok}"},
    )
    assert rev_resp.status_code == 401
    assert "revoked" in rev_resp.json()["detail"].lower()

    # 4. Missing user -> 401; Inactive user -> 400
    assert (
        await client.get(
            f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
            headers=make_auth_headers("non-existent-user-id"),
        )
    ).status_code == 401

    inactive_resp = await client.get(
        f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
        headers=make_auth_headers(ctx["inactive_doc"].id),
    )
    assert inactive_resp.status_code == 400

    # 5. Global session revocation -> 401
    pre_hdrs = make_auth_headers(
        ctx["doc_a"].id,
        extra_claims={"issued_at_ts": time.time() - 120.0},
    )
    ctx["doc_a"].session_revoked_after = datetime.now(timezone.utc) - timedelta(seconds=30)
    await db.commit()
    sess_rev_resp = await client.get(
        f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
        headers=pre_hdrs,
    )
    assert sess_rev_resp.status_code == 401

    # Restore doc_a session_revoked_after and test explicit scope narrowing on internal JWT
    ctx["doc_a"].session_revoked_after = None
    await db.commit()
    narrow_hdrs = make_auth_headers(ctx["doc_a"].id, extra_claims={"scope": "user/Patient.read"})
    assert (
        await client.get(f"/api/v1/fhir/Patient/{ctx['pat_a'].id}", headers=narrow_hdrs)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/fhir/Encounter/{ctx['enc_a'].id}", headers=narrow_hdrs)
    ).status_code == 403


@pytest.mark.asyncio
async def test_smart_external_oidc_fail_closed_edge_paths_and_passport_consent(
    seeded_phase6f_context,
    client,
    monkeypatch,
):
    ctx = seeded_phase6f_context
    db = ctx["db"]
    priv, pub_jwk = _make_rsa_jwk("kid-p6f-1")
    issuer = "https://smart-p6f.hospital.example"
    audience = "medivora-p6f-fhir"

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

    def _sign(claims: dict) -> dict[str, str]:
        tok = jwt.encode(claims, priv, algorithm="RS256", headers={"kid": "kid-p6f-1"})
        return {"Authorization": f"Bearer {tok}"}

    # 1. SMART_ENABLED=False -> 403
    monkeypatch.setattr(settings, "SMART_ENABLED", False)
    disabled_res = await client.get(
        f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
        headers=_sign(
            {
                "iss": issuer,
                "aud": audience,
                "sub": "smart-sub-p6f-doc-a",
                "organization_id": ctx["org_a"].id,
                "scope": "user/*.read",
                "iat": now,
                "exp": now + 300,
            }
        ),
    )
    assert disabled_res.status_code == 403
    monkeypatch.setattr(settings, "SMART_ENABLED", True)

    # 2. Invalid audience / issuer -> 401
    bad_aud = await client.get(
        f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
        headers=_sign(
            {
                "iss": issuer,
                "aud": "wrong-audience",
                "sub": "smart-sub-p6f-doc-a",
                "organization_id": ctx["org_a"].id,
                "scope": "user/*.read",
                "iat": now,
                "exp": now + 300,
            }
        ),
    )
    assert bad_aud.status_code == 401

    # 3. Missing organization_id -> 403
    assert (
        await client.get(
            f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
            headers=_sign(
                {
                    "iss": issuer,
                    "aud": audience,
                    "sub": "smart-sub-p6f-doc-a",
                    "scope": "user/*.read",
                    "iat": now,
                    "exp": now + 300,
                }
            ),
        )
    ).status_code == 403

    # 4. Unknown organization_id -> 403
    assert (
        await client.get(
            f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
            headers=_sign(
                {
                    "iss": issuer,
                    "aud": audience,
                    "sub": "smart-sub-p6f-doc-a",
                    "organization_id": "org-does-not-exist",
                    "scope": "user/*.read",
                    "iat": now,
                    "exp": now + 300,
                }
            ),
        )
    ).status_code == 403

    # 5. Inactive mapped OIDC user -> 403; unknown sub -> 403
    assert (
        await client.get(
            f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
            headers=_sign(
                {
                    "iss": issuer,
                    "aud": audience,
                    "sub": "smart-sub-p6f-inactive",
                    "organization_id": ctx["org_a"].id,
                    "scope": "user/*.read",
                    "iat": now,
                    "exp": now + 300,
                }
            ),
        )
    ).status_code == 403
    assert (
        await client.get(
            f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
            headers=_sign(
                {
                    "iss": issuer,
                    "aud": audience,
                    "sub": "completely-unknown-sub",
                    "organization_id": ctx["org_a"].id,
                    "scope": "user/*.read",
                    "iat": now,
                    "exp": now + 300,
                }
            ),
        )
    ).status_code == 403

    # 6. Email fallback resolution + missing scope claim -> 403
    assert (
        await client.get(
            f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
            headers=_sign(
                {
                    "iss": issuer,
                    "aud": audience,
                    "sub": "unmapped-sub",
                    "email": ctx["doc_a"].email,
                    "organization_id": ctx["org_a"].id,
                    "iat": now,
                    "exp": now + 300,
                }
            ),
        )
    ).status_code == 403

    # 7. User.id fallback + patient launch context scoping
    launch_hdrs = _sign(
        {
            "iss": issuer,
            "aud": audience,
            "sub": ctx["doc_a"].id,
            "organization_id": ctx["org_a"].id,
            "patient": ctx["pat_a"].id,
            "scope": "patient/*.read user/*.read",
            "iat": now,
            "exp": now + 300,
        }
    )
    assert (
        await client.get(f"/api/v1/fhir/Patient/{ctx['pat_a'].id}", headers=launch_hdrs)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/fhir/Patient/{ctx['pat_a2'].id}", headers=launch_hdrs)
    ).status_code == 403

    # 8. Revoking DATA_SHARING_PASSPORT blocks SMART_OIDC clinical reads, while Consent stays readable
    db.add(
        PatientConsentRecord(
            id=str(uuid.uuid4()),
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
    )
    await db.commit()

    denied_pat = await client.get(f"/api/v1/fhir/Patient/{ctx['pat_a'].id}", headers=launch_hdrs)
    assert denied_pat.status_code == 403
    assert "DATA_SHARING_PASSPORT" in denied_pat.json()["issue"][0]["diagnostics"]

    consent_ok = await client.get(f"/api/v1/fhir/Consent/{ctx['consent_a'].id}", headers=launch_hdrs)
    assert consent_ok.status_code == 200


@pytest.mark.asyncio
async def test_fhir_transaction_bundle_atomic_rollback_and_batch_partial_outcomes(
    seeded_phase6f_context,
    client,
):
    ctx = seeded_phase6f_context
    db = ctx["db"]
    doc_hdrs = make_auth_headers(ctx["doc_a"].id)
    pat_a_id = ctx["pat_a"].id

    before_patients = (await db.execute(select(func.count(Patient.id)))).scalar_one()
    before_encounters = (await db.execute(select(func.count(Encounter.id)))).scalar_one()
    before_versions = (await db.execute(select(func.count(FhirResourceVersion.id)))).scalar_one()
    before_events = (await db.execute(select(func.count(InteroperabilityMessageEvent.id)))).scalar_one()

    # Transaction Bundle: entry 1 creates Patient, entry 2 creates Encounter via urn:uuid,
    # entry 3 fails on stale If-Match precondition -> entire transaction MUST roll back!
    tx_payload = {
        "resourceType": "Bundle",
        "type": "transaction",
        "entry": [
            {
                "fullUrl": "urn:uuid:new-pat-tx-1",
                "request": {"method": "POST", "url": "Patient"},
                "resource": {
                    "resourceType": "Patient",
                    "identifier": [{"system": "urn:medivora:mrn", "value": "MRN-ROLLBACK-TX-1"}],
                    "name": [{"family": "Rollback", "given": ["ShouldNotExist"]}],
                    "gender": "female",
                    "birthDate": "1991-07-07",
                },
            },
            {
                "fullUrl": "urn:uuid:new-enc-tx-1",
                "request": {"method": "POST", "url": "Encounter"},
                "resource": {
                    "resourceType": "Encounter",
                    "status": "in-progress",
                    "class": {"code": "AMB"},
                    "subject": {"reference": "urn:uuid:new-pat-tx-1"},
                },
            },
            {
                "request": {"method": "PUT", "url": f"Patient/{ctx['pat_a'].id}", "ifMatch": 'W/"999"'},
                "resource": {
                    "resourceType": "Patient",
                    "id": ctx["pat_a"].id,
                    "name": [{"family": "ShouldNotUpdate", "given": ["Asha"]}],
                },
            },
        ],
    }
    tx_resp = await client.post("/api/v1/fhir/Bundle", headers=doc_hdrs, json=tx_payload)
    assert tx_resp.status_code == 412
    assert tx_resp.json()["resourceType"] == "OperationOutcome"

    db.expire_all()
    assert (await db.execute(select(func.count(Patient.id)))).scalar_one() == before_patients
    assert (await db.execute(select(func.count(Encounter.id)))).scalar_one() == before_encounters
    assert (await db.execute(select(func.count(FhirResourceVersion.id)))).scalar_one() == before_versions
    assert (await db.execute(select(func.count(InteroperabilityMessageEvent.id)))).scalar_one() == before_events
    assert (
        await db.execute(select(Patient).where(Patient.mrn == "MRN-ROLLBACK-TX-1"))
    ).scalars().first() is None

    # Batch Bundle: partial failures produce per-entry OperationOutcome while valid entries commit
    batch_payload = {
        "resourceType": "Bundle",
        "type": "batch",
        "identifier": {"value": "batch-p6f-001"},
        "entry": [
            {
                "request": {"method": "POST", "url": "Patient"},
                "resource": {
                    "resourceType": "Patient",
                    "identifier": [{"system": "urn:medivora:mrn", "value": "MRN-BATCH-OK-1"}],
                    "name": [{"family": "Batch", "given": ["Committed"]}],
                    "gender": "male",
                    "birthDate": "1986-03-10",
                },
            },
            {"request": {"method": "GET", "url": "Patient/non-existent-id"}},
            {"request": {"method": "DELETE", "url": f"Patient/{pat_a_id}"}},
            {"request": {"method": "", "url": ""}},
            {"request": {"method": "PUT", "url": "Patient"}, "resource": {"resourceType": "Patient"}},
            {"request": {"method": "GET", "url": f"Encounter?patient=Patient/{pat_a_id}"}},
        ],
    }
    batch_resp = await client.post("/api/v1/fhir", headers=doc_hdrs, json=batch_payload)
    assert batch_resp.status_code == 200
    body = batch_resp.json()
    assert body["type"] == "batch-response"
    statuses = [entry["response"]["status"] for entry in body["entry"]]
    assert statuses == ["201 Created", "404", "405", "400", "400", "200 OK"]
    assert body["entry"][1]["resource"]["resourceType"] == "OperationOutcome"
    assert (
        await db.execute(select(Patient).where(Patient.mrn == "MRN-BATCH-OK-1"))
    ).scalars().first() is not None


@pytest.mark.asyncio
async def test_fhir_put_if_match_history_search_and_role_boundaries(
    seeded_phase6f_context,
    client,
):
    ctx = seeded_phase6f_context
    doc_hdrs = make_auth_headers(ctx["doc_a"].id)
    cg_hdrs = make_auth_headers(ctx["cg_user_a"].id)
    reg_hdrs = make_auth_headers(ctx["registrar_a"].id)

    # 1. PUT Patient with matching If-Match W/"1" -> 200 & ETag W/"2"
    put_ok = await client.put(
        f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
        headers={**doc_hdrs, "If-Match": 'W/"1"'},
        json={
            "resourceType": "Patient",
            "id": ctx["pat_a"].id,
            "name": [{"family": "Verma-Updated", "given": ["Asha"]}],
            "telecom": [
                {"system": "phone", "value": "+91-9000000001"},
                {"system": "email", "value": "asha.updated@example.com"},
            ],
        },
    )
    assert put_ok.status_code == 200
    assert put_ok.headers["etag"] == 'W/"2"'

    # Stale If-Match W/"1" -> 412; malformed If-Match -> 400; ID mismatch -> 400
    assert (
        await client.put(
            f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
            headers={**doc_hdrs, "If-Match": 'W/"1"'},
            json={"resourceType": "Patient", "id": ctx["pat_a"].id, "gender": "female"},
        )
    ).status_code == 412
    assert (
        await client.put(
            f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
            headers={**doc_hdrs, "If-Match": 'W/"bad"'},
            json={"resourceType": "Patient", "id": ctx["pat_a"].id},
        )
    ).status_code == 400
    assert (
        await client.put(
            f"/api/v1/fhir/Patient/{ctx['pat_a'].id}",
            headers=doc_hdrs,
            json={"resourceType": "Patient", "id": "different-id"},
        )
    ).status_code == 400

    # PUT Encounter update + _history verification
    enc_put = await client.put(
        f"/api/v1/fhir/Encounter/{ctx['enc_a'].id}",
        headers={**doc_hdrs, "If-Match": 'W/"1"'},
        json={
            "resourceType": "Encounter",
            "id": ctx["enc_a"].id,
            "status": "finished",
            "period": {"end": datetime.now(timezone.utc).isoformat()},
            "reasonCode": [{"text": "Resolved after observation"}],
        },
    )
    assert enc_put.status_code == 200
    assert enc_put.headers["etag"] == 'W/"2"'

    hist_pat = await client.get(f"/api/v1/fhir/Patient/{ctx['pat_a'].id}/_history", headers=doc_hdrs)
    assert hist_pat.status_code == 200
    assert hist_pat.json()["type"] == "history"
    assert hist_pat.json()["total"] >= 1

    hist_vit = await client.get(f"/api/v1/fhir/Observation/vital-{ctx['vital_a'].id}/_history", headers=doc_hdrs)
    assert hist_vit.status_code == 200
    assert hist_vit.json()["total"] == 1

    # 2. Search filters, _count validation, CAREGIVER & REGISTRAR RBAC boundaries
    assert (await client.get("/api/v1/fhir/Patient?_count=0", headers=doc_hdrs)).status_code == 400
    assert (await client.get("/api/v1/fhir/UnsupportedType", headers=doc_hdrs)).status_code == 404

    pat_search = await client.get("/api/v1/fhir/Patient?identifier=MRN-P6F-101&name=Asha", headers=doc_hdrs)
    assert pat_search.status_code == 200
    assert pat_search.json()["total"] == 1

    enc_search = await client.get("/api/v1/fhir/Encounter?status=finished", headers=doc_hdrs)
    assert enc_search.status_code == 200
    assert enc_search.json()["total"] >= 1

    lab_search = await client.get("/api/v1/fhir/Observation?category=laboratory", headers=doc_hdrs)
    assert lab_search.status_code == 200
    assert any(e["resource"]["id"].startswith("lab-") for e in lab_search.json()["entry"])

    appt_search = await client.get("/api/v1/fhir/Appointment?status=booked", headers=doc_hdrs)
    assert appt_search.status_code == 200 and appt_search.json()["total"] >= 1

    # Caregiver sees delegated pat_a in search, denied Consent & AuditEvent & Provenance audit-*
    cg_pat_search = await client.get("/api/v1/fhir/Patient", headers=cg_hdrs)
    assert cg_pat_search.status_code == 200
    assert [e["resource"]["id"] for e in cg_pat_search.json()["entry"]] == [ctx["pat_a"].id]
    assert (await client.get(f"/api/v1/fhir/Consent/{ctx['consent_a'].id}", headers=cg_hdrs)).status_code == 403
    assert (await client.get("/api/v1/fhir/AuditEvent", headers=cg_hdrs)).status_code == 403
    assert (await client.get(f"/api/v1/fhir/AuditEvent/{ctx['audit_a'].id}", headers=cg_hdrs)).status_code == 403
    assert (await client.get(f"/api/v1/fhir/Provenance/audit-{ctx['audit_a'].id}", headers=cg_hdrs)).status_code == 403

    # Clinical staff can read AuditLog Provenance; ADMIN can read AuditEvent (DOCTOR lacks AuditEvent scope)
    admin_hdrs = make_auth_headers(ctx["admin_a"].id)
    assert (await client.get(f"/api/v1/fhir/AuditEvent/{ctx['audit_a'].id}", headers=doc_hdrs)).status_code == 403
    assert (await client.get(f"/api/v1/fhir/AuditEvent/{ctx['audit_a'].id}", headers=admin_hdrs)).status_code == 200
    assert (await client.get("/api/v1/fhir/AuditEvent/9999999", headers=admin_hdrs)).status_code == 404
    assert (await client.get(f"/api/v1/fhir/Provenance/audit-{ctx['audit_a'].id}", headers=doc_hdrs)).status_code == 200

    # Non-clinical REGISTRAR denied Patient search via internal JWT (no patient/clinical scopes)
    assert (await client.get("/api/v1/fhir/Patient", headers=reg_hdrs)).status_code == 403

    # Unsupported POST resourceType (Practitioner): DOCTOR lacks Practitioner.write (403); ADMIN hits 422 OperationOutcome
    assert (
        await client.post("/api/v1/fhir/Practitioner", headers=doc_hdrs, json={"resourceType": "Practitioner"})
    ).status_code == 403
    assert (
        await client.post("/api/v1/fhir/Practitioner", headers=admin_hdrs, json={"resourceType": "Practitioner"})
    ).status_code == 422


@pytest.mark.asyncio
async def test_fhir_all_resource_reads_searches_and_post_validation_branches(
    seeded_phase6f_context,
    client,
):
    ctx = seeded_phase6f_context
    admin_hdrs = make_auth_headers(ctx["admin_a"].id)
    doc_hdrs = make_auth_headers(ctx["doc_a"].id)
    pat_hdrs = make_auth_headers(ctx["pat_user_a"].id)
    pat_a_id = ctx["pat_a"].id

    # 1. Read every supported resource type (hit + 404 miss)
    read_hits = [
        f"/api/v1/fhir/Practitioner/{ctx['doc_a'].id}",
        f"/api/v1/fhir/Organization/{ctx['org_a'].id}",
        f"/api/v1/fhir/Observation/lab-{ctx['lr_a'].id}",
        f"/api/v1/fhir/Observation/vital-{ctx['vital_a'].id}",
        f"/api/v1/fhir/Condition/{ctx['cond_a'].id}",
        f"/api/v1/fhir/DiagnosticReport/{ctx['lo_a'].id}",
        f"/api/v1/fhir/MedicationRequest/{ctx['rx_a'].id}",
        f"/api/v1/fhir/AllergyIntolerance/{ctx['alg_a'].id}",
        f"/api/v1/fhir/Appointment/{ctx['appt_a'].id}",
        f"/api/v1/fhir/Procedure/{ctx['surg_a'].id}",
        f"/api/v1/fhir/CarePlan/{ctx['instr_a'].id}",
        f"/api/v1/fhir/Consent/{ctx['consent_a'].id}",
        f"/api/v1/fhir/Provenance/ev-{ctx['ev_a'].id}",
    ]
    for path in read_hits:
        resp = await client.get(path, headers=doc_hdrs)
        assert resp.status_code == 200, f"{path}: {resp.text}"

    read_misses = [
        "/api/v1/fhir/Practitioner/missing",
        "/api/v1/fhir/Organization/wrong-org-id",
        "/api/v1/fhir/Encounter/missing",
        "/api/v1/fhir/Observation/lab-missing",
        "/api/v1/fhir/Observation/vital-missing",
        "/api/v1/fhir/Condition/missing",
        "/api/v1/fhir/DiagnosticReport/missing",
        "/api/v1/fhir/MedicationRequest/missing",
        "/api/v1/fhir/AllergyIntolerance/missing",
        "/api/v1/fhir/Appointment/missing",
        "/api/v1/fhir/Procedure/missing",
        "/api/v1/fhir/CarePlan/missing",
        "/api/v1/fhir/Consent/missing",
        "/api/v1/fhir/Provenance/ev-missing",
        "/api/v1/fhir/Provenance/not-an-int",
        "/api/v1/fhir/Provenance/9999999",
    ]
    for path in read_misses:
        assert (await client.get(path, headers=doc_hdrs)).status_code == 404, path
    assert (await client.get("/api/v1/fhir/AuditEvent/not-an-int", headers=admin_hdrs)).status_code == 404

    # 2. Search across remaining resource types + patient-scoped search
    assert (await client.get("/api/v1/fhir/AuditEvent", headers=admin_hdrs)).status_code == 200
    for path in (
        "/api/v1/fhir/Practitioner?name=Alpha",
        "/api/v1/fhir/Organization",
        "/api/v1/fhir/Condition",
        "/api/v1/fhir/DiagnosticReport",
        "/api/v1/fhir/MedicationRequest",
        "/api/v1/fhir/AllergyIntolerance",
        "/api/v1/fhir/Procedure",
        "/api/v1/fhir/CarePlan",
        "/api/v1/fhir/Consent",
        "/api/v1/fhir/Provenance",
        "/api/v1/fhir/Observation",
    ):
        s_resp = await client.get(path, headers=doc_hdrs)
        assert s_resp.status_code == 200, f"{path}: {s_resp.text}"
        assert s_resp.json()["type"] == "searchset"

    pat_self_search = await client.get("/api/v1/fhir/Condition", headers=pat_hdrs)
    assert pat_self_search.status_code == 200 and pat_self_search.json()["total"] >= 1

    # 3. Direct POST creations + validation/error branches
    assert (
        await client.post(
            "/api/v1/fhir/Patient",
            headers=doc_hdrs,
            json={"resourceType": "Patient", "name": [{"family": "NoDob", "given": ["A"]}]},
        )
    ).status_code == 422

    assert (
        await client.post(
            "/api/v1/fhir/Encounter",
            headers=doc_hdrs,
            json={
                "resourceType": "Encounter",
                "subject": {"reference": f"Patient/{pat_a_id}"},
                "participant": [{"individual": {"reference": "Practitioner/missing-doc"}}],
            },
        )
    ).status_code == 404

    assert (
        await client.post(
            "/api/v1/fhir/Observation",
            headers=doc_hdrs,
            json={
                "resourceType": "Observation",
                "subject": {"reference": f"Patient/{pat_a_id}"},
                "encounter": {"reference": "Encounter/missing-enc"},
                "code": {"text": "Heart Rate"},
                "valueQuantity": {"value": 80},
            },
        )
    ).status_code == 404

    # All text-heuristic vitals via Observation POST
    for text_label, val in (
        ("Systolic Blood Pressure", 122),
        ("Diastolic Blood Pressure", 78),
        ("Respiratory Rate", 16),
        ("Body Temperature", 36.7),
        ("Oxygen Saturation", 98),
        ("Blood Glucose", 95),
        ("Body Mass Index", 24.5),
    ):
        obs_ok = await client.post(
            "/api/v1/fhir/Observation",
            headers=doc_hdrs,
            json={
                "resourceType": "Observation",
                "status": "final",
                "subject": {"reference": f"Patient/{pat_a_id}"},
                "code": {"text": text_label},
                "valueQuantity": {"value": val},
            },
        )
        assert obs_ok.status_code == 201, text_label

    assert (
        await client.post(
            "/api/v1/fhir/Condition",
            headers=doc_hdrs,
            json={"resourceType": "Condition", "subject": {"reference": f"Patient/{pat_a_id}"}},
        )
    ).status_code == 422
    assert (
        await client.post(
            "/api/v1/fhir/AllergyIntolerance",
            headers=doc_hdrs,
            json={"resourceType": "AllergyIntolerance", "patient": {"reference": f"Patient/{pat_a_id}"}},
        )
    ).status_code == 422
    assert (
        await client.post(
            "/api/v1/fhir/Appointment",
            headers=doc_hdrs,
            json={
                "resourceType": "Appointment",
                "participant": [{"actor": {"reference": f"Patient/{pat_a_id}"}}],
            },
        )
    ).status_code == 422

    # Appointment POST without Practitioner actor resolves default active Practitioner
    appt_ok = await client.post(
        "/api/v1/fhir/Appointment",
        headers=doc_hdrs,
        json={
            "resourceType": "Appointment",
            "status": "booked",
            "start": "2026-12-05T10:00:00Z",
            "participant": [{"actor": {"reference": f"Patient/{pat_a_id}"}}],
        },
    )
    assert appt_ok.status_code == 201

    # Consent POST deny & PUT unsupported / Bundle invalid structure checks
    cons_deny = await client.post(
        "/api/v1/fhir/Consent",
        headers=pat_hdrs,
        json={
            "resourceType": "Consent",
            "status": "inactive",
            "patient": {"reference": f"Patient/{pat_a_id}"},
            "category": [{"coding": [{"code": "DATA_SHARING_PASSPORT"}]}],
            "provision": {"type": "deny"},
        },
    )
    assert cons_deny.status_code == 201
    assert (
        await client.put(
            f"/api/v1/fhir/Condition/{ctx['cond_a'].id}",
            headers=doc_hdrs,
            json={"resourceType": "Condition"},
        )
    ).status_code == 422
    assert (
        await client.post(
            "/api/v1/fhir/Bundle",
            headers=doc_hdrs,
            json={"resourceType": "Bundle", "type": "document", "entry": []},
        )
    ).status_code == 422
    assert (
        await client.post(
            "/api/v1/fhir/Bundle",
            headers=doc_hdrs,
            json={
                "resourceType": "Bundle",
                "type": "transaction",
                "entry": [
                    {
                        "request": {"method": "PUT", "url": f"Patient/{pat_a_id}"},
                        "resource": {"resourceType": "Patient", "id": pat_a_id, "gender": "female"},
                    }
                ],
            },
        )
    ).status_code == 200

