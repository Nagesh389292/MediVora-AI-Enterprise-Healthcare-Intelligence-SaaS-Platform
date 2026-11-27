# MediVora AI — CI/CD & DevSecOps Architecture Specification (Phase 6F)

**Status:** Approved & Locally Validated  
**Execution Context:** GitHub Actions, OCI Containers, Terraform, Cosign, CycloneDX SBOM  
**Safety Boundaries:** `SYNTHETIC_WORKFLOW_VALIDATION_ONLY`, `ABDM_MODE="SYNTHETIC_READINESS_ONLY"`, no permanent cloud credentials, no unauthorized AWS provisioning.

---

## 1. Automated Release Pipeline Architecture

The MediVora AI release pipeline implements a dependency-aware, multi-stage delivery model separating fast pull-request feedback from comprehensive release verification and manual deployment promotion.

```mermaid
flowchart TD
    subgraph Pull_Request ["Pull Request Stage (Fast Feedback)"]
        PR_Trigger[Pull Request opened/synced] --> PR_Fast[pr-fast-checks.yml]
        PR_Fast --> PR_Lint[Ruff + Mypy + ESLint --max-warnings=0]
        PR_Fast --> PR_Vite[Vite Incremental Build + SRI Check]
        PR_Fast --> PR_FastTest[Fast Unit & Schema Tests]
        PR_Fast --> PR_Secret[Gitleaks Secret Scan]
        PR_Fast --> PR_IaC[Trivy IaC & TFLint Scan]
    end

    subgraph Main_Integration ["Main Branch Stage (Integration & Scans)"]
        Main_Trigger[Push to main branch] --> Main_Gate[main-integration.yml]
        Main_Gate --> Reusable_BE[_reusable-backend-qa.yml<br/>213/213 Pytest + 89.49% Cov]
        Main_Gate --> Reusable_FE[_reusable-frontend-qa.yml<br/>44/44 Playwright + A11y]
        Main_Gate --> Reusable_Sec[_reusable-security-scan.yml<br/>Semgrep + Bandit + pip/npm audit]
        Main_Gate --> Reusable_Build[_reusable-container-build-sign.yml<br/>Trivy Image Scan + CycloneDX SBOM]
    end

    subgraph Release_Candidate ["Release Candidate Stage (Immutable Digest)"]
        Tag_Trigger[Push v*.*.* tag or Manual Dispatch] --> RC_Gate[release-candidate.yml]
        RC_Gate --> Immut_Build[Build OCI Images with Docker Buildx]
        Immut_Build --> SBOM_Gen[Generate CycloneDX 1.5 JSON SBOMs]
        Immut_Build --> Cosign_Sign[Cosign Keyless OIDC Signing & Attestation]
        Immut_Build --> Manifest_Bundle[Publish Release Evidence Bundle]
    end

    subgraph Deployment_Stage ["Deployment Stage (Environment Protection & OIDC)"]
        RC_Gate --> Deploy_CD[deploy-cd.yml]
        Deploy_CD --> AWS_OIDC[GitHub OIDC Federation to AWS IAM<br/>No Static Keys]
        AWS_OIDC --> Stage_Deploy[Deploy to Staging ECS]
        Stage_Deploy --> Stage_Smoke[Automated Health & Interoperability Smoke]
        Stage_Smoke --> Manual_Appr{Manual Production Approval<br/>Separation of Duties}
        Manual_Appr -->|Approved| Prod_Migrate[Run Database Migration Gate]
        Prod_Migrate --> Prod_Deploy[Rolling ECS Production Update]
        Prod_Deploy --> Prod_Verify[Production Health & Metric Verification]
        Prod_Verify -->|Degraded| Auto_Rollback[Automated ECS Service Rollback]
    end
```

---

## 2. GitHub Actions Workflows Directory

All workflows are located in [`.github/workflows/`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/.github/workflows/) and adhere to strict enterprise hardening rules:
- **Full 40-Character Commit SHA Pinning:** Every third-party action is pinned to an immutable commit hash (e.g., `actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683`).
- **Minimal Per-Job Permissions:** Strict `permissions:` blocks (`contents: read`, `security-events: write`, `id-token: write` where needed) following least privilege.
- **Concurrency Controls:** `concurrency:` groups with `cancel-in-progress: true` prevent wasteful queue contention on PR branches.

