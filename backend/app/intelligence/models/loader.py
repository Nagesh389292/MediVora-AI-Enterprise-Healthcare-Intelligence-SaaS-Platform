"""
Governed Model Artifact Loader, LRU Cache & Integrity Verifier (Phase 5 + Phase 6D).

Enforces:
  1. Only APPROVED model versions in the caller's organization may be loaded.
  2. Artifact path is resolved via `ArtifactStore` (local `ML_MODEL_REGISTRY_PATH` containment or S3 cache).
  3. Live SHA-256 digest & optional/required HMAC manifest signature MUST verify before `joblib.load`.
  4. Verified bundles are cached in a bounded thread-safe LRU cache keyed by `(version.id, version.artifact_sha256)`,
     with disk hashing/unpickling offloaded via `asyncio.to_thread`.
"""
from __future__ import annotations

import asyncio
from collections import OrderedDict
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import joblib
from sqlalchemy import case
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.config import settings
from app.intelligence.models.artifact_store import (
    ArtifactStore,
    GovernanceModelError,
    compute_file_sha256,
    verify_manifest_signature,
)
from app.models.governance_models import MLModelVersion

_CACHE_LOCK = threading.Lock()
_MODEL_LRU_CACHE: "OrderedDict[Tuple[str, str], Dict[str, Any]]" = OrderedDict()


def clear_model_cache() -> None:
    """Clear the in-process governed model LRU cache (e.g., on champion promotion or rollback)."""
    with _CACHE_LOCK:
        _MODEL_LRU_CACHE.clear()


def resolve_safe_artifact_path(artifact_uri: str) -> Path:
    """Resolve a local governed model artifact path strictly inside `ML_MODEL_REGISTRY_PATH`."""
    return ArtifactStore.resolve_local_artifact_path(artifact_uri)


def resolve_model_artifact_and_baseline(
    artifact_uri: str,
    manifest_signature: Optional[str] = None,
    *,
    expected_sha256: Optional[str] = None,
    target_endpoint: Optional[str] = None,
    version: Optional[str] = None,
) -> Tuple[Path, Optional[Path]]:
    """Resolve model artifact and sibling `baseline_profile.json` from local registry or S3."""
    return ArtifactStore.resolve_artifact_and_baseline(
        artifact_uri=artifact_uri,
        expected_sha256=expected_sha256,
        target_endpoint=target_endpoint,
        version=version,
        manifest_signature=manifest_signature,
    )


def _load_and_verify_sync(
    artifact_uri: str,
    expected_sha256: str,
    target_endpoint: str,
    version: str,
    manifest_signature: Optional[str],
) -> Dict[str, Any]:
    model_path, _ = ArtifactStore.resolve_artifact_and_baseline(
        artifact_uri=artifact_uri,
        expected_sha256=expected_sha256,
        target_endpoint=target_endpoint,
        version=version,
        manifest_signature=manifest_signature,
    )
    actual_sha256 = compute_file_sha256(model_path)
    if actual_sha256 != expected_sha256.strip().lower():
        raise GovernanceModelError(
            f"CRITICAL ARTIFACT INTEGRITY FAILURE: '{model_path.name}' digest {actual_sha256} "
            f"does not match governed registry digest {expected_sha256}."
        )
    return joblib.load(model_path)


