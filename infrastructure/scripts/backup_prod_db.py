"""
MediVora AI Automated Encrypted PostgreSQL Backup Utility (Phase 6G).

Creates a SHA-256-verified, AES-256-GCM-encrypted logical schema & data backup
from PostgreSQL, emits a signed-context integrity manifest JSON (including RLS
safeguard verification), and enforces backup retention pruning.

Usage:
    python infrastructure/scripts/backup_prod_db.py --output-dir infrastructure/backups --retention-days 30
"""
from __future__ import annotations

import argparse
import asyncio
import base64
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import gzip
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse
import uuid

import asyncpg
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_ROOT = _REPO_ROOT / "backend"
for _p in (str(_REPO_ROOT), str(_BACKEND_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

logger = logging.getLogger("medivora.scripts.backup")
_MAGIC_HEADER = b"MVBK1"
_SAFE_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def assert_safe_identifier(name: str) -> str:
    if not _SAFE_IDENT_RE.match(name):
        raise BackupError(f"Unsafe SQL identifier rejected: '{name}'.")
    return name

RLS_PROTECTED_TABLES: Tuple[str, ...] = (
    "patients",
    "encounters",
    "appointments",
    "lab_orders",
    "patient_discharge_instructions",
    "treatment_cost_estimates",
    "ml_prediction_logs",
    "workforce_capacity_scenarios",
    "break_glass_access_grants",
    "patient_data_deletion_requests",
    "integration_endpoints",
    "external_identifier_mappings",
    "interoperability_message_events",
    "fhir_resource_versions",
    "terminology_mapping_records",
    "system_telemetry_events",
)

FORCE_RLS_TABLES: Tuple[str, ...] = (
    "integration_endpoints",
    "external_identifier_mappings",
    "interoperability_message_events",
    "fhir_resource_versions",
    "terminology_mapping_records",
    "system_telemetry_events",
)


class BackupError(RuntimeError):
    """Raised when backup generation, encryption, or RLS verification fails."""


def _raw_asyncpg_dsn(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


def resolve_backup_aes_key(raw_key: Optional[str] = None) -> bytes:
    """Resolve a 32-byte AES-256-GCM key from `BACKUP_ENCRYPTION_KEY`."""
    candidate = (raw_key if raw_key is not None else os.environ.get("BACKUP_ENCRYPTION_KEY", "")).strip()
    if not candidate:
        raise BackupError("BACKUP_ENCRYPTION_KEY must be configured (32-byte base64/hex or >=16-char secret).")

    # 1. Exact 64-char hex
    if len(candidate) == 64:
        try:
            decoded = bytes.fromhex(candidate)
            if len(decoded) == 32:
                return decoded
        except ValueError:
            pass

    # 2. URL-safe or standard base64 decoding to 32 bytes
    for decoder in (base64.urlsafe_b64decode, base64.b64decode):
        try:
            padded = candidate + ("=" * ((4 - len(candidate) % 4) % 4))
            decoded = decoder(padded.encode("ascii"))
            if len(decoded) == 32:
                return decoded
        except (ValueError, UnicodeEncodeError) as exc:
            logger.debug("Backup key is not base64 (%s); trying next format.", exc)

    # 3. Deterministic HKDF-SHA256 derivation for passphrase >= 16 chars
    if len(candidate) < 16:
        raise BackupError("BACKUP_ENCRYPTION_KEY passphrase must be >= 16 characters.")
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"medivora-pg-backup-salt-v1",
        info=b"medivora-backup-aes256gcm-v1",
    )
    return hkdf.derive(candidate.encode("utf-8"))


def encrypt_backup_bytes(
    raw_bytes: bytes,
    *,
    backup_id: str,
    raw_sha256: str,
    encryption_key: Optional[str] = None,
) -> bytes:
    """Encrypt compressed backup payload using AES-256-GCM bound to `(backup_id, raw_sha256)` AAD."""
    key_bytes = resolve_backup_aes_key(encryption_key)
    nonce = os.urandom(12)
    aad = f"{backup_id}:{raw_sha256}".encode("utf-8")
    ciphertext = AESGCM(key_bytes).encrypt(nonce, raw_bytes, aad)
    return _MAGIC_HEADER + nonce + ciphertext


def _encode_cell(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, datetime):
        return {"__type__": "datetime", "value": value.isoformat()}
    if isinstance(value, date):
        return {"__type__": "date", "value": value.isoformat()}
    if isinstance(value, Decimal):
        return {"__type__": "decimal", "value": str(value)}
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"__type__": "bytes", "value": base64.b64encode(bytes(value)).decode("ascii")}
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (dict, list)):
        return {"__type__": "json", "value": value}
    return str(value)


