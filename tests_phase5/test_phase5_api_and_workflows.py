"""FastAPI API, RBAC, Tenant Isolation, Sentinel, Evidence Cascade & Drift Workflow Tests."""
from __future__ import annotations

from datetime import timedelta

import pytest
from httpx import AsyncClient

from app.core.security import create_access_token


def _auth_header(user_id: str, email: str, role: str, org_id: str) -> dict[str, str]:
    tok, _ = create_access_token(subject=user_id)
    return {"Authorization": f"Bearer {tok}"}


@pytest.mark.asyncio
async def test_evaluation_summary_and_synthetic_disclaimer(client: AsyncClient, seeded_org_context):
    ctx = seeded_org_context
    hdrs = _auth_header(ctx["doctor"].id, ctx["doctor"].email, "DOCTOR", ctx["org_a"].id)
    res = await client.get("/api/v1/predictive-intelligence/evaluation-summary", headers=hdrs)
    assert res.status_code == 200
    body = res.json()
    assert "SYNTHETIC_WORKFLOW_VALIDATION_ONLY" in body["evidence_disclaimer"]
    assert "30D_UNPLANNED_READMISSION" in body["models"]
    assert "30D_SEVERE_DETERIORATION" in body["models"]


@pytest.mark.asyncio
async def test_e2e_inference_sentinel_review_and_override_preservation(client: AsyncClient, seeded_org_context):
    ctx = seeded_org_context
    doc_hdrs = _auth_header(ctx["doctor"].id, ctx["doctor"].email, "DOCTOR", ctx["org_a"].id)

    # 1. Run real prediction on discharged inpatient encounter
    run_res = await client.post(
        "/api/v1/predictive-intelligence/predictions/run",
        headers=doc_hdrs,
        json={
            "patient_id": ctx["patient"].id,
            "encounter_id": ctx["encounter"].id,
            "target_endpoint": "30D_UNPLANNED_READMISSION",
            "prediction_index_timestamp": ctx["index_ts"].isoformat(),
            "simulate_insufficient_data": False,
            "trigger_sentinel_alert": True,
        },
    )
    assert run_res.status_code == 200, run_res.text
    payload = run_res.json()
    pred = payload["prediction"]
    assert pred["status"] in {"SUCCESS", "DEGRADED_FALLBACK"}
    assert 0.0 <= pred["calibrated_probability"] <= 1.0
    assert pred["feature_snapshot_encrypted"] is True
    assert len(pred["top_shap_factors"]) >= 1
    orig_prob = pred["calibrated_probability"]

    # 2. Dismissal without valid override rationale must fail
    bad_rev = await client.post(
        f"/api/v1/predictive-intelligence/predictions/{pred['id']}/reviews",
        headers=doc_hdrs,
        json={
            "disposition": "DISMISSED_FALSE_POSITIVE",
            "override_risk": "LOW",
            "override_rationale": "short",
        },
    )
    assert bad_rev.status_code == 400

    # 3. Dismissal with valid clinical rationale succeeds and preserves original score
    ok_rev = await client.post(
        f"/api/v1/predictive-intelligence/predictions/{pred['id']}/reviews",
        headers=doc_hdrs,
        json={
            "disposition": "DISMISSED_FALSE_POSITIVE",
            "override_risk": "LOW",
            "override_rationale": "Patient already enrolled in daily transitional heart-failure home clinic.",
            "clinical_notes": "Follow-up confirmed with cardiology.",
        },
    )
    assert ok_rev.status_code == 201, ok_rev.text

    # 4. Cross-tenant doctor sees zero predictions from Tenant A
    other_hdrs = _auth_header(ctx["doc_b"].id, ctx["doc_b"].email, "DOCTOR", ctx["org_b"].id)
    cross_res = await client.get("/api/v1/predictive-intelligence/predictions", headers=other_hdrs)
    assert cross_res.status_code == 200
    assert cross_res.json() == []

    # 5. Tenant A prediction preserves original probability + attaches review
    list_res = await client.get("/api/v1/predictive-intelligence/predictions", headers=doc_hdrs)
    assert list_res.status_code == 200
    listed = next(item for item in list_res.json() if item["id"] == pred["id"])
    assert listed["calibrated_probability"] == orig_prob
    assert len(listed["reviews"]) == 1
    assert listed["reviews"][0]["disposition"] == "DISMISSED_FALSE_POSITIVE"

    # 6. Sentinel overview confirms 0 autonomous actions
    sen_res = await client.get("/api/v1/predictive-intelligence/sentinel-overview", headers=doc_hdrs)
    assert sen_res.status_code == 200
    assert sen_res.json()["autonomous_actions_executed"] == 0


