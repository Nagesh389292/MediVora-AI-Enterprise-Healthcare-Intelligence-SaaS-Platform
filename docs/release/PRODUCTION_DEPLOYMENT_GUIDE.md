# MediVora AI — Production Deployment Guide (`v1.6.0-rc.1`)

**Release Candidate:** `v1.6.0-rc.1`  
**Operating Boundary:** `SYNTHETIC_WORKFLOW_VALIDATION_ONLY` / `ABDM_MODE="SYNTHETIC_READINESS_ONLY"`

> [!NOTE]
> This guide coordinates the existing deployment references without duplicating them. Refer to the linked guides for full command-line and IaC details.

---

## 1. Deployment Architecture & References
- **Containerized Deployment:** [DOCKER_DEPLOYMENT_GUIDE.md](file:///C:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/docs/deployment/DOCKER_DEPLOYMENT_GUIDE.md) (`docker-compose.prod.yml`)
- **Cloud Infrastructure (Terraform):** [TERRAFORM_DEPLOYMENT_GUIDE.md](file:///C:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/docs/deployment/TERRAFORM_DEPLOYMENT_GUIDE.md) and [TERRAFORM_RESOURCE_INVENTORY.md](file:///C:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/docs/deployment/TERRAFORM_RESOURCE_INVENTORY.md)
- **Environment Configuration:** [ENVIRONMENT_CONFIG_REFERENCE.md](file:///C:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/docs/deployment/ENVIRONMENT_CONFIG_REFERENCE.md)
- **CI/CD & DevSecOps:** [CICD_AND_DEVSECOPS_ARCHITECTURE.md](file:///C:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/docs/deployment/CICD_AND_DEVSECOPS_ARCHITECTURE.md)

## 2. Pre-Deployment Checklist
1. **Provision PostgreSQL 16 Roles:** Ensure `medivora_app` and `medivora_deployer` roles exist before running migrations (required by Phase 5+ migrations).
2. **Apply Database Migrations:** Run `python -m alembic -c backend/alembic.ini upgrade head` and verify head is `d4e5f6a7b8c9`.
3. **Verify Health & Tracing:** Confirm `GET /health` returns HTTP `200` and propagates `X-Correlation-ID` and W3C `traceparent` headers.
4. **Confirm Operating Boundary:** Keep `ABDM_MODE="SYNTHETIC_READINESS_ONLY"` until Phase 8 regulatory authorization is completed.