def _topological_sort_tables(tables: List[str], fk_edges: List[Tuple[str, str]]) -> List[str]:
    """Order tables so referenced parent tables precede dependent child tables."""
    deps: Dict[str, set[str]] = {t: set() for t in tables}
    for child, parent in fk_edges:
        if child in deps and parent in deps and child != parent:
            deps[child].add(parent)

    ordered: List[str] = []
    remaining = {t: set(p) for t, p in deps.items()}
    while remaining:
        ready = sorted([t for t, parents in remaining.items() if not parents])
        if not ready:
            # Break cycle deterministically
            ready = [sorted(remaining.keys())[0]]
        for tbl in ready:
            ordered.append(tbl)
            remaining.pop(tbl, None)
            for parents in remaining.values():
                parents.discard(tbl)
    return ordered


async def verify_rls_safeguards(conn: asyncpg.Connection) -> Dict[str, Any]:
    """Verify `relrowsecurity` and `tenant_isolation_policy` across all protected tables."""
    class_rows = await conn.fetch(
        """
        SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r'
          AND c.relname = ANY($1::text[])
        """,
        list(RLS_PROTECTED_TABLES),
    )
    policy_rows = await conn.fetch(
        """
        SELECT tablename, policyname, permissive
        FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = ANY($1::text[])
          AND policyname = 'tenant_isolation_policy'
        """,
        list(RLS_PROTECTED_TABLES),
    )
    class_map = {r["relname"]: dict(r) for r in class_rows}
    policy_map = {r["tablename"]: dict(r) for r in policy_rows}

    missing_rls: List[str] = []
    missing_policy: List[str] = []
    missing_force: List[str] = []
    for tbl in RLS_PROTECTED_TABLES:
        info = class_map.get(tbl)
        if not info or not info["relrowsecurity"]:
            missing_rls.append(tbl)
        pol = policy_map.get(tbl)
        if not pol:
            missing_policy.append(tbl)
        if tbl in FORCE_RLS_TABLES and (not info or not info["relforcerowsecurity"]):
            missing_force.append(tbl)

    verified = not (missing_rls or missing_policy or missing_force)
    return {
        "rls_safeguards_verified": verified,
        "checked_tables": list(RLS_PROTECTED_TABLES),
        "missing_rls": missing_rls,
        "missing_policy": missing_policy,
        "missing_force_rls": missing_force,
    }


def prune_old_backups(output_dir: Path, retention_days: int) -> List[str]:
    """Delete backup archives & manifests older than `retention_days`."""
    if retention_days <= 0 or not output_dir.exists():
        return []
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    pruned: List[str] = []
    for path in sorted(output_dir.glob("medivora_backup_*.bak.enc")):
        mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        if mtime < cutoff:
            path.unlink(missing_ok=True)
            pruned.append(path.name)
            manifest_path = Path(str(path).replace(".bak.enc", ".manifest.json"))
            if manifest_path.exists():
                manifest_path.unlink(missing_ok=True)
                pruned.append(manifest_path.name)
    return pruned


