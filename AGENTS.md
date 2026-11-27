# MediVora AI — Permanent Engineering & Multi-Agent Execution Rules

## Strategy: Coordinated Multi-Agent Parallel Execution + Enterprise Quality
Maintain full enterprise security, clinical governance, and code standards while minimizing wall-clock execution time, AI credit consumption, redundant analysis, and repeated verification through **one Master Orchestrator + up to 4 scoped Specialist Agents** (Phases 6C through 8).

## Multi-Agent Parallel Execution Protocol
1. **Master Orchestrator Discipline:** Inspect repo status once, recover existing task/report artifacts, build a dependency graph, assign **exclusive file ownership**, resolve shared API/DB contracts, integrate changes, and run the single final acceptance gate. Never repeat specialist verification unnecessarily.
2. **Scoped Specialist Lanes (Only Spawn Needed Agents):**
   - **Agent 1 (Backend & DB):** Backend code, Alembic migrations, isolated unit/integration tests (Phase 6D+ ML/model registry, Phase 6E FHIR/ETL).
   - **Agent 2 (Frontend & Playwright):** Frontend UI, Playwright specs/fixtures, `npm run lint` & `build`, targeted retry before full-suite run.
   - **Agent 3 (Security & DevSecOps):** Docker, Terraform, Trivy/Semgrep/Gitleaks/Bandit/OWASP ZAP, fail-closed startup & live-container checks.
   - **Agent 4 (QA & Documentation):** Coverage gap analysis, doc accuracy audit, readiness matrices, honest separation of verified controls vs unprovisioned/external gates.
3. **Parallel Safety & DB Isolation:**
   - Never allow multiple agents to mutate shared DBs (`medivora_test_db`, `medivora_e2e_db`) concurrently. Use isolated per-test SQLite/schema fixtures or dedicated worktrees for parallel development; serialize shared PostgreSQL regression/E2E gates.
   - Never make concurrent edits to the same config, migration, or doc files.

## Permanent Efficiency & Quality Rules
4. **Reuse Valid Evidence:** Inspect existing task logs, git state, and verification reports before re-running unaffected steps. Do not repeat passing checks unless relevant inputs changed or evidence expired.
5. **Read Targeted Context & Batch Safely:** Read only required line ranges; batch independent edits/reads concurrently; maintain Docker BuildKit & scanner (`trivy_cache`, Terraform) caches. Use UTF-8 output (`cmd /c "... > file"` or Python writes) rather than PowerShell `>` redirection for JSON artifacts.
6. **No Polling Loops or Bloat:** Use reactive completion wakeups (`invoke_subagent` / background notifications / `TimerCondition`). Never add unapproved frameworks or scope outside the roadmap.
7. **Non-Negotiable Quality & Safety Gates:**
   - Maintain **85%+** backend code coverage target across release gates; flag any coverage shortfall explicitly as a release blocker/debt.
   - Never weaken assertions, skip failing tests, or suppress scanner findings just to force a green report.
   - Never fabricate test results, AWS deployments, or compliance certifications; separate locally verified controls from unprovisioned AWS services and external clinical/legal approvals.
   - Preserve `SYNTHETIC_WORKFLOW_VALIDATION_ONLY` and never activate predictive models for live patient care.
   - Never execute `terraform apply` or provision billable AWS resources without explicit user authorization.
8. **Checkpoint Discipline:** Stop at phase acceptance checkpoints with agent assignments, actual completed work, verified test/scan results, remaining blockers/debt, measured timing/coverage, and the recommended next action.