@pytest.mark.asyncio
async def test_evidence_verification_rbac_outcome_and_supersede_cascade(client: AsyncClient, seeded_org_context):
    ctx = seeded_org_context
    lab_hdrs = _auth_header(ctx["lab"].id, ctx["lab"].email, "LAB_TECH", ctx["org_a"].id)
    qual_hdrs = _auth_header(ctx["quality"].id, ctx["quality"].email, "QUALITY_DIRECTOR", ctx["org_a"].id)

    # 1. Ingest initial evidence and replacement evidence
    start_ts = ctx["index_ts"]
    end_ts = start_ts + timedelta(days=34)
    ev1 = (await client.post(
        "/api/v1/predictive-intelligence/evidence",
        headers=qual_hdrs,
        json={
            "patient_id": ctx["patient"].id,
            "index_encounter_id": ctx["encounter"].id,
            "target_endpoint": "30D_UNPLANNED_READMISSION",
            "evidence_source_type": "REGIONAL_HIE_ADT_FEED",
            "source_feed_identifier": "hie-feed-001",
            "raw_payload": {"events": 0},
            "surveillance_start_timestamp": start_ts.isoformat(),
            "surveillance_end_timestamp": end_ts.isoformat(),
        },
    )).json()
    ev2 = (await client.post(
        "/api/v1/predictive-intelligence/evidence",
        headers=qual_hdrs,
        json={
            "patient_id": ctx["patient"].id,
            "index_encounter_id": ctx["encounter"].id,
            "target_endpoint": "30D_UNPLANNED_READMISSION",
            "evidence_source_type": "ADJUDICATED_CLAIMS_POST_RUNOUT",
            "source_feed_identifier": "claims-feed-002",
            "raw_payload": {"events": 1, "readmission": True},
            "surveillance_start_timestamp": start_ts.isoformat(),
            "surveillance_end_timestamp": end_ts.isoformat(),
        },
    )).json()

    # 2. LAB_TECH is forbidden from verifying evidence
    forbid = await client.post(
        f"/api/v1/predictive-intelligence/evidence/{ev1['id']}/verify",
        headers=lab_hdrs,
        json={"external_receipt_id": "RCPT-LAB-UNAUTH-01"},
    )
    assert forbid.status_code == 403

    # 3. QUALITY_DIRECTOR verifies both records
    v1 = await client.post(
        f"/api/v1/predictive-intelligence/evidence/{ev1['id']}/verify",
        headers=qual_hdrs,
        json={"external_receipt_id": "RCPT-HIE-VALID-01"},
    )
    assert v1.status_code == 200
    v2 = await client.post(
        f"/api/v1/predictive-intelligence/evidence/{ev2['id']}/verify",
        headers=qual_hdrs,
        json={"external_receipt_id": "RCPT-CLM-VALID-02"},
    )
    assert v2.status_code == 200

    # 4. Record outcome against ev1
    out_res = await client.post(
        "/api/v1/predictive-intelligence/outcomes",
        headers=qual_hdrs,
        json={
            "patient_id": ctx["patient"].id,
            "index_encounter_id": ctx["encounter"].id,
            "evidence_record_id": ev1["id"],
            "target_endpoint": "30D_UNPLANNED_READMISSION",
            "outcome_state": "NO_EVENT_FULL_FOLLOWUP",
            "observation_window_days": 30,
            "ascertainment_source": "REGIONAL_HIE_ADT_FEED",
        },
    )
    assert out_res.status_code == 201, out_res.text

    # 5. Superseding ev1 with ev2 must invalidate the outcome
    sup_res = await client.post(
        f"/api/v1/predictive-intelligence/evidence/{ev1['id']}/supersede",
        headers=qual_hdrs,
        json={"replacement_evidence_id": ev2["id"], "reason": "Late adjudicated claim revealed readmission."},
    )
    assert sup_res.status_code == 200, sup_res.text
    assert sup_res.json()["verification_status"] == "SUPERSEDED"

    outcomes = (await client.get("/api/v1/predictive-intelligence/outcomes", headers=qual_hdrs)).json()
    assert outcomes[0]["adjudication_status"] == "NEEDS_READJUDICATION"
    assert outcomes[0]["is_training_eligible"] is False


