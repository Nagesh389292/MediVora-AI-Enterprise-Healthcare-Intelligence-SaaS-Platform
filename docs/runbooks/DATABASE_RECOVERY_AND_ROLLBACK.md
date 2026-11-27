# MediVora AI — Database Recovery & Deployment Rollback Runbook

## 1. Controlled Alembic Schema Rollback
1. **Verify target migration state** (using `MIGRATION_DATABASE_URL`, never `medivora_app`):
   ```bash
   alembic -c backend/alembic.ini current
   alembic -c backend/alembic.ini history
   ```
2. **Pre-rollback safety snapshot** before any schema downgrade:
   - **Docker Compose**:
     ```bash
     docker compose -f docker-compose.prod.yml exec postgres pg_dump -U "$POSTGRES_ADMIN_USER" -Fc "$POSTGRES_DB" > backup_pre_rollback.dump
     ```
   - **AWS RDS**: Trigger manual snapshot via `aws rds create-db-snapshot`.
3. **Execute controlled downgrade** (for example, rolling back Phase 6A `9e4f2d1c8b0a` to `8d2e1c9b3a4f`):
   ```bash
   alembic -c backend/alembic.ini downgrade 8d2e1c9b3a4f
   ```

## 2. Application Deployment Rollback
- **Docker Compose**:
  1. Pin previous immutable image tag in `.env.production` (or roll back `git checkout <tag>`).
  2. Recreate containers without wiping `pgdata_prod`:
     ```bash
     docker compose --env-file .env.production -f docker-compose.prod.yml up -d --no-deps backend worker frontend
     ```
  3. Confirm `curl -sf http://localhost:8080/health/ready` returns `200 OK`.
- **AWS ECS Fargate**:
  1. Re-point ECS Service to previous verified Task Definition revision:
     ```bash
     aws ecs update-service --cluster medivora-prod-cluster --service medivora-prod-backend-svc --task-definition medivora-prod-backend:<PREVIOUS_REV>
     ```
  2. Verify ALB target group reports healthy on `/health/ready` (`HTTP 200`).

## 3. PostgreSQL Backup & Point-in-Time Recovery (PITR)
- **Logical Backup & Verification Drill (Docker)**:
  ```bash
  docker compose -f docker-compose.prod.yml exec -T postgres pg_dump -U "$POSTGRES_ADMIN_USER" -Fc "$POSTGRES_DB" > medivora_backup.dump
  # Restore into clean scratch verification database:
  docker compose -f docker-compose.prod.yml exec -T postgres pg_restore -U "$POSTGRES_ADMIN_USER" -d postgres --create --clean --if-exists < medivora_backup.dump
  ```
- **AWS RDS Point-in-Time Recovery**:
  - `portfolio_demo` retains **7 days** of automated backups; `enterprise_ha` retains **35 days**.
  - Restore to a specific second via `aws rds restore-db-instance-to-point-in-time` into `medivora-<env>-db-subnets`, verify schema/records (`alembic current` + `ml_model_versions` SHA digests), then swap RDS endpoint in Secrets Manager (`app-secrets` & `migration-secrets`) and recycle ECS tasks cleanly.
