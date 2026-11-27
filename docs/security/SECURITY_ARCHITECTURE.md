# MediVora AI — Enterprise Defense-in-Depth Security Architecture (Phase 6C)

> [!IMPORTANT]
> **Verification Boundary:** All cryptographic primitives, OIDC validation, RBAC, PostgreSQL Row-Level Security (RLS), and container controls documented here were verified locally against isolated containers and local PostgreSQL (`:5433`). **Zero AWS infrastructure has been provisioned (`terraform apply` never executed)**, and external clinical/HIPAA/DPDP compliance audits are pending Phase 8.

## 1. Layered Security Architecture

```mermaid
flowchart TB
    Client["Clinician / Patient / Caregiver Browser"] -->|"TLS 1.3 + CSP/HSTS/COOP/CORP"| Edge["CloudFront + WAFv2 / Local Nginx (:8080)"]
    Edge -->|"Reverse Proxy /api/*"| Auth["FastAPI Security Gate (OIDC + JWT + Lockout)"]
    Auth -->|"Verified User + Active Membership"| Tenant["Tenant Context Binder (app.current_organization_id)"]
    Tenant -->|"Transaction-Scoped RLS"| PG["PostgreSQL 16/17 (Least-Privilege medivora_app + RLS)"]
    Tenant -->|"Envelope AAD (org + encounter)"| KMS["KMS / LocalDev KEK + AES-256-GCM DEK"]
    Auth -->|"Fail-Closed Startup + Log Redactor"| Audit["Tamper-Evident SHA-256 Audit Chain"]
    PG -->|"Separate Credentials"| Worker["Isolated Outbox Worker (UID 10001, cap_drop ALL)"]
```

## 2. Core Architectural Controls Implemented

| Control Layer | Implementation | Module / File | Verification Scope |
|---|---|---|---|
| **Container Runtime Isolation** | `python:3.13-slim-trixie` (`0` CRITICAL, `58` HIGH: `53` Debian 13.8 OS + `5` CPython base SBOM; `0` CVEs across `148` runtime Python deps in `pip-audit`), `nginx-unprivileged:1.27-alpine` (`0` CVEs), pinned digests, `USER 10001`/`101`, `read_only: true`, `cap_drop: ALL`, `no-new-privileges:true` | [`backend.Dockerfile`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/infrastructure/docker/backend.Dockerfile), [`docker-compose.prod.yml`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/docker-compose.prod.yml) | Locally built, Trivy-scanned, 17/17 Compose E2E |
| **Enterprise Identity & Sessions** | OIDC discovery (`/.well-known/openid-configuration`), RS256/ES256 JWKS rotation, optional MFA assurance (`OIDC_REQUIRE_MFA`), refresh reuse detection, global `/logout-all`, Redis hybrid lockout | [`idp_validator.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/intelligence/security/idp_validator.py), [`auth.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/api/v1/auth.py) | Tested offline with RS256 IdP mock + session replay tests |
| **Envelope KMS & Secret Management** | Pluggable `KeyManagementProvider` (`LocalDevKeyManagementProvider` offline vs `AwsKmsKeyManagementProvider` `boto3`), per-snapshot 256-bit DEK wrapping, multi-version KEK rotation, log redaction filter | [`kms_secrets.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/core/kms_secrets.py), [`snapshot_crypto.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/intelligence/security/snapshot_crypto.py) | Local envelope/rotation/AAD verified; AWS KMS adapter code-complete (unprovisioned) |
| **Multi-Tenant SaaS Isolation** | Authoritative DB `User.organization_id` (ignores spoofed headers), PostgreSQL RLS on 10 multi-tenant tables via `SET LOCAL app.current_organization_id`, composite tenant FKs | [`deps.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/api/deps.py), [`a1b2c3d4e5f6`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/migrations/versions/a1b2c3d4e5f6_phase6c_enterprise_security_and_rls.py) | Tested across 2 independent hospital tenants + live PG `:5433` RLS |
| **Healthcare Privacy & Audit Integrity** | SHA-256 chained `AuditLog` (`prev_event_hash` -> `event_hash`), time-bounded emergency break-glass grants with independent admin review, masked PHI exports, retention/deletion requests | [`privacy_security.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/core/privacy_security.py), [`security_privacy.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/api/v1/security_privacy.py) | Verified via automated negative, self-review block & tamper-detection tests |
| **Clinical AI Safety Gate** | Predictive scores restricted to `SYNTHETIC_WORKFLOW_VALIDATION_ONLY`; dual-approval RS256 governance assertions preserved; DB role `medivora_app` isolated from signing keys | [`config.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/core/config.py), [`assertion_minter.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/intelligence/security/assertion_minter.py) | Enforced fail-closed at startup & PostgreSQL trigger/privilege layer |
