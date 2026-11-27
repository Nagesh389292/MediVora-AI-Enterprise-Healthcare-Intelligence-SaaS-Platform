"""
Deterministic Consent History Reconciliation & Ambiguity Detector (Phase 4A.1).

Strictly READ-ONLY inspection script that:
1. Inspects every existing (organization_id, patient_id, consent_type) group in
   `patient_consent_records` (and active `caregiver_authorizations` lacking a
   `CAREGIVER_ACCESS` consent row).
2. Computes Phase 3.1 effective consent (`ORDER BY granted_at DESC`) and compares
   it against the deterministic Phase 4A `ROW_NUMBER()` backfill derivation
   (`ORDER BY COALESCE(revoked_at, granted_at) ASC, granted_at ASC, id ASC`).
3. Flags any ambiguous legacy histories (timestamp ties, interleaved grant/revoke
   reversals, mutated `granted=TRUE AND revoked_at IS NOT NULL` rows, NULL
   flags/timestamps, `granted=FALSE AND revoked_at IS NULL` anomalies, or
   active `CaregiverAuthorization` rows without a `CAREGIVER_ACCESS` consent)
   for human review rather than silently reinterpreting them.
4. When run post-migration (after `effective_seq` and `event_action` exist),
   verifies persisted columns match the deterministic window calculation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import defaultdict
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import psycopg2
from psycopg2.extras import RealDictCursor


_EPOCH_MIN = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _norm_dt(val: Optional[datetime]) -> datetime:
    if val is None:
        return _EPOCH_MIN
    if val.tzinfo is None:
        return val.replace(tzinfo=timezone.utc)
    return val.astimezone(timezone.utc)


def _normalize_sync_dsn(database_url: str) -> str:
    if database_url.startswith("postgresql+asyncpg://"):
        return "postgresql://" + database_url[len("postgresql+asyncpg://") :]
    return database_url


@dataclass
class ConsentGroupReport:
    organization_id: str
    patient_id: str
    consent_type: str
    row_count: int
    phase3_effective_granted: Optional[bool]
    phase3_tie_ambiguity: bool
    phase4_simulated_action: str
    phase4_simulated_granted: bool
    persisted_phase4_granted: Optional[bool]
    semantic_change_detected: bool
    ambiguity_reasons: List[str]
    row_ids: List[str]


def _phase3_is_granted(row: Dict[str, Any]) -> bool:
    """Matches Phase 3.1 deps.py / access_helpers.py / list_consents semantics."""
    return bool(row["granted"]) and row["revoked_at"] is None


def _phase4_derived_action(row: Dict[str, Any]) -> str:
    """Fail-closed Phase 4A derivation: GRANT only when granted IS TRUE and revoked_at IS NULL."""
    if row["granted"] is True and row["revoked_at"] is None:
        return "GRANT"
    return "REVOKE"


def analyze_consent_history(dsn: str) -> Dict[str, Any]:
    conn = psycopg2.connect(dsn, options="-c default_transaction_read_only=on")
    conn.set_session(readonly=True, autocommit=True)
    cur = conn.cursor(cursor_factory=RealDictCursor)

    try:
        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'patient_consent_records';
            """
        )
        cols = {r["column_name"] for r in cur.fetchall()}
        has_phase4_cols = {"effective_seq", "event_action"}.issubset(cols)

        if has_phase4_cols:
            cur.execute(
                """
                SELECT id, organization_id, patient_id, consent_type, granted, granted_at, revoked_at, effective_seq, event_action
                FROM patient_consent_records
                ORDER BY organization_id, patient_id, consent_type, id;
                """
            )
        else:
            cur.execute(
                """
                SELECT id, organization_id, patient_id, consent_type, granted, granted_at, revoked_at
                FROM patient_consent_records
                ORDER BY organization_id, patient_id, consent_type, id;
                """
            )
        rows = [dict(r) for r in cur.fetchall()]

        # Also inspect active caregiver_authorizations that lack any CAREGIVER_ACCESS consent row
        cur.execute(
            """
            SELECT DISTINCT ca.organization_id, ca.patient_id
            FROM caregiver_authorizations ca
            WHERE ca.is_active IS TRUE
              AND ca.revoked_at IS NULL
              AND NOT EXISTS (
                  SELECT 1
                  FROM patient_consent_records pcr
                  WHERE pcr.organization_id = ca.organization_id
                    AND pcr.patient_id = ca.patient_id
                    AND pcr.consent_type = 'CAREGIVER_ACCESS'
              )
            ORDER BY ca.organization_id, ca.patient_id;
            """
        )
        unconsented_active_caregivers = [dict(r) for r in cur.fetchall()]
    finally:
        cur.close()
        conn.close()

    result = evaluate_consent_history_records(
        rows=rows,
        unconsented_active_caregivers=unconsented_active_caregivers,
        has_phase4_cols=has_phase4_cols,
    )
    db_name = urlparse(dsn).path.lstrip("/")
    result["database"] = db_name
    return result