| Workflow File | Type | Primary Responsibilities |
| :--- | :--- | :--- |
| [`_reusable-backend-qa.yml`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/.github/workflows/_reusable-backend-qa.yml) | Reusable | Python 3.13 setup, dependency caching, Ruff, Mypy, full 213-test regression, and statement coverage threshold verification (`>= 85.0%`). |
| [`_reusable-frontend-qa.yml`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/.github/workflows/_reusable-frontend-qa.yml) | Reusable | Node 22 setup, npm cache, ESLint (`--max-warnings=0`), Vite build, and 44 Playwright E2E & WCAG 2.1 AA accessibility specs. |
| [`_reusable-security-scan.yml`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/.github/workflows/_reusable-security-scan.yml) | Reusable | Bandit SAST, Semgrep rulesets, Gitleaks secret detection, `pip-audit`, and `npm audit`. |
| [`_reusable-container-build-sign.yml`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/.github/workflows/_reusable-container-build-sign.yml) | Reusable | Multi-stage Docker Buildx, Trivy vulnerability scanning, CycloneDX SBOM generation, and Cosign OIDC image signing. |
| [`pr-fast-checks.yml`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/.github/workflows/pr-fast-checks.yml) | Caller | Rapid PR validation (`< 3 minutes`): Ruff, Mypy, ESLint, Vite build, Gitleaks, fast unit tests, and Trivy IaC. |
| [`main-integration.yml`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/.github/workflows/main-integration.yml) | Caller | Post-merge integration pipeline running backend QA, frontend E2E, full security suite, and container image generation. |
| [`release-candidate.yml`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/.github/workflows/release-candidate.yml) | Caller | Tagged release build publishing immutable container digests, signed SBOMs, and cryptographic attestations. |
| [`deploy-cd.yml`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/.github/workflows/deploy-cd.yml) | Caller | Keyless AWS OIDC deployment promotion across `staging` and `production` environments with manual approval gates and rollback. |

---

## 3. GitHub OIDC Federation & Cloud Credential Elimination

Permanent AWS access keys (`AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`) are strictly prohibited in the release pipeline.

### Terraform Configuration ([`infrastructure/terraform/modules/identity/main.tf`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/infrastructure/terraform/modules/identity/main.tf))
- **OIDC Provider:** Configured for `token.actions.githubusercontent.com` with thumbprint `6938fd4d98bab03faadb97b34396831e3780aea1`.
- **IAM Role:** `medivora-github-actions-deploy` with trust policy restricted via `StringEquals` and `StringLike`:
  ```json
  {
    "Version": "2012-10-17",
    "Statement": [
      {
        "Effect": "Allow",
        "Principal": {
          "Federated": "arn:aws:iam::${account_id}:oidc-provider/token.actions.githubusercontent.com"
        },
        "Action": "sts:AssumeRoleWithWebIdentity",
        "Condition": {
          "StringEquals": {
            "token.actions.githubusercontent.com:aud": "sts.amazonaws.com"
          },
          "StringLike": {
            "token.actions.githubusercontent.com:sub": [
              "repo:${github_repo}:ref:refs/heads/main",
              "repo:${github_repo}:environment:production",
              "repo:${github_repo}:environment:staging",
              "repo:${github_repo}:ref:refs/tags/v*"
            ]
          }
        }
      }
    ]
  }
  ```
- **Scoped Permissions:** Role policy is restricted exclusively to ECR image push/pull, ECS task definition registration, ECS service updates, and `iam:PassRole` restricted to ECS task execution roles.

---

## 4. Supply Chain Security, SBOM & Provenance

1. **Subresource Integrity (SRI):**
   - Implemented in [`frontend/vite.config.ts`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/frontend/vite.config.ts) via `subresourceIntegrityPlugin`.
   - Computes SHA-384 hashes directly from final emitted asset bundles and injects `integrity="sha384-..."` and `crossorigin="anonymous"` onto `<script>` and `<link>` elements in `dist/index.html`.
2. **Software Bill of Materials (SBOM):**
   - Generated using CycloneDX specification (`v1.5`) for backend (`227` components), worker (`227` components), and frontend (`71` components).
   - Stored in release artifacts as `docs/deployment/reports/sbom_*_phase6f.cdx.json`.
3. **Cryptographic Signing (Sigstore / Cosign):**
   - Keyless container signing using GitHub Actions OIDC identity in CI/CD.
   - Offline verification validated using `cosign generate-key-pair` + `sign-blob` + `verify-blob` with zero committed private keys.

---

## 5. Scope Boundary & Verification Note

> [!NOTE]
> All eight GitHub Actions workflows in `.github/workflows/` have been verified locally using `scripts/security/validate_workflows.py` for valid YAML syntax, schema conformity, and SHA-40 action pinning (`8/8 valid`).
> Hosted GitHub Actions runner execution and AWS deployment promotion remain pending authorization of cloud environment access.
