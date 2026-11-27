# MediVora AI — KMS, Envelope Encryption & Secret Management (Phase 6C Task 6C.5)

## 1. Key Hierarchy & Envelope Architecture
- **KEK (Key Encryption Key):**
  - **Local Development / Test Mode (`KMS_PROVIDER=local`):** [`LocalDevKeyManagementProvider`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/core/kms_secrets.py) derives a versioned 256-bit KEK via HKDF-SHA256 and wraps/unwraps random per-record DEKs with AES-256-GCM.
  - **AWS Production Target (`KMS_PROVIDER=aws_kms`):** [`AwsKmsKeyManagementProvider`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/core/kms_secrets.py) delegates `GenerateDataKey(KeySpec="AES_256")` and `Decrypt` over IAM-scoped TLS to the rotating AWS KMS CMK defined in [`modules/kms`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/infrastructure/terraform/modules/kms/main.tf).
- **DEK (Data Encryption Key):** Each encrypted predictive feature snapshot generates a fresh random 32-byte AES-256-GCM DEK (`MVENV1` binary envelope wrapped inside the strict 6-key JSONB structure validated by PostgreSQL `ck_ml_predictions_snapshot_envelope`).
- **EncryptionContext & AAD Binding:** Every `GenerateDataKey` and `Decrypt` binds `{"organization_id": ..., "purpose": "feature_snapshot", "aad_context": ...}` cleanly as authenticated additional data; cross-tenant decryption attempts fail closed (`KeyManagementError`).

## 2. Key Rotation & Multi-Version Compatibility
- Multi-version keyrings (`FEATURE_SNAPSHOT_KEYRING_JSON`) + online `rotate_key_version()` promote a new active KEK version (`v2`, `v6c-rotated`) while retaining prior versions for zero-downtime decryption of historical `"1"`/`"v1"` snapshots.
- Admin endpoint `POST /api/v1/security/kms/rotate-key` records `KMS_KEY_ROTATED` into the tamper-evident audit chain without returning any key bytes.

## 3. Secret Retrieval & Log Redaction
- `SecretProvider` separates `LocalEnvSecretProvider` (`SECRET_PROVIDER=env`) from `AwsSecretsManagerProvider` (`SECRET_PROVIDER=aws_secrets_manager`), backed by separate AWS Secrets Manager IAM boundaries (`app-secrets` for ECS tasks vs `migration-secrets` for the one-off `migrate` task; defined in Terraform IaC, unprovisioned in AWS).
- `SensitiveLogRedactionFilter` is installed on root, API, and `uvicorn.access` loggers in [`main.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/main.py) to mask Bearer JWTs, passwords, PostgreSQL DSN credentials, and government ID patterns before output.

> [!NOTE]
> Live AWS KMS hardware key operations and AWS Secrets Manager IAM calls are implemented via `boto3` and Terraform, but are **not verified against a live AWS account** in Phase 6C; offline tests verify `LocalDevKeyManagementProvider` envelope wrapping, AAD binding, rotation, and fail-closed startup guards.
