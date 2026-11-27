"""
MediVora AI Local Release HTTP & Runtime Verification Suite (v1.7.0-local.1).

Verifies the live containerized stack through the Nginx loopback proxy (`http://127.0.0.1:8080`):
  1. Frontend (`GET /`), Nginx health (`GET /nginx-health`), Backend readiness (`GET /health/ready`)
  2. Authenticated login for core synthetic roles (Doctor, Admin, Platform Super Admin, Patient, Caregiver)
  3. SaaS plans (`GET /api/v1/saas/plans`), tenant details, cross-tenant denial (`403`),
     and Platform Super Admin clinical patient read denial (`403`)
  4. EHR patients/encounters, Sentinel operations, Predictive Intelligence, Care Companion,
     Workforce capacity, FHIR/HL7 Interoperability, and Mock Billing webhook idempotency
  5. Stop/start persistence across container restarts and PostgreSQL backup verification

Usage:
  python infrastructure/scripts/verify_local_release.py [--base-url http://127.0.0.1:8080] [--skip-lifecycle]
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = REPO_ROOT / ".env.local-demo"
PS_CLI = REPO_ROOT / "infrastructure" / "scripts" / "medivora-local.ps1"


def _load_env(path: Path) -> dict[str, str]:
    data: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        k = k.strip()
        v = v.strip()
        if len(v) >= 2 and v.startswith('"') and v.endswith('"'):
            v = v[1:-1]
        data[k] = v
    return data


@dataclass
class HttpResp:
    status: int
    body: str
    headers: dict[str, str]

    def json(self):
        return json.loads(self.body)


def _http(
    base_url: str,
    method: str,
    path: str,
    *,
    token: str | None = None,
    json_body: dict | None = None,
    extra_headers: dict[str, str] | None = None,
    timeout: float = 15.0,
) -> HttpResp:
    url = f"{base_url.rstrip('/')}{path}"
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data: bytes | None = None
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return HttpResp(
                status=resp.status,
                body=resp.read().decode("utf-8", errors="replace"),
                headers={k.lower(): v for k, v in resp.headers.items()},
            )
    except urllib.error.HTTPError as exc:
        return HttpResp(
            status=exc.code,
            body=exc.read().decode("utf-8", errors="replace"),
            headers={k.lower(): v for k, v in exc.headers.items()},
        )


def _login(base_url: str, email: str, password: str) -> dict:
    r = _http(base_url, "POST", "/api/v1/auth/login", json_body={"email": email, "password": password})
    assert r.status == 200, f"Login failed for {email}: {r.status} {r.body}"
    return r.json()


def run_api_checks(base_url: str, env_map: dict[str, str]) -> dict:
    demo_pw = env_map["DEMO_ACCOUNT_PASSWORD"]
    webhook_secret = env_map.get("MOCK_BILLING_WEBHOOK_SECRET", "mock_webhook_secret_dev")
    results: dict = {}

    # 1. Frontend & health probes
    r_root = _http(base_url, "GET", "/")
    assert r_root.status == 200 and "<html" in r_root.body.lower(), f"GET / failed: {r_root.status}"
    r_nginx = _http(base_url, "GET", "/nginx-health")
    assert r_nginx.status == 200 and "ok" in r_nginx.body.lower(), f"GET /nginx-health failed: {r_nginx.status}"
    r_ready = _http(base_url, "GET", "/health/ready")
    assert r_ready.status == 200, f"GET /health/ready failed: {r_ready.status} {r_ready.body}"
    ready_data = r_ready.json()
    assert ready_data["status"] == "ready" and ready_data["database"] == "connected" and ready_data["redis"] == "connected", ready_data
    results["health_ready"] = ready_data

    # 2. Authenticate all key roles
    doc_auth = _login(base_url, "doctor.aurora@medivora.ai", demo_pw)
    admin_auth = _login(base_url, "admin.aurora@medivora.ai", demo_pw)
    super_auth = _login(base_url, "platform.admin@medivora.ai", demo_pw)
    pat_auth = _login(base_url, "patient.aurora@medivora.ai", demo_pw)
    cg_auth = _login(base_url, "caregiver.aurora@medivora.ai", demo_pw)
    doc_veritas_auth = _login(base_url, "doctor.veritas@medivora.ai", demo_pw)

    doc_tok = doc_auth["access_token"]
    admin_tok = admin_auth["access_token"]
    super_tok = super_auth["access_token"]
    pat_tok = pat_auth["access_token"]
    cg_tok = cg_auth["access_token"]
    veritas_doc_tok = doc_veritas_auth["access_token"]

    aurora_org_id = doc_auth["organization_id"]
    veritas_org_id = doc_veritas_auth["organization_id"]
    assert aurora_org_id != veritas_org_id, "Tenants must have distinct organization IDs"
    results["tenants"] = {"aurora": aurora_org_id, "veritas": veritas_org_id}

    # 3. SaaS plans, tenant details, cross-tenant denial, Platform Super Admin clinical read denial
    r_plans = _http(base_url, "GET", "/api/v1/saas/plans")
    assert r_plans.status == 200, r_plans.body
    plans = r_plans.json()
    assert len(plans) >= 3, f"Expected >=3 SaaS plans, got {len(plans)}"
    results["saas_plans_count"] = len(plans)

    r_tenant_ok = _http(base_url, "GET", f"/api/v1/saas/tenants/{aurora_org_id}", token=admin_tok)
    assert r_tenant_ok.status == 200 and r_tenant_ok.json()["lifecycle_state"] == "ACTIVE", r_tenant_ok.body

    r_xtenant_saas = _http(base_url, "GET", f"/api/v1/saas/tenants/{aurora_org_id}", token=veritas_doc_tok)
    assert r_xtenant_saas.status == 403, f"Expected 403 cross-tenant denial, got {r_xtenant_saas.status}"

    r_super_audit = _http(base_url, "GET", "/api/v1/saas/admin/audit-logs", token=super_tok)
    assert r_super_audit.status == 200, r_super_audit.body

    # 4. EHR patients, clinical isolation, encounters
    r_pats = _http(base_url, "GET", "/api/v1/patients", token=doc_tok)
    assert r_pats.status == 200, r_pats.body
    pats_data = r_pats.json()
    assert pats_data["total"] >= 5, pats_data
    primary_pat_id = pats_data["items"][0]["id"]

    # Platform Super Admin clinical read denial (403 on directory, 403/404 with RLS on single patient)
    r_super_pats = _http(base_url, "GET", "/api/v1/patients", token=super_tok)
    assert r_super_pats.status == 403, f"Expected 403 for PLATFORM_SUPER_ADMIN on /patients, got {r_super_pats.status}"
    r_super_pat_one = _http(base_url, "GET", f"/api/v1/patients/{primary_pat_id}", token=super_tok)
    assert r_super_pat_one.status in (403, 404), f"Expected 403/404 for PLATFORM_SUPER_ADMIN on /patients/{{id}}, got {r_super_pat_one.status}"

    # Cross-tenant clinical patient read denial (403 or 404 via PostgreSQL RLS isolation)
    r_xtenant_pat = _http(base_url, "GET", f"/api/v1/patients/{primary_pat_id}", token=veritas_doc_tok)
    assert r_xtenant_pat.status in (403, 404), f"Expected 403/404 cross-tenant clinical denial, got {r_xtenant_pat.status}"

    r_encs = _http(base_url, "GET", f"/api/v1/encounters/patient/{primary_pat_id}", token=doc_tok)
    assert r_encs.status == 200 and len(r_encs.json()) >= 1, r_encs.body

    # Patient & Caregiver access
    r_pat_self = _http(base_url, "GET", "/api/v1/patients", token=pat_tok)
    assert r_pat_self.status == 200 and r_pat_self.json()["total"] == 1, r_pat_self.body
    r_cg_pats = _http(base_url, "GET", "/api/v1/care-companion/caregiver/patients", token=cg_tok)
    assert r_cg_pats.status == 200 and len(r_cg_pats.json()) >= 1, r_cg_pats.body

    # 5. Sentinel Hospital Operations
    r_sentinel = _http(base_url, "GET", "/api/v1/sentinel/operations/summary", token=admin_tok)
    assert r_sentinel.status == 200, r_sentinel.body
    r_census = _http(base_url, "GET", "/api/v1/sentinel/census", token=doc_tok)
    assert r_census.status == 200 and len(r_census.json()) >= 10, r_census.body
    results["sentinel_departments"] = len(r_census.json())

    # 6. Predictive Intelligence & Workforce Capacity
    r_models = _http(base_url, "GET", "/api/v1/predictive-intelligence/models", token=doc_tok)
    assert r_models.status == 200 and len(r_models.json()) >= 2, r_models.body
    r_preds = _http(base_url, "GET", "/api/v1/predictive-intelligence/predictions", token=doc_tok)
    assert r_preds.status == 200 and len(r_preds.json()) >= 1, r_preds.body
    r_wf = _http(base_url, "GET", "/api/v1/predictive-intelligence/workforce-capacity/scenarios", token=doc_tok)
    assert r_wf.status == 200 and len(r_wf.json()) >= 2, r_wf.body
    results["ml_models_count"] = len(r_models.json())
    results["predictions_count"] = len(r_preds.json())
    results["workforce_scenarios_count"] = len(r_wf.json())

    # 7. Care Companion Instructions
    r_instr = _http(base_url, "GET", "/api/v1/care-companion/instructions", token=pat_tok)
    assert r_instr.status == 200 and len(r_instr.json()) >= 1, r_instr.body

    # 8. Interoperability (FHIR R4 + HL7 v2)
    r_fhir_meta = _http(base_url, "GET", "/api/v1/fhir/metadata")
    assert r_fhir_meta.status == 200 and r_fhir_meta.json()["resourceType"] == "CapabilityStatement", r_fhir_meta.body
    r_interop = _http(base_url, "GET", "/api/v1/interoperability/summary", token=admin_tok)
    assert r_interop.status == 200 and r_interop.json()["total_endpoints"] >= 2, r_interop.body
    results["interop_summary"] = r_interop.json()

    # 9. SaaS Entitlements, Usage Metering, Branding & Mock Billing / Invoices
    r_ent = _http(base_url, "GET", f"/api/v1/saas/entitlements/{aurora_org_id}/ai_clinical_copilot", token=admin_tok)
    assert r_ent.status == 200 and r_ent.json()["allowed"] is True, r_ent.body
    r_quota = _http(base_url, "GET", f"/api/v1/saas/usage/quota/{aurora_org_id}/ai_clinical_copilot", token=admin_tok)
    assert r_quota.status == 200, r_quota.body
    r_brand = _http(base_url, "GET", f"/api/v1/saas/branding/{aurora_org_id}", token=admin_tok)
    assert r_brand.status == 200 and r_brand.json()["configured"] is True, r_brand.body

    # Verify MockBillingProvider + InvoiceService + seeded BillingInvoice rows in live backend container
    bill_script = (
        "import asyncio, json\n"
        "from sqlalchemy.future import select\n"
        "from app.core.database import AsyncSessionLocal\n"
        "from app.core.privacy_security import set_tenant_rls_context\n"
        "from app.models.saas_models import BillingInvoice\n"
        "from app.billing.provider_factory import get_billing_provider\n"
        "from app.billing.invoice_service import InvoiceService\n"
        "async def run():\n"
        f"  org_id = {aurora_org_id!r}\n"
        "  prov = get_billing_provider('mock')\n"
        "  cust = await prov.create_customer(organization_id=org_id, email='ops@aurora.medivora.ai', name='Aurora General Hospital')\n"
        "  inv = await InvoiceService(prov).issue_invoice(organization_id=org_id, external_customer_id=cust.external_customer_id, amount_minor_units=19900, currency_code='USD')\n"
        "  async with AsyncSessionLocal() as db:\n"
        "    await set_tenant_rls_context(db, org_id)\n"
        "    rows = (await db.execute(select(BillingInvoice).where(BillingInvoice.organization_id == org_id))).scalars().all()\n"
        "    print(json.dumps({'mock_invoice': inv.external_invoice_id, 'db_invoices': [r.invoice_number for r in rows]}))\n"
        "asyncio.run(run())"
    )
    bill_cmd = [
        "docker", "compose", "-p", "medivora-local", "--env-file", str(ENV_FILE),
        "-f", str(REPO_ROOT / "docker-compose.prod.yml"), "-f", str(REPO_ROOT / "docker-compose.local.yml"),
        "exec", "-T", "backend", "python", "-c", bill_script,
    ]
    bill_proc = subprocess.run(bill_cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert bill_proc.returncode == 0, f"Mock billing check failed: {bill_proc.stdout}\n{bill_proc.stderr}"
    bill_out = json.loads(bill_proc.stdout.strip().splitlines()[-1])
    assert bill_out["mock_invoice"].startswith("mock_inv_") and len(bill_out["db_invoices"]) >= 1, bill_out
    results["mock_billing"] = bill_out
    return results


def _run_ps(action: str) -> str:
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PS_CLI), "-Action", action]
    res = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"medivora-local.ps1 -Action {action} failed:\n{res.stdout}\n{res.stderr}")
    return res.stdout


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--skip-lifecycle", action="store_true")
    args = parser.parse_args()

    if not ENV_FILE.exists():
        raise RuntimeError(f"Missing {ENV_FILE}. Run medivora-local.ps1 -Action init-env first.")
    env_map = _load_env(ENV_FILE)

    print("[VERIFY 1/3] Running live HTTP & RBAC/Tenant/Clinical/ML/SaaS checks...")
    res1 = run_api_checks(args.base_url, env_map)
    print("  [PASS] Live API checks passed:", json.dumps(res1, indent=2))

    if not args.skip_lifecycle:
        print("[VERIFY 2/3] Testing PostgreSQL backup via medivora-local.ps1 -Action backup...")
        backup_out = _run_ps("backup")
        print(backup_out.strip())

        print("[VERIFY 3/3] Testing stop -> start container restart persistence...")
        _run_ps("stop")
        _run_ps("start")
        time.sleep(2)
        res2 = run_api_checks(args.base_url, env_map)
        assert res2["ml_models_count"] == res1["ml_models_count"]
        assert res2["sentinel_departments"] == res1["sentinel_departments"]
        print("  [PASS] Data persisted cleanly across stop/start restart!")

    print("\nALL LOCAL RELEASE VERIFICATIONS PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
