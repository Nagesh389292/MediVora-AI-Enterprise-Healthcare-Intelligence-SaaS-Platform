# MediVora AI — Known Limitations & Scope Register (`v1.7.0-local.1`)

> **Transparency Principle:** MediVora AI `v1.7.0-local.1` is an engineering portfolio and local validation release. All limitations, carry-forward scanner advisories, synthetic boundaries, and deferred cloud/regulatory steps are recorded explicitly below without omission.

---

## 1. Clinical, Data & Regulatory Boundaries

| Area | Current State (`v1.7.0-local.1`) | Limitation / Required Future Work |
|---|---|---|
| **Synthetic EHR Cohort** | Trained and validated solely on local Synthea synthetic data (`283` patients, `1,841` inpatient discharges; `SYNTHETIC_WORKFLOW_VALIDATION_ONLY`). | Metrics validate pipeline integrity and governance mechanics only—**not** real-world clinical efficacy. Prospective multi-site clinical validation is deferred. |
| **Low-Prevalence Deterioration Calibration** | `30D_SEVERE_DETERIORATION` has `41` positive events (`2.77%` holdout prevalence). At fixed threshold `0.45`, holdout sensitivity is `0.0000`; OOF threshold `0.03` yields `0.7273` sensitivity with `0.0714` PPV (`v1.1.0`). | Site-specific recalibration and operating threshold tuning on real clinical cohorts are mandatory before any clinical pilot. |
| **Demographic Subgroup Gaps & Missing EHR Field** | `v1.1.0` Readmission exhibits a `0.2906` male-vs-female AUROC gap and `ECE > 0.08` across `age_65_plus`, `female`, and `male` slices. `patients` ORM does not store `race`/`ethnicity` (`ATTRIBUTE_NOT_COLLECTED`). | Multi-site equity recalibration and governed demographic schema extension are required prior to production clinical deployment. |
| **Regulatory & Compliance Authorization** | Engineering controls implemented (RLS, Argon2id, AES-256-GCM, audit hash chains, consent gates). | **Not** HIPAA-certified, SOC 2-attested, or SaMD-cleared. Formal external legal/clinical/regulatory authorization is deferred. |
| **ABDM & Terminology Licensing** | `ABDM_MODE="SYNTHETIC_READINESS_ONLY"`; ships a curated subset of LOINC, SNOMED CT, and ICD-10 reference codes. | No live NHA ABDM sandbox/production gateway or hospital MLLP/HIE connectivity. Bulk SNOMED CT distribution requires an institutional SNOMED International / NRC India license. |

---

## 2. Container, Static & Dynamic Security Open Items

| Scanner / Target | Verified Count | Root Cause & Compensating Controls |
|---|---|---|
| **Trivy — Backend & Worker Images (`1.7.0-dev`)** | `0` CRITICAL, **`53` HIGH** (`0` Python-pkg CVEs) | All `53` HIGH findings originate in Debian 13.8 (`trixie`) upstream `apt` OS packages (`util-linux`, `krb5`, `gnutls`, `systemd`) where `FixedVersion=None`. Mitigated via non-root `UID 10001`, `read_only: true`, `cap_drop: ALL`, `no-new-privileges: true`, `/tmp` tmpfs, purged `pip`/`setuptools`/`wheel`, and internal-only bridge network. Future remediation: migrate to Chainguard/Distroless after full `libpq5`/`libgomp1`/ML regression. |
| **Trivy — Frontend Image (`1.7.0-dev`)** | `0` CRITICAL, `0` HIGH | Upgraded to `nginxinc/nginx-unprivileged` on Alpine `3.23.4` (`1,279` Syft components). |
| **Terraform IaC (`trivy config`)** | **`16` advisories** (`0` CRIT, `6` HIGH, `0` MED, `10` LOW) | Intentional/AWS-constrained findings: `3` HIGH `AWS-0053` (public ALB entrypoint fronted by AWS WAFv2), `3` HIGH `AWS-0132` (CloudFront log bucket requires AES256 because AWS `logdelivery` rejects SSE-KMS), `10` LOW `AWS-0089` (recursive access-log sink buckets). Validated offline via `tflint`/`terraform validate`; **unprovisioned in AWS**. |
| **OWASP ZAP Baseline DAST** | **`3` warnings** (`2` MED, `1` INFO, `0` LOW) | `10055` (CSP `style-src unsafe-inline` required by Tailwind CSS / Recharts dynamic SVG styles), `10109` (informational SPA detection), `90003` (fallback routing on `robots.txt`/`sitemap.xml`; actual JS/CSS chunks carry SHA-384 SRI hashes). |

---

## 3. Infrastructure, CI/CD, Billing & Scale Limitations

1. **Zero Cloud Provisioning (`₹0` AWS Spend):**
   - `infrastructure/terraform/` defines `12` modular AWS Terraform modules (`ecr`, `ecs`, `frontend`, `identity`, `kms`, `messaging`, `monitoring`, `networking`, `rds`, `security`, `stack`, `storage`) with `portfolio_demo` and `enterprise_ha` cost profiles, **none** of which have been applied via `terraform apply`.
   - `ArtifactStore` S3 integration and remote MLflow URIs are implemented in Python and configurable via env vars, but local release runs against the local `ml/registry/` directory and local MLflow container.
2. **Hosted CI/CD & Remote OCI Signing Pending:**
   - All `8` SHA-pinned GitHub Actions workflows (including `release-candidate.yml` Cosign keyless OIDC signing and `deploy-cd.yml` AWS OIDC deployment) were validated locally, not yet executed on hosted GitHub Actions runners or pushed to an external OCI registry.
3. **Mock & Sandbox Billing Only:**
   - Local deployments use `MockBillingProvider`. `StripeSandboxAdapter` explicitly raises `ValueError` on `sk_live_*` keys. No real payment gateway webhooks, tax compliance, or PCI merchant processing are active.
4. **Local Performance vs. Cloud Scale:**
   - Phase 6H load testing (`scripts/load_test_phase6h.py`) ran on a single Windows 11 laptop (`20` logical processors, `15.71 GB` RAM) against a single-worker Uvicorn process (`127.0.0.1:18000`) backed by local SQLite (`medivora.db`): peaking at **`70.5 RPS`** (`0.00%` error rate, `p95 = 424.6 ms` under `5 -> 12 -> 20 VU` stress). Distributed multi-task ECS + RDS PostgreSQL load testing remains pending until cloud provisioning.
5. **Email / Notification Delivery:**
   - `EMAIL_PROVIDER` defaults to `unconfigured` in local compose; patient/caregiver notification jobs persist and transition cleanly in the worker without dispatching live external SMTP/SMS messages.