async def create_encrypted_backup(
    *,
    db_url: str,
    output_dir: Path,
    encryption_key: Optional[str] = None,
    retention_days: int = 30,
) -> Dict[str, Any]:
    """Dump PostgreSQL schema metadata + row data, encrypt with AES-256-GCM, and emit manifest."""
    output_dir.mkdir(parents=True, exist_ok=True)
    backup_id = uuid.uuid4().hex[:12]
    now_ts = datetime.now(timezone.utc)
    stamp = now_ts.strftime("%Y%m%dT%H%M%SZ")

    conn = await asyncpg.connect(_raw_asyncpg_dsn(db_url))
    try:
        rls_report = await verify_rls_safeguards(conn)
        if not rls_report["rls_safeguards_verified"]:
            raise BackupError(f"RLS safeguard verification failed before backup: {rls_report}")

        alembic_rev = await conn.fetchval("SELECT version_num FROM public.alembic_version LIMIT 1")
        tbl_rows = await conn.fetch(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
            ORDER BY table_name
            """
        )
        raw_tables = [r["table_name"] for r in tbl_rows]

        fk_rows = await conn.fetch(
            """
            SELECT tc.table_name AS child_table, ccu.table_name AS parent_table
            FROM information_schema.table_constraints tc
            JOIN information_schema.constraint_column_usage ccu
              ON ccu.constraint_name = tc.constraint_name
             AND ccu.table_schema = tc.table_schema
            WHERE tc.table_schema = 'public' AND tc.constraint_type = 'FOREIGN KEY'
            """
        )
        ordered_tables = _topological_sort_tables(
            raw_tables,
            [(r["child_table"], r["parent_table"]) for r in fk_rows],
        )

        tables_payload: Dict[str, Any] = {}
        tables_summary: List[Dict[str, Any]] = []
        total_rows = 0

        for tbl in ordered_tables:
            col_rows = await conn.fetch(
                """
                SELECT column_name, data_type, udt_name
                FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = $1
                ORDER BY ordinal_position
                """,
                tbl,
            )
            cols = [assert_safe_identifier(c["column_name"]) for c in col_rows]
            col_types = {c["column_name"]: c["udt_name"] for c in col_rows}

            safe_tbl = assert_safe_identifier(tbl)
            records = await conn.fetch(f'SELECT * FROM public."{safe_tbl}"')  # noqa: S608
            encoded_rows = [
                {col: _encode_cell(rec[col]) for col in cols}
                for rec in records
            ]
            tables_payload[tbl] = {
                "columns": cols,
                "column_types": col_types,
                "rows": encoded_rows,
            }
            row_count = len(encoded_rows)
            total_rows += row_count
            tables_summary.append({"table": tbl, "row_count": row_count})

        seq_rows = await conn.fetch(
            """
            SELECT sequencename, last_value
            FROM pg_sequences
            WHERE schemaname = 'public'
            """
        )
        sequences = [
            {
                "name": s["sequencename"],
                "last_value": s["last_value"],
                "is_called": bool(s["last_value"] is not None),
            }
            for s in seq_rows
        ]
    finally:
        await conn.close()

    parsed_db = urlparse(_raw_asyncpg_dsn(db_url))
    snapshot = {
        "format": "medivora-pg-logical-v1",
        "backup_id": backup_id,
        "timestamp": now_ts.isoformat(),
        "database_name": parsed_db.path.lstrip("/"),
        "alembic_revision": alembic_rev,
        "table_order": ordered_tables,
        "tables": tables_payload,
        "sequences": sequences,
        "rls_report": rls_report,
    }
    raw_bytes = gzip.compress(
        json.dumps(snapshot, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    raw_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    encrypted_bytes = encrypt_backup_bytes(
        raw_bytes,
        backup_id=backup_id,
        raw_sha256=raw_sha256,
        encryption_key=encryption_key,
    )
    encrypted_sha256 = hashlib.sha256(encrypted_bytes).hexdigest()

    base_name = f"medivora_backup_{stamp}_{backup_id}"
    archive_path = output_dir / f"{base_name}.bak.enc"
    manifest_path = output_dir / f"{base_name}.manifest.json"

    archive_path.write_bytes(encrypted_bytes)
    manifest = {
        "backup_id": backup_id,
        "timestamp": now_ts.isoformat(),
        "database_name": parsed_db.path.lstrip("/"),
        "alembic_revision": alembic_rev,
        "tables_backed_up": tables_summary,
        "total_tables": len(tables_summary),
        "total_rows": total_rows,
        "raw_size_bytes": len(raw_bytes),
        "encrypted_size_bytes": len(encrypted_bytes),
        "raw_sha256": raw_sha256,
        "encrypted_sha256": encrypted_sha256,
        "encryption_algorithm": "AES-256-GCM",
        "rls_safeguards_verified": True,
        "rls_tables_checked": rls_report["checked_tables"],
        "archive_file": archive_path.name,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    pruned = prune_old_backups(output_dir, retention_days=retention_days)

    return {
        "backup_id": backup_id,
        "archive_path": str(archive_path),
        "manifest_path": str(manifest_path),
        "manifest": manifest,
        "pruned_files": pruned,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Create AES-256-GCM encrypted MediVora PostgreSQL backup.")
    parser.add_argument(
        "--db-url",
        default=os.environ.get("POSTGRES_ADMIN_URL")
        or os.environ.get("MIGRATION_DATABASE_URL")
        or os.environ.get("DATABASE_URL", ""),
    )
    parser.add_argument("--output-dir", default=str(_REPO_ROOT / "infrastructure" / "backups"))
    parser.add_argument("--retention-days", type=int, default=30)
    args = parser.parse_args()

    if not args.db_url:
        raise BackupError("Target PostgreSQL URL must be provided via --db-url or POSTGRES_ADMIN_URL.")

    res = asyncio.run(
        create_encrypted_backup(
            db_url=args.db_url,
            output_dir=Path(args.output_dir),
            retention_days=args.retention_days,
        )
    )
    print(json.dumps(res["manifest"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