@pytest.mark.asyncio
async def test_drift_computation_and_review_endpoint(client: AsyncClient, seeded_org_context):
    ctx = seeded_org_context
    adm_hdrs = _auth_header(ctx["admin"].id, ctx["admin"].email, "ADMIN", ctx["org_a"].id)

    comp = await client.post(
        "/api/v1/predictive-intelligence/drift/compute",
        headers=adm_hdrs,
        json={"model_version_id": ctx["model_version"].id, "window_days": 30},
    )
    assert comp.status_code == 201, comp.text
    drift_id = comp.json()["id"]

    rev = await client.post(
        f"/api/v1/predictive-intelligence/drift/{drift_id}/review",
        headers=adm_hdrs,
        json={"review_status": "REVIEWED_NORMAL", "review_notes": "PSI within expected range."},
    )
    assert rev.status_code == 200
    assert rev.json()["review_status"] == "REVIEWED_NORMAL"


@pytest.mark.asyncio
async def test_care_gaps_capacity_forecast_patient_summary_and_rollback(client: AsyncClient, seeded_org_context):
    ctx = seeded_org_context
    doc_hdrs = _auth_header(ctx["doctor"].id, ctx["doctor"].email, "DOCTOR", ctx["org_a"].id)
    adm_hdrs = _auth_header(ctx["admin"].id, ctx["admin"].email, "ADMIN", ctx["org_a"].id)
    other_hdrs = _auth_header(ctx["doc_b"].id, ctx["doc_b"].email, "DOCTOR", ctx["org_b"].id)

    # 1. Verify LACE & HOSPITAL benchmarks are present in evaluation summary
    ev = (await client.get("/api/v1/predictive-intelligence/evaluation-summary", headers=doc_hdrs)).json()
    cmp_a = ev["models"]["30D_UNPLANNED_READMISSION"]["candidate_comparison"]
    assert "lace_index_benchmark" in cmp_a
    assert "hospital_score_benchmark" in cmp_a

    # 2. Verify Care-Gap detection detects missed post-acute follow-up & chronic surveillance gap
    cg_res = await client.get("/api/v1/predictive-intelligence/care-gaps", headers=doc_hdrs)
    assert cg_res.status_code == 200
    cg_body = cg_res.json()
    assert cg_body["total_gaps"] >= 1
    first_gap = cg_body["gaps"][0]

    # Navigator escalation creates WorkflowTask + notification
    act_res = await client.post(
        f"/api/v1/predictive-intelligence/care-gaps/{first_gap['gap_id']}/action",
        headers=doc_hdrs,
        json={
            "patient_id": first_gap["patient_id"],
            "gap_category": first_gap["gap_category"],
            "action": "ESCALATE",
            "resolution_notes": "Escalated overdue post-discharge visit to transitional nurse navigator.",
        },
    )
    assert act_res.status_code == 200
    assert act_res.json()["status"] == "ESCALATED"

    # Cross-tenant isolation on care gaps
    cg_b = (await client.get("/api/v1/predictive-intelligence/care-gaps", headers=other_hdrs)).json()
    assert cg_b["total_gaps"] == 0

    # 3. Verify 24h/48h/7d Capacity & ELOS/ALOS forecast endpoint
    cap_res = await client.get("/api/v1/predictive-intelligence/capacity-forecast", headers=doc_hdrs)
    assert cap_res.status_code == 200
    cap_body = cap_res.json()
    assert len(cap_body["los_bottlenecks"]) >= 1
    assert "expected_los_hours" in cap_body["los_bottlenecks"][0]

    # 4. Verify patient-scoped inline chart summary endpoint
    sum_res = await client.get(
        f"/api/v1/predictive-intelligence/patient/{ctx['patient'].id}/summary",
        headers=doc_hdrs,
    )
    assert sum_res.status_code == 200
    assert sum_res.json()["patient_id"] == ctx["patient"].id

    # 4.5. Verify Workforce & Practice Capacity Planning API
    wf_res = await client.get(
        "/api/v1/predictive-intelligence/workforce-capacity",
        headers=doc_hdrs,
        params={"demand_growth_pct": 10.0, "best_case_upside_pct": 15.0},
    )
    assert wf_res.status_code == 200, wf_res.text
    wf_body = wf_res.json()
    assert len(wf_body["rolling_quarters"]) == 3
    assert wf_body["rolling_quarters"][2]["quarter_code"] == "Q3_BEST_CASE"
    assert len(wf_body["practice_roles"]) >= 4
    assert "mean_abs_pct_error_mape" in wf_body["forecast_accuracy"]

    # 5. Verify governed model rollback falls back cleanly to LACE rule benchmark
    rb_res = await client.post(
        f"/api/v1/predictive-intelligence/models/versions/{ctx['model_version'].id}/rollback",
        headers=adm_hdrs,
        json={"reason": "Simulated critical drift triggers rollback."},
    )
    assert rb_res.status_code == 200
    rb_body = rb_res.json()
    assert rb_body["new_status"] == "RETIRED"
    assert rb_body["fallback_mode"] == "RULE_BASED_LACE_BENCHMARK_FALLBACK"


