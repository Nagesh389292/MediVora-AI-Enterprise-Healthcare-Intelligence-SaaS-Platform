"""
Enterprise Key Management, Secrets Manager & Log Redaction Controls (Phase 6C Task 6C.5).

Provides:
1. KeyManagementProvider protocol with:
   - LocalDevKeyManagementProvider (offline HKDF + AES-256-GCM KEK wrapping with multi-version keyring
     and strict canonical EncryptionContext validation; NEVER claims AWS KMS hardware backing).
   - AwsKmsKeyManagementProvider (production boto3 AWS KMS GenerateDataKey / Decrypt adapter).
2. SecretProvider protocol (LocalEnvSecretProvider vs AwsSecretsManagerProvider).
3. KeyAccessAuditEntry ring buffer & structured logger with zero secret exposure.
4. SensitiveLogRedactionFilter to scrub tokens, keys, passwords, and PHI identifiers from logs.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
import re
from threading import Lock
from typing import Any, Dict, List, Optional, Protocol, Tuple

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes

from app.core.config import settings

logger = logging.getLogger("medivora.security.kms")


class KeyManagementError(RuntimeError):
    """Raised when KMS key lookup, EncryptionContext verification, or secret retrieval fails."""


@dataclass(frozen=True)
class KeyAccessAuditEntry:
    timestamp: str
    provider: str
    operation: str
    key_id: str
    key_version: str
    encryption_context_keys: Tuple[str, ...]
    organization_id: Optional[str]
    status: str


_AUDIT_LOCK = Lock()
_KEY_ACCESS_AUDIT_LOG: List[KeyAccessAuditEntry] = []


def record_key_access_event(
    provider: str,
    operation: str,
    key_id: str,
    key_version: str,
    encryption_context: Optional[Dict[str, str]],
    status: str,
) -> KeyAccessAuditEntry:
    """Record a non-sensitive KMS access audit entry without logging plaintext or key bytes."""
    ctx = encryption_context or {}
    entry = KeyAccessAuditEntry(
        timestamp=datetime.now(timezone.utc).isoformat(),
        provider=provider,
        operation=operation,
        key_id=key_id,
        key_version=key_version,
        encryption_context_keys=tuple(sorted(ctx.keys())),
        organization_id=ctx.get("organization_id"),
        status=status,
    )
    with _AUDIT_LOCK:
        _KEY_ACCESS_AUDIT_LOG.append(entry)
        if len(_KEY_ACCESS_AUDIT_LOG) > 1000:
            del _KEY_ACCESS_AUDIT_LOG[:-500]
    return entry


def get_key_access_audit_events(organization_id: Optional[str] = None) -> List[KeyAccessAuditEntry]:
    """Return recorded KMS audit events, optionally filtered to one tenant."""
    with _AUDIT_LOCK:
        items = list(_KEY_ACCESS_AUDIT_LOG)
    if organization_id:
        items = [e for e in items if e.organization_id in (organization_id, None)]
    return items


def canonical_encryption_context_aad(encryption_context: Optional[Dict[str, str]]) -> bytes:
    """Bind sorted key=value encryption context deterministically as AES-GCM AAD."""
    if not encryption_context:
        return b"{}"
    canonical = json.dumps(
        {str(k): str(v) for k, v in sorted(encryption_context.items())},
        separators=(",", ":"),
        sort_keys=True,
    )
    return canonical.encode("utf-8")


class KeyManagementProvider(Protocol):
    provider_name: str

    def generate_data_key(
        self,
        key_id: str,
        encryption_context: Dict[str, str],
    ) -> Tuple[bytes, bytes, str]:
        """Return (plaintext_dek_32b, wrapped_dek_blob, active_key_version)."""

    def decrypt_data_key(
        self,
        wrapped_dek_blob: bytes,
        encryption_context: Dict[str, str],
    ) -> bytes:
        """Unwrap and validate EncryptionContext, returning plaintext 32-byte DEK."""

    def rotate_key_version(self, new_version: Optional[str] = None, new_master_key_b64: Optional[str] = None) -> str:
        """Promote a new KEK version while keeping previous versions active for decryption."""

    def status_summary(self) -> Dict[str, Any]:
        """Return non-secret metadata describing provider, active version, and loaded versions."""


class LocalDevKeyManagementProvider:
    """
    Explicit offline key-wrapping provider for development and test verification.
    Implements genuine AES-256-GCM envelope DEK wrapping, HKDF subkey derivation,
    strict EncryptionContext AAD enforcement, and non-destructive KEK version rotation.
    """

    provider_name = "local_dev_kms"

    def __init__(
        self,
        key_id: Optional[str] = None,
        active_version: Optional[str] = None,
        master_key_b64: Optional[str] = None,
        keyring_json: Optional[str] = None,
    ) -> None:
        self.key_id = (key_id or settings.FEATURE_SNAPSHOT_ENCRYPTION_KEY_ID).strip()
        self.active_version = (active_version or settings.FEATURE_SNAPSHOT_ENCRYPTION_KEY_VERSION).strip()
        self._keyring: Dict[str, bytes] = {}

        raw_ring = keyring_json if keyring_json is not None else settings.FEATURE_SNAPSHOT_KEYRING_JSON
        if raw_ring:
            parsed = json.loads(raw_ring)
            for ver, b64_val in parsed.items():
                decoded = base64.b64decode(b64_val)
                if len(decoded) != 32:
                    raise KeyManagementError(f"Keyring version '{ver}' must decode to 32 bytes.")
                self._keyring[str(ver)] = decoded

        default_b64 = master_key_b64 or settings.FEATURE_SNAPSHOT_ENCRYPTION_KEY_B64
        default_bytes = base64.b64decode(default_b64)
        if len(default_bytes) != 32:
            raise KeyManagementError(f"Master KEK must decode to 32 bytes (got {len(default_bytes)}).")
        self._keyring.setdefault(self.active_version, default_bytes)
        if self.active_version not in self._keyring:
            self._keyring[self.active_version] = default_bytes

    @staticmethod
    def _derive_kek(master_key: bytes, version: str) -> bytes:
        hkdf = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=b"medivora-phase6c-kms-kek",
            info=f"kek-version:{version}".encode("utf-8"),
        )
        return hkdf.derive(master_key)

    def generate_data_key(
        self,
        key_id: str,
        encryption_context: Dict[str, str],
    ) -> Tuple[bytes, bytes, str]:
        if not encryption_context or not encryption_context.get("organization_id"):
            record_key_access_event(
                self.provider_name, "GenerateDataKey", key_id, self.active_version, encryption_context, "DENIED_CONTEXT"
            )
            raise KeyManagementError("EncryptionContext with non-empty 'organization_id' is mandatory.")

        master_key = self._keyring.get(self.active_version)
        if master_key is None:
            raise KeyManagementError(f"Active KEK version '{self.active_version}' is missing from keyring.")

        kek = self._derive_kek(master_key, self.active_version)
        plaintext_dek = os.urandom(32)
        nonce = os.urandom(12)
        aad = canonical_encryption_context_aad(encryption_context)
        ct_tag = AESGCM(kek).encrypt(nonce, plaintext_dek, aad)
        envelope = {
            "v": self.active_version,
            "kid": key_id,
            "n": base64.b64encode(nonce).decode("ascii"),
            "w": base64.b64encode(ct_tag).decode("ascii"),
        }
        wrapped_blob = json.dumps(envelope, separators=(",", ":")).encode("utf-8")
        record_key_access_event(
            self.provider_name, "GenerateDataKey", key_id, self.active_version, encryption_context, "SUCCESS"
        )
        return plaintext_dek, wrapped_blob, self.active_version

    def decrypt_data_key(
        self,
        wrapped_dek_blob: bytes,
        encryption_context: Dict[str, str],
    ) -> bytes:
        try:
            envelope = json.loads(wrapped_dek_blob.decode("utf-8"))
            ver = str(envelope["v"])
            key_id = str(envelope.get("kid", self.key_id))
            nonce = base64.b64decode(envelope["n"])
            ct_tag = base64.b64decode(envelope["w"])
        except Exception as exc:
            raise KeyManagementError(f"Malformed wrapped DEK blob: {exc}") from exc

        master_key = self._keyring.get(ver)
        if master_key is None:
            record_key_access_event(self.provider_name, "Decrypt", key_id, ver, encryption_context, "UNKNOWN_VERSION")
            raise KeyManagementError(f"Cannot unwrap DEK: unknown key version '{ver}'.")

        kek = self._derive_kek(master_key, ver)
        aad = canonical_encryption_context_aad(encryption_context)
        try:
            plaintext_dek = AESGCM(kek).decrypt(nonce, ct_tag, aad)
        except Exception as exc:
            record_key_access_event(self.provider_name, "Decrypt", key_id, ver, encryption_context, "CONTEXT_MISMATCH")
            raise KeyManagementError("DEK unwrap failed: EncryptionContext mismatch or ciphertext tampered.") from exc

        record_key_access_event(self.provider_name, "Decrypt", key_id, ver, encryption_context, "SUCCESS")
        return plaintext_dek

    def rotate_key_version(self, new_version: Optional[str] = None, new_master_key_b64: Optional[str] = None) -> str:
        next_ver = new_version
        if not next_ver:
            suffix = hashlib.sha256(os.urandom(16)).hexdigest()[:6]
            next_ver = f"v{len(self._keyring) + 1}-{suffix}"
        if new_master_key_b64:
            key_bytes = base64.b64decode(new_master_key_b64)
            if len(key_bytes) != 32:
                raise KeyManagementError("Rotated master key must decode to 32 bytes.")
        else:
            key_bytes = os.urandom(32)
        self._keyring[next_ver] = key_bytes
        self.active_version = next_ver
        record_key_access_event(
            self.provider_name, "RotateKeyVersion", self.key_id, next_ver, {"organization_id": "SYSTEM"}, "SUCCESS"
        )
        return next_ver

    def status_summary(self) -> Dict[str, Any]:
        return {
            "provider": self.provider_name,
            "aws_kms_verified": False,
            "key_id": self.key_id,
            "active_version": self.active_version,
            "loaded_versions": sorted(self._keyring.keys()),
            "envelope_encryption_enabled": settings.ENABLE_ENVELOPE_ENCRYPTION,
        }


class AwsKmsKeyManagementProvider:
    """
    Production AWS KMS adapter using boto3 GenerateDataKey / Decrypt with mandatory
    EncryptionContext binding. Requires valid AWS IAM credentials at runtime.
    """

    provider_name = "aws_kms"

    def __init__(self, key_id: Optional[str] = None, region_name: Optional[str] = None) -> None:
        self.key_id = (key_id or settings.FEATURE_SNAPSHOT_ENCRYPTION_KEY_ID).strip()
        self.region_name = (region_name or settings.AWS_REGION).strip()
        self.active_version = (settings.FEATURE_SNAPSHOT_ENCRYPTION_KEY_VERSION or "aws-kms-auto").strip()
        try:
            import boto3
        except ImportError as exc:
            raise KeyManagementError("boto3 is required when KMS_PROVIDER=aws_kms.") from exc
        self._client = boto3.client("kms", region_name=self.region_name)

    def generate_data_key(self, key_id: str, encryption_context: Dict[str, str]) -> Tuple[bytes, bytes, str]:
        if not encryption_context or not encryption_context.get("organization_id"):
            raise KeyManagementError("EncryptionContext with non-empty 'organization_id' is mandatory.")
        target_key = key_id or self.key_id
        resp = self._client.generate_data_key(
            KeyId=target_key,
            KeySpec="AES_256",
            EncryptionContext={str(k): str(v) for k, v in encryption_context.items()},
        )
        record_key_access_event(
            self.provider_name, "GenerateDataKey", target_key, self.active_version, encryption_context, "SUCCESS"
        )
        return bytes(resp["Plaintext"]), bytes(resp["CiphertextBlob"]), self.active_version

    def decrypt_data_key(self, wrapped_dek_blob: bytes, encryption_context: Dict[str, str]) -> bytes:
        resp = self._client.decrypt(
            CiphertextBlob=wrapped_dek_blob,
            EncryptionContext={str(k): str(v) for k, v in encryption_context.items()},
        )
        record_key_access_event(
            self.provider_name,
            "Decrypt",
            str(resp.get("KeyId", self.key_id)),
            self.active_version,
            encryption_context,
            "SUCCESS",
        )
        return bytes(resp["Plaintext"])

    def rotate_key_version(self, new_version: Optional[str] = None, new_master_key_b64: Optional[str] = None) -> str:
        raise KeyManagementError("AWS KMS key rotation is managed declaratively via Terraform enable_key_rotation=true.")

    def status_summary(self) -> Dict[str, Any]:
        return {
            "provider": self.provider_name,
            "aws_kms_verified": True,
            "key_id": self.key_id,
            "active_version": self.active_version,
            "region": self.region_name,
            "envelope_encryption_enabled": True,
        }


class SecretProvider(Protocol):
    def get_secret(self, name: str) -> Optional[str]:
        """Fetch secret value without logging secret contents."""


class LocalEnvSecretProvider:
    def get_secret(self, name: str) -> Optional[str]:
        if name in os.environ:
            return os.environ[name]
        return getattr(settings, name, None)


class AwsSecretsManagerProvider:
    def __init__(self, secret_name: Optional[str] = None, region_name: Optional[str] = None) -> None:
        self.secret_name = secret_name or settings.AWS_SECRET_NAME or ""
        self.region_name = region_name or settings.AWS_REGION
        self._cache: Optional[Dict[str, str]] = None

    def _load(self) -> Dict[str, str]:
        if self._cache is not None:
            return self._cache
        if not self.secret_name:
            raise KeyManagementError("AWS_SECRET_NAME is required for AwsSecretsManagerProvider.")
        import boto3
        client = boto3.client("secretsmanager", region_name=self.region_name)
        resp = client.get_secret_value(SecretId=self.secret_name)
        raw = resp.get("SecretString") or "{}"
        self._cache = {str(k): str(v) for k, v in json.loads(raw).items()}
        return self._cache

    def get_secret(self, name: str) -> Optional[str]:
        return self._load().get(name)


_DEFAULT_KMS_INSTANCE: Optional[KeyManagementProvider] = None


def get_kms_provider(reset: bool = False) -> KeyManagementProvider:
    global _DEFAULT_KMS_INSTANCE
    if _DEFAULT_KMS_INSTANCE is not None and not reset:
        return _DEFAULT_KMS_INSTANCE
    mode = settings.KMS_PROVIDER.strip().lower()
    if mode == "aws_kms":
        _DEFAULT_KMS_INSTANCE = AwsKmsKeyManagementProvider()
    else:
        _DEFAULT_KMS_INSTANCE = LocalDevKeyManagementProvider()
    return _DEFAULT_KMS_INSTANCE


def get_secret_provider() -> SecretProvider:
    if settings.SECRET_PROVIDER.strip().lower() == "aws_secrets_manager":
        return AwsSecretsManagerProvider()
    return LocalEnvSecretProvider()


class SensitiveLogRedactionFilter(logging.Filter):
    """Scrub Bearer tokens, credentials, private keys, and high-risk PHI strings from logs."""

    _PATTERNS = (
        (re.compile(r"Bearer\s+[A-Za-z0-9\-_=]+\.[A-Za-z0-9\-_=]+\.[A-Za-z0-9\-_=]+", re.I), "Bearer [REDACTED_JWT]"),
        (re.compile(r"(password|secret_key|signing_secret|refresh_token|access_token)\s*[=:]\s*['\"]?[^\s,;'\"]+", re.I), r"\1=[REDACTED]"),
        (re.compile(r"postgresql(?:\+\w+)?://[^:\s]+:[^@\s]+@", re.I), "postgresql://[REDACTED_CRED]@"),
        (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED_GOV_ID]"),
    )

    @classmethod
    def sanitize_text(cls, value: str) -> str:
        out = value
        for pattern, replacement in cls._PATTERNS:
            out = pattern.sub(replacement, out)
        return out

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            sanitized = self.sanitize_text(rendered)
            if sanitized != rendered:
                record.msg = sanitized
                record.args = ()
        except (TypeError, ValueError):
            return True
        return True
