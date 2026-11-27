# MediVora AI — Production Docker Deployment Guide

This guide covers building, running, verifying, and tearing down the multi-container production stack defined in [`docker-compose.prod.yml`](../../docker-compose.prod.yml).

## 1. Container Topology
| Service | Image / Dockerfile | Runtime User | Security & Resource Hardening |
|---|---|---|---|
| `postgres` | `postgres:16.6-alpine` | `postgres` (container internal) | Persistent volume `pgdata_prod`, internal network only (no host port exposure), `pg_isready` healthcheck, 2 vCPU / 1 GB limit |
| `redis` | `redis:7.4-alpine` | `redis` | `--requirepass` + AOF persistence, internal network only, `redis-cli ping` healthcheck |
| `migrate` | [`backend.Dockerfile`](../../infrastructure/docker/backend.Dockerfile) | UID `10001` (`medivora`) | Runs once (`restart: "no"`): provisions least-privilege `medivora_app` / `medivora_deployer`, runs `alembic upgrade head`, registers HMAC signing key |
| `backend` | [`backend.Dockerfile`](../../infrastructure/docker/backend.Dockerfile) | UID `10001` (`medivora`) | Read-only root filesystem (`tmpfs: /tmp`), `no-new-privileges:true`, fail-closed production startup checks, Uvicorn workers, `/health/ready` healthcheck |
| `worker` | [`worker.Dockerfile`](../../infrastructure/docker/worker.Dockerfile) | UID `10001` (`medivora`) | Read-only root filesystem, `no-new-privileges:true`, runs `app.workers.notification_runner` with graceful `SIGTERM` shutdown |
| `frontend` | [`frontend.Dockerfile`](../../infrastructure/docker/frontend.Dockerfile) | UID `101` (`nginx-unprivileged`) | Multi-stage Vite build -> hardened Nginx (`8080`), security headers, `/api/` upstream reverse proxy, read-only rootfs |

## 2. Configuration Setup
1. Copy `.env.production.example` to `.env.production` (kept out of Git via `.gitignore`):
   ```bash
   cp .env.production.example .env.production
   ```
2. Generate cryptographically strong secrets (32+ bytes):
   - `SECRET_KEY` (64+ hex chars)
   - `GOVERNANCE_ASSERTION_SIGNING_SECRET` (32+ chars)
   - `FEATURE_SNAPSHOT_ENCRYPTION_KEY_B64` (`python -c "import os,base64; print(base64.b64encode(os.urandom(32)).decode())"`)
   - Separate strong passwords for `POSTGRES_ADMIN_PASSWORD`, `MEDIVORA_DEPLOYER_PASSWORD`, `MEDIVORA_APP_PASSWORD`, and `REDIS_PASSWORD`.
3. Note: SQLite is explicitly blocked when `ENVIRONMENT=production`. Missing or weak secrets abort startup cleanly (fail closed).

## 3. Starting the Production Stack
```bash
docker compose --env-file .env.production -f docker-compose.prod.yml build
docker compose --env-file .env.production -f docker-compose.prod.yml up -d
```

### Opt-In Synthetic Demo Data Initialization
Synthetic demo data (`Apollo Hospital Systems (Demo Org)`, 300-bed simulator, and `SYNTHETIC_WORKFLOW_VALIDATION_ONLY` ML registry) NEVER seeds automatically. Run only for demonstrations:
```bash
ALLOW_SYNTHETIC_DEMO_SEED=true docker compose --env-file .env.production -f docker-compose.prod.yml --profile synthetic-seed run --rm synthetic-seed
```

## 4. Verification & Teardown
- Check service health:
  ```bash
  docker compose -f docker-compose.prod.yml ps
  curl -sf http://localhost:8080/nginx-health
  curl -sf http://localhost:8080/health/ready
  ```
- Stop containers while retaining database persistence (`pgdata_prod`):
  ```bash
  docker compose -f docker-compose.prod.yml down
  ```
- Complete teardown including volumes (destructive):
  ```bash
  docker compose -f docker-compose.prod.yml down -v
  ```
