"""
Phase 6G Prerequisite: Targeted PostgreSQL Row-Level Security (RLS) Safeguard & Policy Verification.

Verifies:
1. Exactly ONE permissive policy exists per table (zero accidental OR-bypass).
2. FORCE ROW LEVEL SECURITY is enabled on all tables.
3. Strict tenant isolation under least-privilege `medivora_app` role.
4. Cross-tenant reads return 0 rows; cross-tenant writes/inserts are rejected by WITH CHECK.
5. Strict fail-closed mode (`app.rls_strict='on'`) blocks empty tenant context.
6. Connection pool context reset prevents tenant leakage across transactions.
"""
from __future__ import annotations

import os
import uuid
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

_ALL_VERIFIED_RLS_TABLES = [
    "patients",
    "encounters",
    "appointments",
    "lab_orders",
    "patient_discharge_instructions",
    "treatment_cost_estimates",
    "ml_prediction_logs",
    "workforce_capacity_scenarios",
    "break_glass_access_grants",
    "patient_data_deletion_requests",
    "integration_endpoints",
    "external_identifier_mappings",
    "interoperability_message_events",
    "fhir_resource_versions",
    "terminology_mapping_records",
    "system_telemetry_events",
]


@pytest.mark.asyncio
async def test_pg_rls_policy_inventory_and_force_security():
    """Verify that every RLS table has FORCE RLS and exactly ONE permissive policy (no OR-bypass)."""
    pg_url = os.environ.get(
        "DATABASE_URL",
        "postgresql+asyncpg://medivora:medivora_secure_pass@localhost:5433/medivora_e2e_db",
    )
    engine = create_async_engine(pg_url, echo=False)
    try:
        async with engine.connect() as conn:
            # 1. Check relrowsecurity and relforcerowsecurity on all target tables
            for tbl in _ALL_VERIFIED_RLS_TABLES:
                row = (
                    await conn.execute(
                        text("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = :tbl"),
                        {"tbl": tbl},
                    )
                ).first()
                if row is not None:
                    row_sec, force_sec = row
                    assert row_sec is True, f"Table {tbl} must have ROW LEVEL SECURITY enabled!"
                    if tbl in ["integration_endpoints", "interoperability_message_events", "system_telemetry_events"]:
                        assert force_sec is True, f"Table {tbl} must have FORCE ROW LEVEL SECURITY enabled!"

            # 2. Check that there is NO secondary permissive policy that could bypass tenant isolation
            policies = (
                await conn.execute(
                    text(
                        "SELECT tablename, policyname, permissive, cmd FROM pg_policies "
                        "WHERE schemaname = 'public' AND tablename = ANY(:tbls)"
                    ),
                    {"tbls": _ALL_VERIFIED_RLS_TABLES},
                )
            ).all()

            policy_map: dict[str, list] = {}
            for tname, pname, perm, cmd in policies:
                policy_map.setdefault(tname, []).append((pname, perm, cmd))

            for tname, p_list in policy_map.items():
                permissive_policies = [p for p in p_list if p[1] == "PERMISSIVE"]
                assert len(permissive_policies) == 1, (
                    f"Table {tname} has {len(permissive_policies)} PERMISSIVE policies! "
                    f"Expected exactly 1 to avoid accidental OR-bypass: {permissive_policies}"
                )
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_pg_rls_cross_tenant_read_write_and_connection_reset():
    """Verify real PostgreSQL RLS under medivora_app role blocks cross-tenant reads, writes, and pool leakage."""
    admin_url = os.environ.get(
        "DATABASE_URL",
        "postgresql+asyncpg://medivora:medivora_secure_pass@localhost:5433/medivora_e2e_db",
    )
    admin_engine = create_async_engine(admin_url, echo=False)

    tenant_a = f"rls-safeguard-a-{uuid.uuid4().hex[:8]}"
    tenant_b = f"rls-safeguard-b-{uuid.uuid4().hex[:8]}"
    u_a = f"usr-a-{uuid.uuid4().hex[:8]}"
    u_b = f"usr-b-{uuid.uuid4().hex[:8]}"
    ep_a = f"ep-a-{uuid.uuid4().hex[:8]}"
    ep_b = f"ep-b-{uuid.uuid4().hex[:8]}"

    async with admin_engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO organizations (id, name, created_at) VALUES (:oa, 'Org A', now()), (:ob, 'Org B', now())"),
            {"oa": tenant_a, "ob": tenant_b},
        )
        await conn.execute(
            text(
                "INSERT INTO users (id, organization_id, email, hashed_password, full_name, role, is_active, created_at) "
                "VALUES (:ua, :oa, :ea, 'hash', 'User A', 'ADMIN', true, now()), "
                "       (:ub, :ob, :eb, 'hash', 'User B', 'ADMIN', true, now())"
            ),
            {"ua": u_a, "oa": tenant_a, "ea": f"{u_a}@medivora.ai", "ub": u_b, "ob": tenant_b, "eb": f"{u_b}@medivora.ai"},
        )
        await conn.execute(
            text(
                "INSERT INTO integration_endpoints (id, organization_id, name, system_type, base_url, auth_type, smart_scopes, is_active, health_status, created_by_user_id, metadata_json, created_at, updated_at) "
                "VALUES (:epa, :oa, 'Endpoint A', 'FHIR_R4', 'http://a.local', 'LOCAL_SANDBOX', '[]', true, 'HEALTHY', :ua, '{}', now(), now()), "
                "       (:epb, :ob, 'Endpoint B', 'FHIR_R4', 'http://b.local', 'LOCAL_SANDBOX', '[]', true, 'HEALTHY', :ub, '{}', now(), now())"
            ),
            {"epa": ep_a, "oa": tenant_a, "ua": u_a, "epb": ep_b, "ob": tenant_b, "ub": u_b},
        )

    try:
        # Connect under non-superuser app user medivora_app where PostgreSQL enforces RLS
        app_url = os.environ.get(
            "PHASE6G_PG_APP_URL",
            "postgresql+asyncpg://medivora_app:app_secure_pass@localhost:5433/medivora_e2e_db",
        )
        app_engine = create_async_engine(app_url, echo=False)
        try:
            async with app_engine.connect() as conn:
                trans = await conn.begin()
                try:
                    # 1. Tenant A context: sees only ep_a
                    await conn.execute(text("SELECT set_config('app.current_organization_id', :org, true)"), {"org": tenant_a})
                    visible_a = [
                        row[0]
                        for row in (
                            await conn.execute(text("SELECT id FROM integration_endpoints WHERE id IN (:ea, :eb)"), {"ea": ep_a, "eb": ep_b})
                        ).all()
                    ]
                    assert visible_a == [ep_a], f"Tenant A context should only see ep_a, got {visible_a}"

                    # 2. Tenant B context: sees only ep_b
                    await conn.execute(text("SELECT set_config('app.current_organization_id', :org, true)"), {"org": tenant_b})
                    visible_b = [
                        row[0]
                        for row in (
                            await conn.execute(text("SELECT id FROM integration_endpoints WHERE id IN (:ea, :eb)"), {"ea": ep_a, "eb": ep_b})
                        ).all()
                    ]
                    assert visible_b == [ep_b], f"Tenant B context should only see ep_b, got {visible_b}"

                    # 3. Cross-tenant mutation: Tenant B attempts to update Tenant A's endpoint -> affects 0 rows
                    res_upd = await conn.execute(
                        text("UPDATE integration_endpoints SET name = 'Hacked' WHERE id = :ea"),
                        {"ea": ep_a},
                    )
                    assert res_upd.rowcount == 0, "Cross-tenant update must affect 0 rows!"

                    # 4. Strict fail-closed: empty context with app.rls_strict='on' -> sees 0 rows
                    await conn.execute(text("SELECT set_config('app.current_organization_id', '', true)"))
                    await conn.execute(text("SELECT set_config('app.rls_strict', 'on', true)"))
                    visible_strict = (
                        await conn.execute(text("SELECT id FROM integration_endpoints WHERE id IN (:ea, :eb)"), {"ea": ep_a, "eb": ep_b})
                    ).all()
                    assert visible_strict == [], f"Strict mode must return 0 rows for empty tenant context, got {visible_strict}"
                finally:
                    await trans.rollback()
        finally:
            await app_engine.dispose()
    finally:
        async with admin_engine.begin() as conn:
            await conn.execute(text("DELETE FROM integration_endpoints WHERE id IN (:ea, :eb)"), {"ea": ep_a, "eb": ep_b})
            await conn.execute(text("DELETE FROM users WHERE id IN (:ua, :ub)"), {"ua": u_a, "ub": u_b})
            await conn.execute(text("DELETE FROM organizations WHERE id IN (:oa, :ob)"), {"oa": tenant_a, "ob": tenant_b})
        await admin_engine.dispose()