async def _load_cached_bundle(version_row: MLModelVersion) -> Tuple[Dict[str, Any], bool]:
    if not verify_manifest_signature(
        target_endpoint=version_row.target_endpoint,
        version=version_row.version,
        artifact_sha256=version_row.artifact_sha256,
        signature=getattr(version_row, "manifest_signature", None),
    ):
        raise GovernanceModelError(
            f"CRITICAL MANIFEST SIGNATURE FAILURE for {version_row.target_endpoint} "
            f"{version_row.version} ({version_row.id})."
        )

    cache_key = (str(version_row.id), str(version_row.artifact_sha256))
    with _CACHE_LOCK:
        cached = _MODEL_LRU_CACHE.get(cache_key)
        if cached is not None:
            _MODEL_LRU_CACHE.move_to_end(cache_key)
            return cached, True

    bundle = await asyncio.to_thread(
        _load_and_verify_sync,
        version_row.artifact_uri,
        version_row.artifact_sha256,
        version_row.target_endpoint,
        version_row.version,
        getattr(version_row, "manifest_signature", None),
    )

    max_items = max(1, int(getattr(settings, "ML_MODEL_CACHE_MAX_ITEMS", 16)))
    with _CACHE_LOCK:
        _MODEL_LRU_CACHE[cache_key] = bundle
        _MODEL_LRU_CACHE.move_to_end(cache_key)
        while len(_MODEL_LRU_CACHE) > max_items:
            _MODEL_LRU_CACHE.popitem(last=False)

    return bundle, False


class GovernedModelLoader:
    """Loads ONLY governance-approved, SHA-256-verified (and optionally signed) ML pipelines."""

    @staticmethod
    def clear_model_cache() -> None:
        clear_model_cache()

    @staticmethod
    async def load_approved_model_with_meta(
        db: AsyncSession,
        organization_id: str,
        target_endpoint: str,
        model_version_id: Optional[str] = None,
    ) -> Tuple[MLModelVersion, Dict[str, Any], bool]:
        """Load active CHAMPION (or fallback latest APPROVED) version with `cache_hit` boolean."""
        champion_rank = case((MLModelVersion.deployment_stage == "CHAMPION", 0), else_=1)
        stmt = select(MLModelVersion).where(
            MLModelVersion.organization_id == organization_id,
            MLModelVersion.target_endpoint == target_endpoint,
            MLModelVersion.status == "APPROVED",
        )
        if model_version_id:
            stmt = stmt.where(MLModelVersion.id == model_version_id)
        stmt = stmt.order_by(champion_rank, MLModelVersion.created_at.desc())

        res = await db.execute(stmt)
        version_row = res.scalars().first()
        if version_row is None:
            raise GovernanceModelError(
                f"No APPROVED model version available for endpoint '{target_endpoint}' in organization '{organization_id}'."
            )

        bundle, cache_hit = await _load_cached_bundle(version_row)
        return version_row, bundle, cache_hit

    @staticmethod
    async def load_approved_model(
        db: AsyncSession,
        organization_id: str,
        target_endpoint: str,
        model_version_id: Optional[str] = None,
    ) -> Tuple[MLModelVersion, Dict[str, Any]]:
        """Load active CHAMPION (or fallback latest APPROVED) model bundle."""
        version_row, bundle, _ = await GovernedModelLoader.load_approved_model_with_meta(
            db=db,
            organization_id=organization_id,
            target_endpoint=target_endpoint,
            model_version_id=model_version_id,
        )
        return version_row, bundle

    @staticmethod
    async def load_shadow_models(
        db: AsyncSession,
        organization_id: str,
        target_endpoint: str,
    ) -> List[Tuple[MLModelVersion, Dict[str, Any], bool]]:
        """Load ONLY `APPROVED` versions explicitly staged as `deployment_stage == 'SHADOW'`."""
        stmt = (
            select(MLModelVersion)
            .where(
                MLModelVersion.organization_id == organization_id,
                MLModelVersion.target_endpoint == target_endpoint,
                MLModelVersion.status == "APPROVED",
                MLModelVersion.deployment_stage == "SHADOW",
            )
            .order_by(MLModelVersion.created_at.desc())
        )
        rows = (await db.execute(stmt)).scalars().all()
        loaded: List[Tuple[MLModelVersion, Dict[str, Any], bool]] = []
        for version_row in rows:
            bundle, cache_hit = await _load_cached_bundle(version_row)
            loaded.append((version_row, bundle, cache_hit))
        return loaded
