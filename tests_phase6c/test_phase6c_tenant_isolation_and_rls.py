"""
Phase 6C Task 6C.6 Verification:
Application-Wide Multi-Tenant Isolation (Hospital A vs Hospital B Negative Access Tests)
+ Live PostgreSQL Row-Level Security (RLS) Policy Enforcement Test.
"""
from __future__ import annotations

import os
import uuid
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


@pytest.mark.asyncio
async def test_cross_tenant_isolation_all_clinical_and_operational_endpoints(phase6c_env):
    client = phase6c_env["client"]
    org_a_id = phase6c_env["org_a_id"]
    pat_a_id = phase6c_env["pat_a_id"]
    enc_a_id = phase6c_env["enc_a_id"]
    lab_a_id = phase6c_env["lab_a_id"]
    inst_a_id = phase6c_env["inst_a_id"]
    est_a_id = phase6c_env["est_a_id"]

    # Log in as Hospital B Doctor & Hospital B Admin
    dr_b_tok = (
        await client.post("/api/v1/auth/login", json={"email": "dr.beta@hospital-b.example.com", "password": "SecurePass@2026!"})
    ).json()["access_token"]
    admin_b_tok = (
        await client.post("/api/v1/auth/login", json={"email": "admin.beta@hospital-b.example.com", "password": "SecurePass@2026!"})
    ).json()["access_token"]

    # Attempt header spoofing targeting Hospital A alongside Hospital B bearer token
    spoof_dr_b_headers = {
        "Authorization": f"Bearer {dr_b_tok}",
        "X-Organization-Id": org_a_id,
        "X-Tenant-Id": org_a_id,
    }
    admin_b_headers = {
        "Authorization": f"Bearer {admin_b_tok}",
        "X-Organization-Id": org_a_id,
    }

    # 1. Cross-tenant search must return 0 Hospital A patients
    pat_list = await client.get("/api/v1/patients?search=AlphaSecret", headers=spoof_dr_b_headers)
    assert pat_list.status_code == 200
    assert len(pat_list.json()["items"]) == 0

    # 2. Cross-tenant direct patient chart / vitals / encounters read -> 403
    assert (await client.get(f"/api/v1/patients/{pat_a_id}/chart", headers=spoof_dr_b_headers)).status_code == 403
    assert (await client.get(f"/api/v1/vitals/patient/{pat_a_id}", headers=spoof_dr_b_headers)).status_code == 403
    assert (await client.get(f"/api/v1/encounters/{enc_a_id}", headers=spoof_dr_b_headers)).status_code == 403
    assert (await client.get(f"/api/v1/encounters/patient/{pat_a_id}", headers=spoof_dr_b_headers)).status_code == 403

    # 3. Cross-tenant encounter write & diagnosis mutation -> 403
    assert (
        await client.post(
            "/api/v1/encounters",
            headers=spoof_dr_b_headers,
            json={"patient_id": pat_a_id, "encounter_type": "OUTPATIENT", "chief_complaint": "Cross-tenant intrusion"},
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/encounters/{enc_a_id}/diagnoses",
            headers=spoof_dr_b_headers,
            json={"code": "I50.9", "description": "Unauthorized diagnosis", "clinical_status": "ACTIVE"},
        )
    ).status_code == 403

    # 4. Cross-tenant lab order read, result mutation & ordering against Org A encounter -> 400/403
    assert (await client.get(f"/api/v1/labs/orders/{lab_a_id}", headers=spoof_dr_b_headers)).status_code == 403
    assert (
        await client.put(
            f"/api/v1/labs/orders/{lab_a_id}/results",
            headers=spoof_dr_b_headers,
            json={"results": [{"test_name": "Serum Potassium", "category": "Chemistry", "result_value": "4.2", "unit": "mmol/L"}]},
        )
    ).status_code == 403
    # Attempt linking Hospital B patient to Hospital A encounter_id
    pat_b_id = phase6c_env["pat_b_id"]
    assert (
        await client.post(
            "/api/v1/labs/orders",
            headers=spoof_dr_b_headers,
            json={
                "patient_id": pat_b_id,
                "encounter_id": enc_a_id,
                "specimen_type": "Blood",
                "priority": "ROUTINE",
                "tests": [{"test_name": "CBC", "category": "Hematology"}],
            },
        )
    ).status_code == 400

    # 5. Cross-tenant patient journey discharge instruction & billing dispute -> 403
    assert (
        await client.post(
            f"/api/v1/patient-journey/discharge-plan/{inst_a_id}/acknowledge",
            headers=spoof_dr_b_headers,
            json={"confirm_text": "ACK", "patient_understood": True},
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/patient-journey/financials/{est_a_id}/dispute",
            headers=admin_b_headers,
            json={"dispute_reason": "Cross-tenant billing dispute injection attempt"},
        )
    ).status_code == 403

    # 6. Cross-tenant workforce scenario read & delete isolation -> Hospital B cannot read/delete Hospital A scenario
    sc_res = await client.get(
        "/api/v1/predictive-intelligence/workforce-capacity/scenarios",
        headers=spoof_dr_b_headers,
    )
    assert sc_res.status_code == 200
    assert all(s["scenario_name"] != "Alpha Private Staffing Scenario" for s in sc_res.json())

    # 7. Cross-tenant predictive patient risk summary -> 404 (filtered by organization_id, zero enumeration)
    pi_res = await client.get(
        f"/api/v1/predictive-intelligence/patient/{pat_a_id}/summary",
        headers=spoof_dr_b_headers,
    )
    assert pi_res.status_code == 404


