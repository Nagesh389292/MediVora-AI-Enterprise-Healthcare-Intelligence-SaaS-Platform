"""
Structured JSON Logging & Strict PHI/PII Redaction Filter (Phase 6G).

Guarantees:
- Emits single-line structured JSON with ISO-8601 UTC timestamp, log level, correlation ID,
  trace/span IDs, service name, and redacted message.
- Scrubs MRNs (MRN-*), patient names, SSNs, Aadhaar/ABHA IDs (XX-XXXX-XXXX-XXXX),
  phone numbers, email addresses, JWT bearer tokens, API keys, passwords, DB credentials,
  and PEM private keys before log emission.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import re
from typing import Any, Dict, Iterable, Optional, Tuple

from app.core.config import settings
from app.core.telemetry import correlation_id_ctx, span_id_ctx, trace_id_ctx

_SENSITIVE_FIELD_KEYS = frozenset(
    {
        "patient_name",
        "first_name",
        "last_name",
        "full_name",
        "mrn",
        "email",
        "phone",
        "ssn",
        "abha_id",
        "aadhaar",
        "password",
        "token",
        "access_token",
        "refresh_token",
        "authorization",
        "api_key",
        "secret",
        "secret_key",
        "signing_secret",
    }
)

_REDACTION_RULES: Tuple[Tuple[re.Pattern[str], str], ...] = (
    # PEM private keys
    (
        re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"),
        "[REDACTED_PEM]",
    ),
    # Bearer JWTs and standalone HS/RS JWTs (3 base64url segments starting with eyJ)
    (
        re.compile(r"Bearer\s+[A-Za-z0-9\-_=]+\.[A-Za-z0-9\-_=]+\.[A-Za-z0-9\-_=]+", re.I),
        "Bearer [REDACTED_JWT]",
    ),
    (
        re.compile(r"\beyJ[A-Za-z0-9\-_=]{4,}\.[A-Za-z0-9\-_=]{4,}\.[A-Za-z0-9\-_=]{4,}\b"),
        "[REDACTED_JWT]",
    ),
    # Database DSN credentials
    (
        re.compile(r"postgresql(?:\+\w+)?://[^:\s]+:[^@\s]+@", re.I),
        "postgresql://[REDACTED_CRED]@",
    ),
    # Explicit API keys / AWS keys / Stripe-style or generic api_key/secret assignments
    (
        re.compile(r"\b(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{8,}\b"),
        "[REDACTED_API_KEY]",
    ),
    (
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        "[REDACTED_API_KEY]",
    ),
    (
        re.compile(
            r"(api[-_]?key|x-api-key|secret[-_]?key|signing[-_]?secret|password|refresh[-_]?token|access[-_]?token)\s*[=:]\s*['\"]?[^\s,;'\"]+",
            re.I,
        ),
        r"\1=[REDACTED_API_KEY]",
    ),
    # Medical Record Numbers (MRN-12345, MRN_ALPHA_01, mrn=...)
    (
        re.compile(r"\bMRN[-_:][A-Za-z0-9][A-Za-z0-9_-]*\b", re.I),
        "[REDACTED_MRN]",
    ),
    (
        re.compile(r"(mrn)\s*[=:]\s*['\"]?[A-Za-z0-9_-]+['\"]?", re.I),
        r"\1=[REDACTED_MRN]",
    ),
    # Aadhaar / ABHA identifiers: XX-XXXX-XXXX-XXXX or 12-digit XXXX-XXXX-XXXX
    (
        re.compile(r"\b\d{2}-\d{4}-\d{4}-\d{4}\b"),
        "[REDACTED_ABHA_ID]",
    ),
    (
        re.compile(r"\b\d{4}[\s-]\d{4}[\s-]\d{4}\b"),
        "[REDACTED_ABHA_ID]",
    ),
    # US SSN: XXX-XX-XXXX
    (
        re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
        "[REDACTED_SSN]",
    ),
    # Email addresses
    (
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    # Phone numbers (explicit +country code or XXX-XXX-XXXX / (XXX) XXX-XXXX; avoids YYYY-MM-DD dates)
    (
        re.compile(r"(?<!\w)\+\d{1,3}[\s.-]?(?:\(?\d{2,5}\)?[\s.-]?){2,3}\d{3,5}\b"),
        "[REDACTED_PHONE]",
    ),
    (
        re.compile(r"(?<!\d)(?:\(\d{3}\)\s*|\b\d{3}[-.])\d{3}[-.]\d{4}\b"),
        "[REDACTED_PHONE]",
    ),
    # Contextual patient/person names in key-value pairs, JSON snippets, or clinical salutations
    (
        re.compile(
            r'(["\']?(?:patient_name|first_name|last_name|full_name)["\']?\s*[:=]\s*["\'])([^"\']+)(["\'])',
            re.I,
        ),
        r"\1[REDACTED_NAME]\3",
    ),
    (
        re.compile(
            r"\b(patient_name|first_name|last_name|full_name)\s*=\s*([A-Z][a-zA-Z'-]+(?:\s+[A-Z][a-zA-Z'-]+){0,2})"
        ),
        r"\1=[REDACTED_NAME]",
    ),
    (
        re.compile(r"\b(?:Patient|Mr\.?|Mrs\.?|Ms\.?)\s+[A-Z][a-z]{1,25}(?:\s+[A-Z][a-z]{1,25}){1,2}\b"),
        "[REDACTED_NAME]",
    ),
)


def sanitize_log_text(value: str) -> str:
    """Scrub all PHI/PII and secret patterns from an arbitrary log string."""
    out = value
    for pattern, replacement in _REDACTION_RULES:
        out = pattern.sub(replacement, out)
    return out


def sanitize_log_value(value: Any) -> Any:
    """Recursively redact sensitive strings and dictionary keys."""
    if isinstance(value, str):
        return sanitize_log_text(value)
    if isinstance(value, dict):
        sanitized: Dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            if key_str.lower() in _SENSITIVE_FIELD_KEYS:
                sanitized[key_str] = "[REDACTED_PHI]"
            else:
                sanitized[key_str] = sanitize_log_value(v)
        return sanitized
    if isinstance(value, (list, tuple)):
        return [sanitize_log_value(item) for item in value]
    return value


class PhiPiiRedactionFilter(logging.Filter):
    """Logging filter that strips PHI/PII and secrets from LogRecord messages and arguments."""

    @classmethod
    def sanitize_text(cls, value: str) -> str:
        return sanitize_log_text(value)

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            sanitized = sanitize_log_text(rendered)
            if sanitized != rendered:
                record.msg = sanitized
                record.args = ()
            if record.exc_text:
                record.exc_text = sanitize_log_text(record.exc_text)
        except (TypeError, ValueError):
            return True
        return True


class JsonLogFormatter(logging.Formatter):
    """Structured single-line JSON log formatter enriched with correlation & OTel trace IDs."""

    def __init__(self, service_name: str = "medivora-ai") -> None:
        super().__init__()
        self.service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        corr_id = getattr(record, "correlation_id", None) or correlation_id_ctx.get()
        trace_id = getattr(record, "trace_id", None) or trace_id_ctx.get()
        span_id = getattr(record, "span_id", None) or span_id_ctx.get()

        message = sanitize_log_text(record.getMessage())
        payload: Dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "service": self.service_name,
            "environment": settings.ENVIRONMENT,
            "correlation_id": corr_id,
            "trace_id": trace_id,
            "span_id": span_id,
            "message": message,
        }
        if record.exc_info:
            payload["exception"] = sanitize_log_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(
    service_name: str = "medivora-ai",
    level: Optional[int] = None,
    logger_names: Iterable[str] = ("", "medivora.api", "uvicorn.access", "uvicorn.error"),
) -> PhiPiiRedactionFilter:
    """
    Configure structured JSON formatting and PHI/PII redaction idempotently without
    removing pytest LogCaptureHandler instances.
    """
    redactor = PhiPiiRedactionFilter()
    formatter = JsonLogFormatter(service_name=service_name)
    target_level = level if level is not None else logging.INFO

    root = logging.getLogger()
    root.setLevel(target_level)
    has_stream_json = any(
        isinstance(h, logging.StreamHandler) and isinstance(h.formatter, JsonLogFormatter)
        for h in root.handlers
    )
    if not has_stream_json:
        handler = logging.StreamHandler()
        handler.setFormatter(formatter)
        handler.addFilter(redactor)
        root.addHandler(handler)

    for existing_handler in root.handlers:
        if not any(isinstance(f, PhiPiiRedactionFilter) for f in existing_handler.filters):
            existing_handler.addFilter(redactor)

    for name in logger_names:
        target_logger = logging.getLogger(name)
        if not any(isinstance(f, PhiPiiRedactionFilter) for f in target_logger.filters):
            target_logger.addFilter(redactor)
        for existing_handler in target_logger.handlers:
            if not any(isinstance(f, PhiPiiRedactionFilter) for f in existing_handler.filters):
                existing_handler.addFilter(redactor)

    return redactor
