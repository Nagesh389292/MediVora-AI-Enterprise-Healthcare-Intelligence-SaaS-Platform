"""
MediVora AI Encrypted PostgreSQL Restore & Post-Restore Integrity Verifier (Phase 6G).

Reads an AES-256-GCM encrypted `.bak.enc` archive + `.manifest.json`:
  1. Verifies `encrypted_sha256` before decryption and `raw_sha256` after decryption (fail closed).
  2. Refuses to restore into production or non-drill target databases without `--force-restore-target`.
  3. Restores schema rows & sequence states cleanly into target PostgreSQL.
  4. Validates post-restore health: `alembic current` / `alembic_version`, table row counts,
     and `relrowsecurity` + `tenant_isolation_policy` across all RLS-protected tables.

Usage:
    python infrastructure/scripts/restore_prod_db.py --backup-file <path.bak.enc> --target-db-url <dsn>
"""
from __future__ import annotations

import argparse
import asyncio
import base64
from datetime import date, datetime
from decimal import Decimal
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import asyncpg
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPTS_DIR = Path(__file__).resolve().parent
for _p in (str(_REPO_ROOT), str(_SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from backup_prod_db import (  # noqa: E402
    _MAGIC_HEADER,
    BackupError,
    assert_safe_identifier,
    resolve_backup_aes_key,
    verify_rls_safeguards,
)


class RestoreError(RuntimeError):
    """Raised when backup integrity, target safety guard, or post-restore checks fail."""


def _raw_asyncpg_dsn(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


def decrypt_backup_bytes(
    encrypted_bytes: bytes,
    *,
    manifest: Dict[str, Any],
    encryption_key: Optional[str] = None,
) -> bytes:
    """Verify `encrypted_sha256`, decrypt AES-256-GCM payload, and verify `raw_sha256`."""
    expected_enc_sha = str(manifest.get("encrypted_sha256") or "").strip().lower()
    actual_enc_sha = hashlib.sha256(encrypted_bytes).hexdigest()
    if not expected_enc_sha or actual_enc_sha != expected_enc_sha:
        raise RestoreError(
            f"Encrypted archive tamper detected: SHA-256 {actual_enc_sha} != manifest {expected_enc_sha}."
        )

    if not encrypted_bytes.startswith(_MAGIC_HEADER) or len(encrypted_bytes) <= len(_MAGIC_HEADER) + 12:
        raise RestoreError("Malformed encrypted backup header.")

    nonce_start = len(_MAGIC_HEADER)
    nonce = encrypted_bytes[nonce_start : nonce_start + 12]
    ciphertext = encrypted_bytes[nonce_start + 12 :]

    backup_id = str(manifest.get("backup_id") or "")
    expected_raw_sha = str(manifest.get("raw_sha256") or "").strip().lower()
    aad = f"{backup_id}:{expected_raw_sha}".encode("utf-8")

    key_bytes = resolve_backup_aes_key(encryption_key)
    try:
        raw_bytes = AESGCM(key_bytes).decrypt(nonce, ciphertext, aad)
    except Exception as exc:
        raise RestoreError(f"Backup decryption / authentication tag verification failed: {exc}") from exc

    actual_raw_sha = hashlib.sha256(raw_bytes).hexdigest()
    if not expected_raw_sha or actual_raw_sha != expected_raw_sha:
        raise RestoreError(
            f"Decrypted payload tamper detected: SHA-256 {actual_raw_sha} != manifest {expected_raw_sha}."
        )
    return raw_bytes


def _decode_cell(value: Any, udt_name: str = "") -> Any:
    if isinstance(value, dict) and "__type__" in value:
        kind = value["__type__"]
        raw = value["value"]
        if kind == "datetime":
            return datetime.fromisoformat(raw)
        if kind == "date":
            return date.fromisoformat(raw)
        if kind == "decimal":
            return Decimal(raw)
        if kind == "bytes":
            return base64.b64decode(raw.encode("ascii"))
        if kind == "json":
            return json.dumps(raw) if udt_name in {"json", "jsonb"} else raw
    if udt_name in {"json", "jsonb"} and isinstance(value, (dict, list)):
        return json.dumps(value)
    return value


def _assert_safe_restore_target(target_db_url: str, force_restore_target: bool) -> None:
    if force_restore_target:
        return
    env_mode = os.environ.get("ENVIRONMENT", "").strip().lower()
    parsed = urlparse(_raw_asyncpg_dsn(target_db_url))
    db_name = parsed.path.lstrip("/").lower()
    if env_mode == "production":
        raise RestoreError(
            "Refusing restore while ENVIRONMENT=production without explicit --force-restore-target."
        )
    if db_name in {"medivora_db", "prod", "production"} or (
        "restore" not in db_name and "test" not in db_name and "drill" not in db_name
    ):
        raise RestoreError(
            f"Refusing restore onto target database '{db_name}' without explicit --force-restore-target."
        )


def _check_alembic_current(target_db_url: str) -> Optional[str]:
    alembic_ini = _REPO_ROOT / "backend" / "alembic.ini"
    if not alembic_ini.exists():
        return None
    env = os.environ.copy()
    env["DATABASE_URL"] = target_db_url
    env["MIGRATION_DATABASE_URL"] = target_db_url
    res = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "alembic", "-c", str(alembic_ini), "current"],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RestoreError(f"`alembic current` failed on restored DB: {res.stderr or res.stdout}")
    return (res.stdout or "").strip()


async def restore_encrypted_backup(
    *,
    backup_file: Path,
    manifest_file: Optional[Path] = None,
    target_db_url: str,
    encryption_key: Optional[str] = None,
    force_restore_target: bool = False,
) -> Dict[str, Any]:
    """Verify, decrypt, restore, and validate post-restore health & RLS safeguards."""
    _assert_safe_restore_target(target_db_url, force_restore_target=force_restore_target)

    resolved_manifest = manifest_file or Path(str(backup_file).replace(".bak.enc", ".manifest.json"))
    if not backup_file.exists():
        raise RestoreError(f"Backup archive not found: {backup_file}")
    if not resolved_manifest.exists():
        raise RestoreError(f"Backup manifest not found: {resolved_manifest}")

    manifest = json.loads(resolved_manifest.read_text(encoding="utf-8"))
    encrypted_bytes = backup_file.read_bytes()
    raw_bytes = decrypt_backup_bytes(
        encrypted_bytes,
        manifest=manifest,
        encryption_key=encryption_key,
    )
    snapshot = json.loads(gzip.decompress(raw_bytes).decode("utf-8"))

    table_order: List[str] = list(snapshot.get("table_order") or [])
    tables_data: Dict[str, Any] = dict(snapshot.get("tables") or {})
    sequences: List[Dict[str, Any]] = list(snapshot.get("sequences") or [])

    conn = await asyncpg.connect(_raw_asyncpg_dsn(target_db_url))
    try:
        async with conn.transaction():
            # Disable triggers during restore to preserve authentic historical data
            await conn.execute("SET session_replication_role = 'replica';")
            # Restore rows in dependency order; skip append-only conflicts cleanly if pre-populated
            for tbl in table_order:
                safe_tbl = assert_safe_identifier(tbl)
                tinfo = tables_data.get(tbl, {})
                cols: List[str] = [assert_safe_identifier(c) for c in (tinfo.get("columns") or [])]
                col_types: Dict[str, str] = dict(tinfo.get("column_types") or {})
                rows: List[Dict[str, Any]] = list(tinfo.get("rows") or [])
                if safe_tbl == "alembic_version":
                    await conn.execute('DELETE FROM public."alembic_version"')
                if not cols or not rows:
                    continue

                col_list = ", ".join(f'"{c}"' for c in cols)
                placeholders = ", ".join(f"${idx}" for idx in range(1, len(cols) + 1))
                stmt = f'INSERT INTO public."{safe_tbl}" ({col_list}) VALUES ({placeholders}) ON CONFLICT DO NOTHING'  # noqa: S608
                batch = [
                    tuple(_decode_cell(row.get(c), col_types.get(c, "")) for c in cols)
                    for row in rows
                ]
                await conn.executemany(stmt, batch)

            for seq in sequences:
                seq_name = seq["name"]
                last_val = seq.get("last_value")
                if last_val is not None:
                    await conn.execute(
                        "SELECT setval($1::regclass, $2, $3)",
                        f'public."{seq_name}"',
                        int(last_val),
                        bool(seq.get("is_called", True)),
                    )
            # Re-enable standard trigger behavior
            await conn.execute("SET session_replication_role = 'origin';")

        # Post-restore validation
        alembic_rev = await conn.fetchval("SELECT version_num FROM public.alembic_version LIMIT 1")
        expected_rev = manifest.get("alembic_revision")
        if expected_rev and alembic_rev != expected_rev:
            raise RestoreError(
                f"Post-restore Alembic mismatch: restored '{alembic_rev}' != manifest '{expected_rev}'."
            )

        verified_counts: Dict[str, int] = {}
        for item in manifest.get("tables_backed_up", []):
            tbl = assert_safe_identifier(item["table"])
            expected_count = int(item["row_count"])
            actual_count = int(await conn.fetchval(f'SELECT COUNT(*) FROM public."{tbl}"') or 0)  # noqa: S608
            if actual_count < expected_count:
                raise RestoreError(
                    f"Post-restore row count mismatch on '{tbl}': {actual_count} < expected {expected_count}."
                )
            verified_counts[tbl] = actual_count

        rls_report = await verify_rls_safeguards(conn)
        if not rls_report["rls_safeguards_verified"]:
            raise RestoreError(f"Post-restore RLS safeguard assertion failed: {rls_report}")
    finally:
        await conn.close()

    alembic_cli_out = _check_alembic_current(target_db_url)
    return {
        "backup_id": manifest.get("backup_id"),
        "restored_alembic_revision": alembic_rev,
        "alembic_cli_current": alembic_cli_out,
        "verified_table_counts": verified_counts,
        "rls_safeguards_verified": True,
        "rls_tables_checked": rls_report["checked_tables"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify & restore AES-256-GCM encrypted MediVora PostgreSQL backup.")
    parser.add_argument("--backup-file", required=True)
    parser.add_argument("--manifest-file", default="")
    parser.add_argument(
        "--target-db-url",
        default=os.environ.get("POSTGRES_ADMIN_URL")
        or os.environ.get("MIGRATION_DATABASE_URL")
        or os.environ.get("DATABASE_URL", ""),
    )
    parser.add_argument("--force-restore-target", action="store_true")
    args = parser.parse_args()

    if not args.target_db_url:
        raise RestoreError("Target PostgreSQL URL must be provided via --target-db-url or POSTGRES_ADMIN_URL.")

    res = asyncio.run(
        restore_encrypted_backup(
            backup_file=Path(args.backup_file),
            manifest_file=Path(args.manifest_file) if args.manifest_file else None,
            target_db_url=args.target_db_url,
            force_restore_target=args.force_restore_target,
        )
    )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RestoreError, BackupError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        sys.exit(1)
