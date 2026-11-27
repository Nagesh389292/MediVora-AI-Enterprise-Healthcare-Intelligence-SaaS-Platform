# MediVora AI — Environment & Pool Configuration Reference

## 1. Runtime Environment Variables
| Variable | Required in Prod | Description & Validation Rules |
|---|---|---|
| `ENVIRONMENT` | Yes | Must be `production` in deployed stacks; triggers fail-closed `validate_phase5_production_security()` at startup. |
| `SECRET_KEY` | Yes | `>= 32` random chars for HS256 user session JWTs; rejects all repository placeholders. |
| `DATABASE_URL` | Yes | Authoritative `postgresql+asyncpg://medivora_app:<pass>@<host>:<port>/medivora_db`. SQLite & privileged roles (`medivora`, `postgres`, `medivora_deployer`) are blocked in production. |
| `MIGRATION_DATABASE_URL` | Migrate Job Only | `postgresql+asyncpg://medivora_deployer:<pass>@<host>:<port>/medivora_db`; NEVER mounted into `backend` or `worker`. |
| `DB_POOL_SIZE` | Recommended (`5–10`) | Per-worker SQLAlchemy persistent pool connections. |
| `DB_MAX_OVERFLOW` | Recommended (`5–15`) | Per-worker burst overflow connections. |
| `DB_POOL_RECYCLE_SECONDS` | Recommended (`1800`) | Recycles idle TCP sockets before cloud firewall/RDS idle timeouts. |
| `WEB_CONCURRENCY` | Recommended (`2`) | Number of Uvicorn worker processes per backend container. |
| `GOVERNANCE_ASSERTION_SIGNING_KEY_ID` | Yes | Key ID matching active row in `auth_governance.signing_keys`. |
| `GOVERNANCE_ASSERTION_SIGNING_SECRET` | Yes | `>= 32` bytes HMAC secret shared strictly with authorized governance authority. |
| `FEATURE_SNAPSHOT_ENCRYPTION_KEY_B64` | Yes | Base64-encoded 32-byte AES-256-GCM key (`len == 44`). Rejects dev placeholder in production. |
| `INSTITUTIONAL_IDP_ISSUER` / `JWKS_URL` / `REQUIRED` | Staging/Prod OIDC | OIDC issuer + HTTPS JWKS URL; set `INSTITUTIONAL_IDP_REQUIRED=true` when enterprise Cognito/IdP tokens are mandatory. |
| `REDIS_HOST` / `REDIS_PORT` / `REDIS_PASSWORD` | Prod HA | Internal Redis coordinates. Set `REQUIRE_REDIS_READINESS=true` to gate `/health/ready` on live Redis PING. |

## 2. Database Connection Budget Calculations
PostgreSQL `max_connections` on small RDS instances (e.g., `db.t4g.micro` with ~1 GB RAM) is typically **~85–112** (`LEAST({DBInstanceClassMemory/9531392}, 5000)`).

Formula per ECS service footprint:
$$\text{Max App Connections} = N_{\text{backend tasks}} \times \text{WEB\_CONCURRENCY} \times (\text{DB\_POOL\_SIZE} + \text{DB\_MAX\_OVERFLOW}) + N_{\text{worker tasks}} \times (\text{DB\_POOL\_SIZE} + \text{DB\_MAX\_OVERFLOW})$$

| Deployment Profile | RDS Instance | Approx `max_connections` | Backend Tasks x Workers | Worker Tasks | Configured Pool (`size` / `overflow`) | Worst-Case App Connections | Admin Reserve |
|---|---|---|---|---|---|---|---|
| `docker-compose.prod.yml` (Local) | Postgres 16 container | 100 | 1 x 2 | 1 x 1 | 10 + 15 | 75 max (normal: 30) | 25 |
| `portfolio_demo` (AWS `dev`) | `db.t4g.micro` | ~112 | 1 x 2 | 1 x 1 | 5 + 5 | **30 max** (normal: 15) | >80 free |
| `enterprise_ha` (AWS `prod`) | `db.t4g.medium` Multi-AZ | ~420 | 6 x 2 (max autoscale) | 1 x 1 | 10 + 10 | **260 max** (normal: 130) | >160 free |

Keep total worst-case pooled connections at least **25 connections below** RDS `max_connections` to guarantee administrative, migration, and backup headroom.