def evaluate_consent_history_records(
    rows: Sequence[Dict[str, Any]],
    unconsented_active_caregivers: Sequence[Dict[str, Any]],
    has_phase4_cols: bool = False,
) -> Dict[str, Any]:
    """Pure deterministic evaluation of consent history records and active caregiver alignment."""
    groups: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[(str(row["organization_id"]), str(row["patient_id"]), str(row["consent_type"]))].append(row)

    group_reports: List[ConsentGroupReport] = []
    flagged_groups: List[ConsentGroupReport] = []
    canonical_flagged_rows: List[Dict[str, Any]] = []
    canonical_flagged_groups: List[Dict[str, Any]] = []

    for (org_id, patient_id, consent_type), group_rows in sorted(groups.items()):
        ambiguities: List[str] = []

        # 1. Inspect malformed/mutated individual rows
        for r in sorted(group_rows, key=lambda x: str(x["id"])):
            row_reasons: List[str] = []
            if r.get("granted") is None:
                ambiguities.append(f"NULL_GRANTED_FLAG:{r['id']}")
                row_reasons.append("NULL_GRANTED_FLAG")
            if r.get("granted_at") is None:
                ambiguities.append(f"NULL_GRANTED_AT:{r['id']}")
                row_reasons.append("NULL_GRANTED_AT")
            if r.get("granted") is True and r.get("revoked_at") is not None:
                ambiguities.append(f"LEGACY_MUTATED_REVOKED_GRANT:{r['id']}")
                row_reasons.append("LEGACY_MUTATED_REVOKED_GRANT")
            if r.get("granted") is False and r.get("revoked_at") is None:
                ambiguities.append(f"FALSE_GRANT_MISSING_REVOKED_AT:{r['id']}")
                row_reasons.append("FALSE_GRANT_MISSING_REVOKED_AT")
            if row_reasons:
                canonical_flagged_rows.append(
                    {
                        "id": str(r["id"]),
                        "organization_id": str(org_id),
                        "patient_id": str(patient_id),
                        "consent_type": str(consent_type),
                        "reasons": sorted(row_reasons),
                    }
                )

        # 2. Check timestamp ties under both Phase 3 (granted_at) and Phase 4 (COALESCE(revoked_at, granted_at))
        p3_sorted = sorted(
            group_rows,
            key=lambda r: (r.get("granted_at") is not None, _norm_dt(r.get("granted_at")), r["id"]),
            reverse=True,
        )
        p3_top_ts = p3_sorted[0].get("granted_at")
        p3_tied_top = [r for r in p3_sorted if r.get("granted_at") == p3_top_ts]
        p3_tie_ambiguity = len(p3_tied_top) > 1 and len({_phase3_is_granted(r) for r in p3_tied_top}) > 1
        if p3_tie_ambiguity:
            ambiguities.append("PHASE3_TOP_TIMESTAMP_TIE_WITH_CONFLICTING_STATES")

        p4_ordered = sorted(
            group_rows,
            key=lambda r: (
                (r.get("revoked_at") or r.get("granted_at")) is None,
                _norm_dt(r.get("revoked_at") or r.get("granted_at")),
                r.get("granted_at") is None,
                _norm_dt(r.get("granted_at")),
                r["id"],
            ),
        )
        p4_top_ts = p4_ordered[-1].get("revoked_at") or p4_ordered[-1].get("granted_at")
        p4_tied_top = [r for r in p4_ordered if (r.get("revoked_at") or r.get("granted_at")) == p4_top_ts]
        p4_tie_ambiguity = len(p4_tied_top) > 1 and len({_phase4_derived_action(r) for r in p4_tied_top}) > 1
        if p4_tie_ambiguity:
            ambiguities.append("PHASE4_TOP_TIMESTAMP_TIE_RESOLVED_BY_ID_ASC")

        # 3. Phase 3 effective state vs Phase 4 simulated effective state
        p3_effective = _phase3_is_granted(p3_sorted[0])
        p4_winner = p4_ordered[-1]
        p4_sim_action = _phase4_derived_action(p4_winner)
        p4_sim_granted = p4_sim_action == "GRANT"

        semantic_change = p3_effective != p4_sim_granted
        if semantic_change:
            ambiguities.append(
                f"EFFECTIVE_STATE_CHANGED(phase3={p3_effective},phase4={p4_sim_granted})"
            )
        if semantic_change or p3_tie_ambiguity or p4_tie_ambiguity:
            canonical_flagged_groups.append(
                {
                    "organization_id": str(org_id),
                    "patient_id": str(patient_id),
                    "consent_type": str(consent_type),
                    "semantic_flip": bool(semantic_change),
                    "top_ts_tie": bool(p3_tie_ambiguity or p4_tie_ambiguity),
                }
            )

        # 4. Check persisted Phase 4 columns if migration has already run
        persisted_granted: Optional[bool] = None
        if has_phase4_cols:
            for expected_seq, r in enumerate(p4_ordered, start=1):
                if r.get("effective_seq") != expected_seq:
                    ambiguities.append(f"PERSISTED_SEQ_MISMATCH:{r['id']}(got={r.get('effective_seq')},exp={expected_seq})")
                exp_act = _phase4_derived_action(r)
                if r.get("event_action") != exp_act:
                    ambiguities.append(f"PERSISTED_ACTION_MISMATCH:{r['id']}(got={r.get('event_action')},exp={exp_act})")
            persisted_top = max(
                group_rows,
                key=lambda r: (r.get("effective_seq") or 0, _norm_dt(r.get("revoked_at") or r.get("granted_at")), r["id"]),
            )
            persisted_granted = (
                persisted_top.get("event_action") == "GRANT"
                and persisted_top.get("granted") is True
                and persisted_top.get("revoked_at") is None
            )
            if persisted_granted != p4_sim_granted:
                ambiguities.append("PERSISTED_EFFECTIVE_STATE_DIFFERS_FROM_SIMULATION")

        report = ConsentGroupReport(
            organization_id=org_id,
            patient_id=patient_id,
            consent_type=consent_type,
            row_count=len(group_rows),
            phase3_effective_granted=p3_effective,
            phase3_tie_ambiguity=p3_tie_ambiguity,
            phase4_simulated_action=p4_sim_action,
            phase4_simulated_granted=p4_sim_granted,
            persisted_phase4_granted=persisted_granted,
            semantic_change_detected=semantic_change,
            ambiguity_reasons=ambiguities,
            row_ids=[r["id"] for r in p4_ordered],
        )
        group_reports.append(report)
        if ambiguities:
            flagged_groups.append(report)

    canonical_flagged_rows.sort(key=lambda r: str(r["id"]))
    canonical_flagged_groups.sort(key=lambda g: (str(g["organization_id"]), str(g["patient_id"]), str(g["consent_type"])))
    canonical_cg_pairs = sorted([str(r["organization_id"]), str(r["patient_id"])] for r in unconsented_active_caregivers)
    ambiguity_digest = hashlib.sha256(
        json.dumps(
            {
                "flagged_rows": canonical_flagged_rows,
                "flagged_groups": canonical_flagged_groups,
                "unconsented_active_caregivers": canonical_cg_pairs,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    flagged_record_ids = [r["id"] for r in canonical_flagged_rows]

    return {
        "database": "",
        "schema_has_phase4_columns": has_phase4_cols,
        "total_consent_rows": len(rows),
        "total_groups": len(group_reports),
        "flagged_group_count": len(flagged_groups),
        "flagged_record_ids": flagged_record_ids,
        "unconsented_active_caregiver_pairs_count": len(unconsented_active_caregivers),
        "unconsented_active_caregiver_pairs": list(unconsented_active_caregivers),
        "flagged_groups": [asdict(g) for g in flagged_groups],
        "ambiguity_digest": ambiguity_digest,
        "status": "REQUIRES_HUMAN_REVIEW"
        if (flagged_groups or unconsented_active_caregivers)
        else "CLEAN",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only consent backfill reconciliation check.")
    parser.add_argument(
        "--database-url",
        default=os.environ.get(
            "DATABASE_URL",
            "postgresql://medivora:medivora_secure_pass@127.0.0.1:5433/medivora_db",
        ),
    )
    parser.add_argument("--fail-on-ambiguity", action="store_true")
    parser.add_argument(
        "--write-approval-template",
        default=None,
        help="Optional output path to write an UNAPPROVED review artifact template pre-populated with "
        "live ambiguity_digest and affected record IDs (requires manual human sign-off fields).",
    )
    args = parser.parse_args()

    result = analyze_consent_history(_normalize_sync_dsn(args.database_url))
    if args.write_approval_template:
        template = {
            "approved_by": "",
            "review_ticket_id": "",
            "reviewed_at": "",
            "rationale": "",
            "acknowledged_semantics": False,
            "ambiguity_digest": result["ambiguity_digest"],
            "reviewed_record_ids": result["flagged_record_ids"],
            "reviewed_unconsented_caregivers": [
                [str(p["organization_id"]), str(p["patient_id"])]
                for p in result["unconsented_active_caregiver_pairs"]
            ],
        }
        Path(args.write_approval_template).write_text(json.dumps(template, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2, default=str))
    if args.fail_on_ambiguity and result["status"] != "CLEAN":
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
