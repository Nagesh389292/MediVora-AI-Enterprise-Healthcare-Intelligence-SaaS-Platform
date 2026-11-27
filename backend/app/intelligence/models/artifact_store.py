"""
Secure Local & S3 Model Artifact Store + HMAC Manifest Signing (Phase 6D).

Supports:
  1. Strict local registry path containment under `settings.ML_MODEL_REGISTRY_PATH`.
  2. S3 model artifact & `baseline_profile.json` retrieval via `boto3` into an
     isolated cache directory (`settings.ML_MODEL_CACHE_DIR` or `tempfile.mkdtemp`)
     compatible with `read_only: true` `/tmp` container filesystems.
  3. HMAC-SHA256 manifest signature computation & fail-closed verification over
     `(target_endpoint, version, artifact_sha256)`.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import tempfile
from pathlib import Path
from typing import Optional, Tuple
from urllib.parse import urlparse

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import settings

logger = logging.getLogger("medivora.intelligence.artifact_store")

_FALLBACK_CACHE_DIR: Optional[Path] = None


class GovernanceModelError(RuntimeError):
    """Raised when attempting to load an unapproved, missing, unsigned, or tampered model artifact."""


def compute_file_sha256(path: Path) -> str:
    """Compute lowercase hexadecimal SHA-256 digest of a file in 64 KiB chunks."""
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve_signing_secret(secret: Optional[str] = None) -> bytes:
    raw = secret if secret is not None else (
        settings.ML_ARTIFACT_SIGNATURE_SECRET or settings.GOVERNANCE_ASSERTION_SIGNING_SECRET
    )
    if not raw or not raw.strip():
        raise GovernanceModelError("Artifact manifest signing secret is unconfigured.")
    return raw.encode("utf-8")


def _canonical_manifest_message(target_endpoint: str, version: str, artifact_sha256: str) -> bytes:
    payload = f"{target_endpoint.strip()}|{version.strip()}|{artifact_sha256.strip().lower()}"
    return payload.encode("utf-8")


def compute_manifest_signature(
    target_endpoint: str,
    version: str,
    artifact_sha256: str,
    secret: Optional[str] = None,
) -> str:
    """Compute HMAC-SHA256 signature over canonical `(target_endpoint, version, artifact_sha256)`."""
    key = _resolve_signing_secret(secret)
    msg = _canonical_manifest_message(target_endpoint, version, artifact_sha256)
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def verify_manifest_signature(
    target_endpoint: str,
    version: str,
    artifact_sha256: str,
    signature: Optional[str],
    require_signature: Optional[bool] = None,
    secret: Optional[str] = None,
) -> bool:
    """
    Verify HMAC-SHA256 manifest signature.

    Fail-closed whenever `signature` is non-empty OR `require_signature`
    (defaults to `settings.ML_REQUIRE_ARTIFACT_SIGNATURE`) is True.
    """
    must_verify = (
        require_signature
        if require_signature is not None
        else bool(settings.ML_REQUIRE_ARTIFACT_SIGNATURE)
    )
    provided = (signature or "").strip().lower()
    if not provided:
        return not must_verify

    expected = compute_manifest_signature(
        target_endpoint=target_endpoint,
        version=version,
        artifact_sha256=artifact_sha256,
        secret=secret,
    )
    return hmac.compare_digest(expected, provided)


def get_model_cache_dir() -> Path:
    """Return a writable cache directory safe for read-only root container filesystems."""
    global _FALLBACK_CACHE_DIR
    configured = getattr(settings, "ML_MODEL_CACHE_DIR", None)
    if configured:
        cache_dir = Path(configured).resolve()
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir
    if _FALLBACK_CACHE_DIR is None or not _FALLBACK_CACHE_DIR.exists():
        _FALLBACK_CACHE_DIR = Path(tempfile.mkdtemp(prefix="medivora_model_cache_")).resolve()
    return _FALLBACK_CACHE_DIR


class ArtifactStore:
    """Resolves and verifies governed model artifacts from local disk or AWS S3."""

    @staticmethod
    def is_s3_uri(artifact_uri: str) -> bool:
        return artifact_uri.strip().lower().startswith("s3://")

    @staticmethod
    def _repo_root() -> Path:
        return Path(__file__).resolve().parents[4]

    @classmethod
    def _registry_root(cls) -> Path:
        return (cls._repo_root() / settings.ML_MODEL_REGISTRY_PATH).resolve()

    @staticmethod
    def parse_s3_uri(artifact_uri: str) -> Tuple[str, str]:
        parsed = urlparse(artifact_uri.strip())
        if parsed.scheme.lower() != "s3" or not parsed.netloc or not parsed.path:
            raise GovernanceModelError(f"Malformed S3 artifact URI: '{artifact_uri}'.")
        bucket = parsed.netloc.strip()
        key = parsed.path.lstrip("/")
        if not key or ".." in Path(key).parts:
            raise GovernanceModelError(f"Invalid S3 artifact key '{key}' in '{artifact_uri}'.")
        configured_bucket = (settings.ML_MODEL_ARTIFACT_S3_BUCKET or "").strip()
        if configured_bucket and bucket != configured_bucket:
            raise GovernanceModelError(
                f"S3 bucket '{bucket}' does not match authorized ML_MODEL_ARTIFACT_S3_BUCKET '{configured_bucket}'."
            )
        return bucket, key

    @classmethod
    def resolve_local_artifact_path(cls, artifact_uri: str) -> Path:
        if cls.is_s3_uri(artifact_uri):
            raise GovernanceModelError("Cannot resolve S3 URI as local registry path directly.")
        repo_root = cls._repo_root()
        reg_root = cls._registry_root()
        candidate = Path(artifact_uri)
        resolved = candidate.resolve() if candidate.is_absolute() else (repo_root / candidate).resolve()
        if reg_root not in resolved.parents and resolved != reg_root:
            raise GovernanceModelError(
                f"Artifact path '{artifact_uri}' escapes authorized registry directory '{reg_root}'."
            )
        if not resolved.exists() or not resolved.is_file():
            raise GovernanceModelError(f"Model artifact file does not exist at '{resolved}'.")
        return resolved

    @staticmethod
    def _atomic_write_from_s3(client: object, bucket: str, key: str, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".tmp_art_", dir=str(dest.parent))
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            client.download_file(bucket, key, str(tmp_path))  # type: ignore[attr-defined]
            os.replace(str(tmp_path), str(dest))
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise

    @classmethod
    def download_s3_artifact_and_baseline(
        cls,
        artifact_uri: str,
        expected_sha256: Optional[str] = None,
    ) -> Tuple[Path, Optional[Path]]:
        bucket, key = cls.parse_s3_uri(artifact_uri)
        cache_root = get_model_cache_dir()
        safe_key_path = Path(*[part for part in Path(key).parts if part not in ("", ".", "..")])
        local_model = (cache_root / bucket / safe_key_path).resolve()
        if cache_root not in local_model.parents:
            raise GovernanceModelError(f"S3 cache path '{local_model}' escapes cache root '{cache_root}'.")

        local_baseline = local_model.parent / "baseline_profile.json"
        baseline_key = f"{Path(key).parent.as_posix().rstrip('/')}/baseline_profile.json"
        if baseline_key.startswith("./"):
            baseline_key = baseline_key[2:]

        needs_download = not local_model.exists()
        if not needs_download and expected_sha256:
            if compute_file_sha256(local_model) != expected_sha256.strip().lower():
                needs_download = True

        if needs_download:
            s3_client = boto3.client("s3", region_name=settings.AWS_REGION)
            try:
                cls._atomic_write_from_s3(s3_client, bucket, key, local_model)
            except (BotoCoreError, ClientError, OSError) as exc:
                raise GovernanceModelError(f"Failed to retrieve model artifact '{artifact_uri}' from S3: {exc}") from exc

            if not local_baseline.exists():
                try:
                    cls._atomic_write_from_s3(s3_client, bucket, baseline_key, local_baseline)
                except (BotoCoreError, ClientError, OSError) as exc:
                    logger.debug("Optional S3 baseline_profile.json not fetched (%s): %s", baseline_key, exc)

        if expected_sha256:
            actual = compute_file_sha256(local_model)
            if actual != expected_sha256.strip().lower():
                local_model.unlink(missing_ok=True)
                raise GovernanceModelError(
                    f"CRITICAL ARTIFACT INTEGRITY FAILURE: S3 artifact '{local_model.name}' digest {actual} "
                    f"does not match expected digest {expected_sha256}."
                )

        return local_model, (local_baseline if local_baseline.exists() else None)

    @classmethod
    def resolve_artifact_and_baseline(
        cls,
        artifact_uri: str,
        expected_sha256: Optional[str] = None,
        target_endpoint: Optional[str] = None,
        version: Optional[str] = None,
        manifest_signature: Optional[str] = None,
    ) -> Tuple[Path, Optional[Path]]:
        """
        Resolve model artifact & sibling `baseline_profile.json` from local registry or S3.
        Verifies manifest signature whenever signature metadata or `ML_REQUIRE_ARTIFACT_SIGNATURE` applies.
        """
        if target_endpoint and version and expected_sha256:
            if not verify_manifest_signature(
                target_endpoint=target_endpoint,
                version=version,
                artifact_sha256=expected_sha256,
                signature=manifest_signature,
            ):
                raise GovernanceModelError(
                    f"CRITICAL MANIFEST SIGNATURE FAILURE for {target_endpoint} {version}."
                )
        elif (manifest_signature or settings.ML_REQUIRE_ARTIFACT_SIGNATURE) and not (
            target_endpoint and version and expected_sha256
        ):
            # Signature enforcement requires endpoint, version, and sha256 context when required.
            if settings.ML_REQUIRE_ARTIFACT_SIGNATURE and not manifest_signature:
                raise GovernanceModelError(
                    "Artifact manifest signature is required (ML_REQUIRE_ARTIFACT_SIGNATURE=True) but missing."
                )

        if cls.is_s3_uri(artifact_uri):
            return cls.download_s3_artifact_and_baseline(artifact_uri, expected_sha256=expected_sha256)

        try:
            local_path = cls.resolve_local_artifact_path(artifact_uri)
            baseline = local_path.parent / "baseline_profile.json"
            return local_path, (baseline if baseline.exists() else None)
        except GovernanceModelError:
            bucket = (settings.ML_MODEL_ARTIFACT_S3_BUCKET or "").strip()
            clean_rel = artifact_uri.strip().lstrip("./")
            if bucket and clean_rel and not Path(artifact_uri).is_absolute() and ".." not in Path(clean_rel).parts:
                s3_fallback = f"s3://{bucket}/{clean_rel}"
                return cls.download_s3_artifact_and_baseline(s3_fallback, expected_sha256=expected_sha256)
            raise