@pytest.mark.asyncio
async def test_postgresql_row_level_security_enforces_tenant_isolation():
    """
    Execute against real local PostgreSQL 5433 under least-privilege `medivora_app` role:
    Seed ephemeral Tenant A and Tenant B rows via admin connection, then query as `medivora_app`
    with `SET LOCAL app.current_organization_id` to Tenant B and verify PostgreSQL RLS
    physically blocks Tenant A rows even with an unfiltered SELECT!
    """
    admin_dsn = os.environ.get(
        "PHASE6C_PG_ADMIN_DSN",
        "postgresql+asyncpg://medivora:medivora_secure_pass@localhost:5433/medivora_db",
    )
    app_dsn = os.environ.get(
        "PHASE6C_PG_APP_DSN",
        "postgresql+asyncpg://medivora_app:app_secure_pass@localhost:5433/medivora_db",
    )
    admin_engine = create_async_engine(admin_dsn, echo=False, future=True)
    app_engine = create_async_engine(app_dsn, echo=False, future=True)
    try:
        async with app_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        await admin_engine.dispose()
        await app_engine.dispose()
        pytest.skip("Local PostgreSQL 5433 medivora_app connection not active.")

    tenant_a = f"rls-org-a-{uuid.uuid4().hex[:8]}"
    tenant_b = f"rls-org-b-{uuid.uuid4().hex[:8]}"
    pat_a = f"rls-pat-a-{uuid.uuid4().hex[:8]}"
    pat_b = f"rls-pat-b-{uuid.uuid4().hex[:8]}"

    async with admin_engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO organizations (id, name, created_at) VALUES (:id, :name, now())"),
            [{"id": tenant_a, "name": "RLS Hospital A"}, {"id": tenant_b, "name": "RLS Hospital B"}],
        )
        await conn.execute(
            text(
                "INSERT INTO patients (id, organization_id, mrn, first_name, last_name, date_of_birth, gender, created_at) "
                "VALUES (:id, :org, :mrn, 'Test', 'RLS', '1990-01-01', 'OTHER', now())"
            ),
            [
                {"id": pat_a, "org": tenant_a, "mrn": f"MRN-{pat_a}"},
                {"id": pat_b, "org": tenant_b, "mrn": f"MRN-{pat_b}"},
            ],
        )

    try:
        async with app_engine.connect() as conn:
            trans = await conn.begin()
            try:
                rls_row = (
                    await conn.execute(
                        text("SELECT relrowsecurity FROM pg_class WHERE relname = 'patients'")
                    )
                ).scalar()
                assert rls_row is True

                # Bind session context to Tenant B ONLY (without filtering organization_id in WHERE!)
                await conn.execute(
                    text("SELECT set_config('app.current_organization_id', :org, true)"),
                    {"org": tenant_b},
                )
                visible_ids = [
                    row[0]
                    for row in (
                        await conn.execute(
                            text("SELECT id FROM patients WHERE id IN (:pa, :pb)"),
                            {"pa": pat_a, "pb": pat_b},
                        )
                    ).all()
                ]
                assert visible_ids == [pat_b], f"PostgreSQL RLS failed to isolate Tenant A! Saw: {visible_ids}"

                # Strict fail-closed mode when app.current_organization_id is empty & app.rls_strict='on'
                await conn.execute(text("SELECT set_config('app.current_organization_id', '', true)"))
                await conn.execute(text("SELECT set_config('app.rls_strict', 'on', true)"))
                strict_ids = [
                    row[0]
                    for row in (
                        await conn.execute(
                            text("SELECT id FROM patients WHERE id IN (:pa, :pb)"),
                            {"pa": pat_a, "pb": pat_b},
                        )
                    ).all()
                ]
                assert strict_ids == []
            finally:
                await trans.rollback()
    finally:
        async with admin_engine.begin() as conn:
            await conn.execute(text("DELETE FROM patients WHERE id IN (:pa, :pb)"), {"pa": pat_a, "pb": pat_b})
            await conn.execute(text("DELETE FROM organizations WHERE id IN (:oa, :ob)"), {"oa": tenant_a, "ob": tenant_b})
        await admin_engine.dispose()
        await app_engine.dispose()
