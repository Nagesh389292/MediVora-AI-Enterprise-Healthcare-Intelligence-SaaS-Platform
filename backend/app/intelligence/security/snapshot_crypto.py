"""
AES-256-GCM Feature Snapshot Envelope & RFC 8785 Canonical Digest Utility.
Produces the strict 6-key JSONB envelope validated by PostgreSQL `ck_ml_predictions_snapshot_envelope`:
  {key_id, key_version, algorithm, nonce, ciphertext, auth_tag}
with zero plaintext PHI keys exposed in the envelope.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import struct
import unicodedata
from typing import Any, Dict, Optional, Tuple

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import settings
from app.core.kms_secrets import KeyManagementProvider, get_kms_provider

_ENVELOPE_MAGIC = b"MVENV1"


def canonicalize_json(obj: Any) -> str:
    """RFC 8785-compatible canonical JSON serialization with NFC normalization."""
    def _norm(val: Any) -> Any:
        if isinstance(val, str):
            return unicodedata.normalize("NFC", val)
        if isinstance(val, dict):
            return {unicodedata.normalize("NFC", str(k)): _norm(v) for k, v in sorted(val.items(), key=lambda item: str(item[0]))}
        if isinstance(val, list):
            return [_norm(v) for v in val]
        if isinstance(val, float):
            if val != val:  # NaN
                return None
            return round(val, 6)
        return val

    normalized = _norm(obj)
    return json.dumps(normalized, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def compute_snapshot_digest(features_payload: Dict[str, Any]) -> str:
    canonical = canonicalize_json(features_payload).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


class FeatureSnapshotEncryptor:
    """
    Encrypts sensitive clinical feature snapshots into the 6-key AES-256-GCM JSONB envelope.
    Supports both direct AES-256-GCM mode (legacy/isolated unit tests) and KMS Envelope Encryption
    (per-snapshot random 256-bit DEK wrapped under KeyManagementProvider with EncryptionContext).
    """

    def __init__(
        self,
        key_id: Optional[str] = None,
        key_version: Optional[str] = None,
        key_b64: Optional[str] = None,
        kms_provider: Optional[KeyManagementProvider] = None,
        use_envelope: Optional[bool] = None,
    ) -> None:
        self.key_id = key_id or settings.FEATURE_SNAPSHOT_ENCRYPTION_KEY_ID
        self.key_version = key_version or settings.FEATURE_SNAPSHOT_ENCRYPTION_KEY_VERSION
        self._kms_provider = kms_provider if kms_provider is not None else (get_kms_provider() if key_b64 is None else None)
        self.use_envelope = (
            use_envelope
            if use_envelope is not None
            else (settings.ENABLE_ENVELOPE_ENCRYPTION and key_b64 is None and self._kms_provider is not None)
        )
        raw_b64 = key_b64 or settings.FEATURE_SNAPSHOT_ENCRYPTION_KEY_B64
        key_bytes = base64.b64decode(raw_b64)
        if len(key_bytes) != 32:
            raise ValueError(f"AES-256-GCM key must decode to exactly 32 bytes (got {len(key_bytes)}).")
        self._aesgcm = AESGCM(key_bytes)

    @staticmethod
    def _build_encryption_context(aad_context: str, organization_id: Optional[str] = None) -> Dict[str, str]:
        org_val = organization_id
        if not org_val and "org=" in aad_context:
            for part in aad_context.split("|"):
                if part.startswith("org="):
                    org_val = part.split("=", 1)[1]
                    break
        return {
            "organization_id": org_val or "default",
            "purpose": "feature_snapshot",
        }

    def encrypt_snapshot(
        self,
        features_payload: Dict[str, Any],
        aad_context: str,
        organization_id: Optional[str] = None,
    ) -> Tuple[Dict[str, str], str]:
        """
        Encrypt feature snapshot and return (envelope_dict, input_snapshot_digest).
        Matches regex constraints in ck_ml_predictions_snapshot_envelope cleanly.
        """
        canonical_str = canonicalize_json(features_payload)
        canonical_bytes = canonical_str.encode("utf-8")
        digest = hashlib.sha256(canonical_bytes).hexdigest()

        nonce = os.urandom(12)  # 12 bytes -> 16 Base64 chars cleanly
        active_ver = self.key_version
        if self.use_envelope and self._kms_provider is not None:
            enc_ctx = self._build_encryption_context(aad_context, organization_id=organization_id)
            plaintext_dek, wrapped_dek, active_ver = self._kms_provider.generate_data_key(self.key_id, enc_ctx)
            encrypted = AESGCM(plaintext_dek).encrypt(nonce, canonical_bytes, aad_context.encode("utf-8"))
            ciphertext_bytes = encrypted[:-16]
            tag_bytes = encrypted[-16:]
            packed_ct = _ENVELOPE_MAGIC + struct.pack("!H", len(wrapped_dek)) + wrapped_dek + ciphertext_bytes
        else:
            encrypted = self._aesgcm.encrypt(nonce, canonical_bytes, aad_context.encode("utf-8"))
            packed_ct = encrypted[:-16]
            tag_bytes = encrypted[-16:]

        envelope = {
            "key_id": self.key_id,
            "key_version": active_ver,
            "algorithm": "AES-256-GCM",
            "nonce": base64.b64encode(nonce).decode("ascii"),
            "ciphertext": base64.b64encode(packed_ct).decode("ascii"),
            "auth_tag": base64.b64encode(tag_bytes).decode("ascii"),
        }
        return envelope, digest

    def decrypt_snapshot(
        self,
        envelope: Dict[str, str],
        aad_context: str,
        organization_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        nonce = base64.b64decode(envelope["nonce"])
        raw_ct = base64.b64decode(envelope["ciphertext"])
        tag = base64.b64decode(envelope["auth_tag"])

        if raw_ct.startswith(_ENVELOPE_MAGIC):
            if self._kms_provider is None:
                self._kms_provider = get_kms_provider()
            header_len = len(_ENVELOPE_MAGIC)
            (wrapped_len,) = struct.unpack("!H", raw_ct[header_len : header_len + 2])
            wrapped_start = header_len + 2
            wrapped_end = wrapped_start + wrapped_len
            wrapped_dek = raw_ct[wrapped_start:wrapped_end]
            ct = raw_ct[wrapped_end:]
            enc_ctx = self._build_encryption_context(aad_context, organization_id=organization_id)
            plaintext_dek = self._kms_provider.decrypt_data_key(wrapped_dek, enc_ctx)
            plaintext = AESGCM(plaintext_dek).decrypt(nonce, ct + tag, aad_context.encode("utf-8"))
            return json.loads(plaintext.decode("utf-8"))

        plaintext = self._aesgcm.decrypt(nonce, raw_ct + tag, aad_context.encode("utf-8"))
        return json.loads(plaintext.decode("utf-8"))
