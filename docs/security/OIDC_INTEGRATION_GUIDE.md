# MediVora AI — Enterprise OIDC & Session Security Guide (Phase 6C Task 6C.4)

## 1. Supported Identity Providers & Fail-Closed Configuration
MediVora AI integrates with **AWS Cognito** (defined in Terraform via [`modules/identity`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/infrastructure/terraform/modules/identity/main.tf); unprovisioned in AWS) or any OIDC-compliant hospital identity provider (Okta, Azure AD, Keycloak).

| Environment Variable | Purpose | Production Requirement |
|---|---|---|
| `INSTITUTIONAL_IDP_ISSUER` | Expected `iss` claim | Must match discovery document issuer exactly |
| `INSTITUTIONAL_IDP_AUDIENCE` | Expected `aud` claim | Client/Resource server audience |
| `INSTITUTIONAL_IDP_DISCOVERY_URL` | `/.well-known/openid-configuration` URL | Resolves `jwks_uri` & verifies issuer match |
| `INSTITUTIONAL_IDP_JWKS_URL` / `_JSON` | Direct JWKS endpoint or pinned test JWKS | HTTP(S) only; caches up to `300s`, refreshes on unknown `kid` |
| `INSTITUTIONAL_IDP_REQUIRED` | Fail-closed startup guard | When `true`, app boot fails if discovery/JWKS unconfigured |
| `OIDC_REQUIRE_MFA` | Enforce MFA claims (`amr`/`acr`/`cognito:mfa`) | Recommended `true` for clinical/admin production SaaS |
| `ALLOW_LOCAL_PASSWORD_AUTH` | Controls `/api/v1/auth/login` | Keep `true` for local dev tests; set `false` for OIDC-only SSO tenants |

## 2. Token Validation & Session Controls
- **Algorithm Allowlist:** Accepts only `RS256`, `RS384`, `RS512`, `ES256`, `ES384`. Rejects `none` and symmetric `HS256` tokens (`401`).
- **OIDC Exchange (`POST /api/v1/auth/oidc/exchange`):** Validates upstream OIDC JWT via [`InstitutionalIdPValidator`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/intelligence/security/idp_validator.py), maps `oidc_subject`/`email` strictly against active `public.users` records, rejects organization claim mismatches (`403`), logs `OIDC_LOGIN_SUCCESS` into the tamper-evident audit chain, and issues local MediVora session tokens with `iat`/`issued_at_ts`/`jti`.
- **Refresh Rotation & Reuse Detection (`POST /api/v1/auth/refresh`):** Revokes each consumed refresh `jti` atomically before minting a new token pair. If a previously rotated refresh token is replayed, MediVora detects compromise, advances `User.session_revoked_after = now()`, logs `REFRESH_TOKEN_REUSE_DETECTED`, and invalidates all active tokens for that user.
- **Global Revocation (`POST /api/v1/auth/logout-all`):** Revokes current token `jti` and sets `User.session_revoked_after = now()`, immediately blocking concurrent devices (`401`).
- **Brute-Force Protection:** `HybridRedisAuthRateLimiter` uses Redis atomic `INCR`/`EXPIRE` when Redis readiness is enabled, with an isolated thread-safe sliding-window fallback for local dev/tests.

> [!NOTE]
> Live AWS Cognito federation is configured in Terraform and tested locally against a standard RS256 OIDC discovery + JWKS provider; live AWS Cognito runtime verification awaits authorized cloud provisioning.
