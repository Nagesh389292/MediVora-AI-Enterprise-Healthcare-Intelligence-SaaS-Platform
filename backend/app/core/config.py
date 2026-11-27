from pathlib import Path
from typing import List, Optional
from urllib.parse import urlparse
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
_DEFAULT_DB_FILE = (_ROOT_DIR / "medivora.db").as_posix()
_DEFAULT_DB_URL = f"sqlite+aiosqlite:///{_DEFAULT_DB_FILE}"


class Settings(BaseSettings):
    ENVIRONMENT: str = "development"
    PROJECT_NAME: str = "MediVora AI"
    API_V1_PREFIX: str = "/api/v1"

    # Security
    SECRET_KEY: str = "medivora-super-secret-key-change-in-production-min-32-chars"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    ALGORITHM: str = "HS256"
    AUTH_RATE_LIMIT_MAX_FAILURES: int = 5
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = 60
    AUTH_IP_BURST_LIMIT: int = 120

    # Database (Runtime least-privilege URL vs Migration deployer URL)
    DATABASE_URL: str = _DEFAULT_DB_URL
    MIGRATION_DATABASE_URL: Optional[str] = None
    SQL_ECHO: bool = False
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 15
    DB_POOL_RECYCLE_SECONDS: int = 1800
    POSTGRES_SERVER: str = "localhost"
    POSTGRES_PORT: int = 5433
    POSTGRES_USER: str = "medivora_app"
    POSTGRES_PASSWORD: str = ""
    POSTGRES_DB: str = "medivora_db"

    # Redis Cache / Distributed Coordination
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: Optional[str] = None
    REQUIRE_REDIS_READINESS: bool = False

    # Institutional Identity Trust Chain & Governance Cryptography (Phase 5 + Phase 6C)
    INSTITUTIONAL_IDP_ISSUER: str = "https://idp.medivora.local"
    INSTITUTIONAL_IDP_AUDIENCE: str = "medivora-governance-api"
    INSTITUTIONAL_IDP_DISCOVERY_URL: Optional[str] = None
    INSTITUTIONAL_IDP_JWKS_URL: Optional[str] = None
    INSTITUTIONAL_IDP_JWKS_JSON: Optional[str] = None
    INSTITUTIONAL_IDP_JWKS_CACHE_TTL_SECONDS: int = 300
    INSTITUTIONAL_IDP_REQUIRED: bool = False  # Fail closed on missing IdP config when True
    OIDC_REQUIRE_MFA: bool = False
    ALLOW_LOCAL_PASSWORD_AUTH: bool = True

    # KMS, Secrets Manager & Healthcare Privacy Governance (Phase 6C)
    KMS_PROVIDER: str = "local"  # "local" or "aws_kms"
    SECRET_PROVIDER: str = "env"  # "env" or "aws_secrets_manager"
    AWS_REGION: str = "ap-south-1"
    AWS_SECRET_NAME: Optional[str] = None
    ENABLE_ENVELOPE_ENCRYPTION: bool = True
    FEATURE_SNAPSHOT_KEYRING_JSON: Optional[str] = None
    PHI_RETENTION_DAYS: int = 2555  # 7 years healthcare baseline (configurable)
    BREAK_GLASS_MAX_DURATION_MINUTES: int = 240

    GOVERNANCE_ASSERTION_ISSUER: str = "medivora-auth-authority"
    GOVERNANCE_ASSERTION_SIGNING_KEY_ID: str = "key-2026-dev-v1"
    GOVERNANCE_ASSERTION_SIGNING_SECRET: str = "medivora-dev-assertion-signing-key-min-32b"
    GOVERNANCE_ASSERTION_TTL_SECONDS: int = 120

    FEATURE_SNAPSHOT_ENCRYPTION_KEY_ID: str = "kms-snap-2026-01"
    FEATURE_SNAPSHOT_ENCRYPTION_KEY_VERSION: str = "1"
    # 32-byte AES-256 key in base64 (dev default ONLY; blocked in production)
    FEATURE_SNAPSHOT_ENCRYPTION_KEY_B64: str = "bWVkaXZvcmEtZGV2LWZlYXR1cmUtc25hcHNob3QtMzI="

    # CORS
    CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000"
    ]

    # ML & Clinical Governance
    ML_MODEL_REGISTRY_PATH: str = "./ml/registry"
    ENABLE_SHAP_EXPLAINABILITY: bool = True

    # Production MLOps Controls (Phase 6D)
    MLFLOW_ENABLED: bool = False
    MLFLOW_TRACKING_URI: str = "sqlite:///./mlflow_tracking.db"
    ML_MODEL_ARTIFACT_S3_BUCKET: Optional[str] = None
    ML_MODEL_CACHE_DIR: Optional[str] = None
    ML_MODEL_CACHE_MAX_ITEMS: int = 16
    ML_ARTIFACT_SIGNATURE_SECRET: Optional[str] = None
    ML_REQUIRE_ARTIFACT_SIGNATURE: bool = False
    ML_INFERENCE_TIMEOUT_SECONDS: float = 5.0
    ML_INFERENCE_MAX_CONCURRENCY: int = 8
    ML_DRIFT_WORKER_ENABLED: bool = True
    ML_DRIFT_WORKER_INTERVAL_SECONDS: int = 3600

    # Healthcare Interoperability (Phase 6E)
    FHIR_SERVER_VERSION: str = "4.0.1"
    SMART_ENABLED: bool = True
    SMART_ISSUER: Optional[str] = None
    ABDM_MODE: str = "SYNTHETIC_READINESS_ONLY"
    HL7_MAX_RETRIES: int = 3

    # Email & Outbox Delivery Provider Configuration (Phase 4 Task 3)
    EMAIL_PROVIDER: str = "unconfigured"
    SMTP_HOST: Optional[str] = None
    SMTP_PORT: int = 587
    SMTP_USER: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None
    SMTP_USE_TLS: bool = True
    EMAIL_FROM_ADDRESS: str = "noreply@medivora.health"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore"
    )

    def validate_production_secrets(self) -> None:
        """Validate core production secrets and reject privileged database runtime roles."""
        insecure_defaults = {
            "medivora-super-secret-key-change-in-production-min-32-chars",
            "medivora-super-secret-dev-key-change-in-production-2026",
            "medivora-dev-assertion-signing-key-min-32b",
            "bWVkaXZvcmEtZGV2LWZlYXR1cmUtc25hcHNob3QtMzI=",
            "medivora_secure_pass",
            "changeme",
            "secret",
        }
        if self.ENVIRONMENT.strip().lower() == "production":
            if self.SECRET_KEY in insecure_defaults or len(self.SECRET_KEY.strip()) < 32:
                raise RuntimeError(
                    "Unsafe production configuration: SECRET_KEY must be set to a strong >=32-char secret in production."
                )
            parsed = urlparse(self.DATABASE_URL)
            runtime_user = (parsed.username or "").strip().lower()
            if runtime_user in {"medivora", "postgres", "medivora_deployer", "root"}:
                raise RuntimeError(
                    f"Unsafe production configuration: runtime DATABASE_URL cannot use privileged role '{runtime_user}'. Use least-privilege 'medivora_app'."
                )

    def validate_phase5_production_security(self) -> None:
        """Fail closed on Phase 5 cryptographic secrets, SQLite fallback, or non-least-privilege DB configs in production."""
        self.validate_production_secrets()
        insecure_defaults = {
            "medivora-super-secret-key-change-in-production-min-32-chars",
            "medivora-super-secret-dev-key-change-in-production-2026",
            "medivora-dev-assertion-signing-key-min-32b",
            "bWVkaXZvcmEtZGV2LWZlYXR1cmUtc25hcHNob3QtMzI=",
            "medivora_secure_pass",
            "changeme",
            "secret",
        }
        if self.ENVIRONMENT.strip().lower() == "production":
            if self.GOVERNANCE_ASSERTION_SIGNING_SECRET in insecure_defaults or len(self.GOVERNANCE_ASSERTION_SIGNING_SECRET.strip()) < 32:
                raise RuntimeError(
                    "Unsafe production configuration: GOVERNANCE_ASSERTION_SIGNING_SECRET must be a strong >=32-char secret."
                )
            if self.FEATURE_SNAPSHOT_ENCRYPTION_KEY_B64 in insecure_defaults:
                raise RuntimeError(
                    "Unsafe production configuration: FEATURE_SNAPSHOT_ENCRYPTION_KEY_B64 cannot use the dev placeholder key."
                )
            parsed = urlparse(self.DATABASE_URL)
            runtime_user = (parsed.username or self.POSTGRES_USER or "").strip().lower()
            runtime_pass = parsed.password or self.POSTGRES_PASSWORD or ""
            if parsed.scheme.startswith("sqlite"):
                raise RuntimeError("Unsafe production configuration: SQLite is prohibited in production.")
            if runtime_user != "medivora_app":
                raise RuntimeError(
                    f"Unsafe production configuration: Phase 5 runtime DATABASE_URL must use least-privilege role 'medivora_app' (got '{runtime_user}')."
                )
            if runtime_pass in insecure_defaults or len(runtime_pass) < 12:
                raise RuntimeError(
                    "Unsafe production configuration: runtime database password must be externalized and >=12 chars."
                )
            if self.INSTITUTIONAL_IDP_REQUIRED and not (
                self.INSTITUTIONAL_IDP_JWKS_URL
                or self.INSTITUTIONAL_IDP_JWKS_JSON
                or self.INSTITUTIONAL_IDP_DISCOVERY_URL
            ):
                raise RuntimeError(
                    "Unsafe production configuration: INSTITUTIONAL_IDP_REQUIRED=true requires OIDC JWKS URL, JSON, or discovery URL."
                )
            if self.KMS_PROVIDER.strip().lower() == "aws_kms" and not self.FEATURE_SNAPSHOT_ENCRYPTION_KEY_ID.strip():
                raise RuntimeError(
                    "Unsafe production configuration: KMS_PROVIDER=aws_kms requires FEATURE_SNAPSHOT_ENCRYPTION_KEY_ID (KMS KeyId/ARN)."
                )


settings = Settings()