@pytest.mark.asyncio
async def test_workforce_capacity_scenario_persistence_and_rbac(
    client: AsyncClient, seeded_org_context, phase5_db
):
    from sqlalchemy.future import select
    from app.models.all_models import AuditLog

    ctx = seeded_org_context
    doc_hdrs = _auth_header(ctx["doctor"].id, ctx["doctor"].email, "DOCTOR", ctx["org_a"].id)
    adm_hdrs = _auth_header(ctx["admin"].id, ctx["admin"].email, "ADMIN", ctx["org_a"].id)
    other_hdrs = _auth_header(ctx["doc_b"].id, ctx["doc_b"].email, "DOCTOR", ctx["org_b"].id)

    # 1. Create a persisted workforce capacity scenario
    create_res = await client.post(
        "/api/v1/predictive-intelligence/workforce-capacity/scenarios",
        headers=doc_hdrs,
        json={
            "scenario_name": "Q1 ICU & Cardiology +12% Winter Surge",
            "practice_area": "Critical Care",
            "demand_growth_pct": 12.0,
            "best_case_upside_pct": 18.0,
            "notes": "Cross-skill telemetry float team ahead of external locum spend.",
        },
    )
    assert create_res.status_code == 201, create_res.text
    sc = create_res.json()
    assert sc["scenario_name"] == "Q1 ICU & Cardiology +12% Winter Surge"
    assert sc["organization_id"] == ctx["org_a"].id
    assert "hiring_signals" in sc["forecast_snapshot"]

    # 2. Listed in org A, isolated from org B
    list_a = (await client.get("/api/v1/predictive-intelligence/workforce-capacity/scenarios", headers=doc_hdrs)).json()
    assert any(item["id"] == sc["id"] for item in list_a)
    list_b = (await client.get("/api/v1/predictive-intelligence/workforce-capacity/scenarios", headers=other_hdrs)).json()
    assert not any(item["id"] == sc["id"] for item in list_b)

    # 3. Cross-tenant archive blocked (404)
    deny_b = await client.delete(
        f"/api/v1/predictive-intelligence/workforce-capacity/scenarios/{sc['id']}",
        headers=other_hdrs,
    )
    assert deny_b.status_code == 404

    # 4. Admin in same org can archive scenario cleanly
    arch_res = await client.delete(
        f"/api/v1/predictive-intelligence/workforce-capacity/scenarios/{sc['id']}",
        headers=adm_hdrs,
    )
    assert arch_res.status_code == 200
    assert arch_res.json()["status"] == "archived"

    list_after = (
        await client.get("/api/v1/predictive-intelligence/workforce-capacity/scenarios", headers=doc_hdrs)
    ).json()
    assert not any(item["id"] == sc["id"] for item in list_after)

    # 5. Verify immutable AuditLog entries recorded for create & archive
    audit_rows = (
        await phase5_db.execute(
            select(AuditLog).where(
                AuditLog.organization_id == ctx["org_a"].id,
                AuditLog.resource_id == sc["id"],
            )
        )
    ).scalars().all()
    actions = {a.action for a in audit_rows}
    assert {"WORKFORCE_SCENARIO_CREATED", "WORKFORCE_SCENARIO_ARCHIVED"}.issubset(actions)

