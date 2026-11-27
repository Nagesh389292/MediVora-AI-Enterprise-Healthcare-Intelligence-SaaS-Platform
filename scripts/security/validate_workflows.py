"""
GitHub Actions Workflow YAML, SHA-Pinning & Least-Privilege Validator (Phase 6F).

Validates every `.github/workflows/*.yml` file locally:
  1. Valid YAML syntax.
  2. Explicit `permissions` block (top-level or per-job).
  3. `concurrency` group defined on non-reusable caller workflows.
  4. All third-party `uses:` references pinned to full 40-char hexadecimal commit SHAs.
  5. No static AWS access keys or raw secrets embedded in workflow YAML.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

import yaml

SHA_PIN_RE = re.compile(r"^[^@]+@[0-9a-f]{40}$")
STATIC_AWS_KEY_RE = re.compile(r"AKIA[0-9A-Z]{16}")


def _extract_uses_refs(obj: Any) -> List[str]:
    refs: List[str] = []
    if isinstance(obj, dict):
        for key, val in obj.items():
            if key == "uses" and isinstance(val, str):
                refs.append(val.strip())
            else:
                refs.extend(_extract_uses_refs(val))
    elif isinstance(obj, list):
        for item in obj:
            refs.extend(_extract_uses_refs(item))
    return refs


def validate_workflows(workflows_dir: Path) -> Dict[str, Any]:
    files = sorted(list(workflows_dir.glob("*.yml")) + list(workflows_dir.glob("*.yaml")))
    if not files:
        raise RuntimeError(f"No workflow YAML files found in {workflows_dir}")

    results: List[Dict[str, Any]] = []
    errors: List[str] = []

    for wf_path in files:
        raw_text = wf_path.read_text(encoding="utf-8")
        if STATIC_AWS_KEY_RE.search(raw_text):
            errors.append(f"{wf_path.name}: Detected static AWS key pattern.")

        doc = yaml.safe_load(raw_text)
        if not isinstance(doc, dict):
            errors.append(f"{wf_path.name}: Root YAML document must be a mapping.")
            continue

        # YAML 1.1 parses `on:` as boolean True
        triggers = doc.get("on") if "on" in doc else doc.get(True)
        if not triggers:
            errors.append(f"{wf_path.name}: Missing workflow 'on' trigger block.")

        jobs = doc.get("jobs")
        if not isinstance(jobs, dict) or not jobs:
            errors.append(f"{wf_path.name}: Missing or empty 'jobs' mapping.")
            continue

        is_reusable = isinstance(triggers, dict) and "workflow_call" in triggers
        if not is_reusable and "concurrency" not in doc:
            errors.append(f"{wf_path.name}: Caller workflow missing top-level 'concurrency' block.")

        has_top_perms = isinstance(doc.get("permissions"), dict)
        for job_id, job_def in jobs.items():
            if not isinstance(job_def, dict):
                errors.append(f"{wf_path.name}:{job_id}: Job definition must be a mapping.")
                continue
            if not has_top_perms and not isinstance(job_def.get("permissions"), dict):
                errors.append(f"{wf_path.name}:{job_id}: Missing explicit 'permissions' block.")

        uses_refs = _extract_uses_refs(doc)
        unpinned: List[str] = []
        for ref in uses_refs:
            if ref.startswith("./"):
                continue
            if not SHA_PIN_RE.match(ref):
                unpinned.append(ref)
                errors.append(f"{wf_path.name}: Unpinned third-party action '{ref}' (40-char SHA required).")

        results.append(
            {
                "file": wf_path.name,
                "is_reusable": is_reusable,
                "job_count": len(jobs),
                "uses_count": len(uses_refs),
                "unpinned_actions": unpinned,
                "valid": len(unpinned) == 0,
            }
        )

    return {
        "workflows_checked": len(files),
        "valid": len(errors) == 0,
        "errors": errors,
        "details": results,
    }


def main() -> int:
    repo_root = Path(__file__).resolve().parents[2]
    wf_dir = repo_root / ".github" / "workflows"
    summary = validate_workflows(wf_dir)
    print(json.dumps(summary, indent=2))
    return 0 if summary["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
