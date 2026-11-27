"""
Phase 6G Wave 1 Observability, Tracing, Metrics & PHI/PII Redaction Verification Suite.
"""
from __future__ import annotations

import io
import json
import logging
import re
from datetime import datetime
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from prometheus_client import REGISTRY
from sqlalchemy.pool import NullPool

from app.core.logging import (
    JsonLogFormatter,
    PhiPiiRedactionFilter,
    configure_logging,
    sanitize_log_text,
    sanitize_log_value,
)
from app.core.telemetry import (
    correlation_id_ctx,
    init_tracer,
    observe_inference,
    record_interop_message,
    record_worker_event,
    set_interop_dlq_count,
    set_worker_dlq_backlog,
    span_id_ctx,
    trace_id_ctx,
    update_db_pool_metrics,
)
from app.main import app


@pytest.mark.asyncio
async def test_prometheus_metrics_exposition_and_cardinality_protection():
    # Record representative worker, inference, interop, and pool metrics
    record_worker_event("notification_dispatcher", "delivered")
    set_worker_dlq_backlog("notification_outbox", 2)
    observe_inference("30D_UNPLANNED_READMISSION", "v1.1.0", 0.042, abstention_reason="LOW_COMPLETENESS")
    record_interop_message("HL7_V2", "ADT^A01", "PROCESSED")
    set_interop_dlq_count(1)

    fake_pool = SimpleNamespace(size=lambda: 10, checkedout=lambda: 3)
    in_use, pool_sz = update_db_pool_metrics(SimpleNamespace(pool=fake_pool))
    assert (in_use, pool_sz) == (3, 10)
    assert update_db_pool_metrics(SimpleNamespace(pool=NullPool(lambda: None))) == (0, 0)

    before_health = REGISTRY.get_sample_value(
        "medivora_http_requests_total",
        {"method": "GET", "endpoint": "/health/live", "status_code": "200"},
    ) or 0.0
    before_interop = REGISTRY.get_sample_value(
        "medivora_interop_messages_total",
        {"protocol": "HL7_V2", "message_type": "ADT^A01", "status": "PROCESSED"},
    ) or 0.0

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Trigger live endpoint, parameterized FHIR endpoint (401 before DB), and arbitrary unmatched 404
        live_resp = await client.get("/health/live")
        assert live_resp.status_code == 200

        fhir_401 = await client.get("/api/v1/fhir/Patient/sensitive-mrn-secret-id-98765")
        assert fhir_401.status_code == 401

        unmatched_404 = await client.get("/arbitrary/raw-patient-id-123456")
        assert unmatched_404.status_code == 404

        record_interop_message("HL7_V2", "ADT^A01", "PROCESSED")

        metrics_resp = await client.get("/metrics")
        assert metrics_resp.status_code == 200
        assert "text/plain" in metrics_resp.headers["content-type"]
        body = metrics_resp.text

    expected_metrics = (
        "medivora_http_requests_total",
        "medivora_http_request_duration_seconds",
        "medivora_db_pool_in_use",
        "medivora_db_pool_size",
        "medivora_worker_events_total",
        "medivora_worker_dlq_backlog",
        "medivora_inference_duration_seconds",
        "medivora_inference_abstentions_total",
        "medivora_interop_messages_total",
        "medivora_interop_dlq_count",
    )
    for metric_name in expected_metrics:
        assert metric_name in body, f"Missing Prometheus metric {metric_name}"

    # Verify parameterized template & unmatched normalization (never raw path IDs!)
    assert 'endpoint="/api/v1/fhir/{resource_type}/{resource_id}"' in body
    assert 'endpoint="unmatched"' in body
    assert "sensitive-mrn-secret-id-98765" not in body
    assert "raw-patient-id-123456" not in body

    after_health = REGISTRY.get_sample_value(
        "medivora_http_requests_total",
        {"method": "GET", "endpoint": "/health/live", "status_code": "200"},
    )
    after_interop = REGISTRY.get_sample_value(
        "medivora_interop_messages_total",
        {"protocol": "HL7_V2", "message_type": "ADT^A01", "status": "PROCESSED"},
    )
    assert after_health is not None and after_health >= before_health + 1.0
    assert after_interop is not None and after_interop >= before_interop + 1.0


@pytest.mark.asyncio
async def test_correlation_id_and_opentelemetry_trace_propagation():
    tracer = init_tracer("medivora-ai")
    assert tracer is not None

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Explicit valid X-Correlation-ID + W3C traceparent
        parent_trace_id = "4bf92f3577b34da6a3ce929d0e0e4736"
        parent_span_id = "00f067aa0ba902b7"
        resp = await client.get(
            "/health/live",
            headers={
                "X-Correlation-ID": "corr-p6g-trace-001",
                "traceparent": f"00-{parent_trace_id}-{parent_span_id}-01",
            },
        )
        assert resp.status_code == 200
        assert resp.headers["x-correlation-id"] == "corr-p6g-trace-001"
        assert resp.headers["x-trace-id"] == parent_trace_id
        tp_parts = resp.headers["traceparent"].split("-")
        assert len(tp_parts) == 4
        assert tp_parts[0] == "00"
        assert tp_parts[1] == parent_trace_id
        assert re.fullmatch(r"[0-9a-f]{16}", tp_parts[2]) and tp_parts[2] != "0" * 16

        # 2. Missing X-Correlation-ID generates valid UUID hex
        gen_resp = await client.get("/health/live")
        assert gen_resp.status_code == 200
        generated_corr = gen_resp.headers["x-correlation-id"]
        assert re.fullmatch(r"[0-9a-f]{32}", generated_corr)

        # 3. Malformed / newline-injected correlation ID is rejected & replaced cleanly
        inj_resp = await client.get(
            "/health/live",
            headers={"X-Correlation-ID": "bad value with spaces and /slashes"},
        )
        assert inj_resp.status_code == 200
        assert inj_resp.headers["x-correlation-id"] != "bad value with spaces and /slashes"
        assert re.fullmatch(r"[0-9a-f]{32}", inj_resp.headers["x-correlation-id"])

    # 4. OTLP exporter optional branch in init_tracer (force=True) and restore non-OTLP tracer
    otlp_tracer = init_tracer("medivora-ai-otlp", otlp_endpoint="http://127.0.0.1:4318/v1/traces", force=True)
    assert otlp_tracer is not None
    init_tracer("medivora-ai", force=True)


def test_structured_json_logging_and_strict_phi_pii_redaction():
    # 1. Direct sanitize_log_text coverage across all PHI/PII & secret categories
    raw_msg = (
        "Patient Asha Verma (MRN-ALPHA-9901, mrn=PAT_442) "
        'patient_name=Rohan Sharma {"first_name": "Meera", "last_name": "Kulkarni"} '
        "SSN 123-45-6789 ABHA 12-3456-7890-1234 Aadhaar 1234 5678 9012 "
        "phone +91-9876543210 alt (555) 234-5678 email asha.verma@hospital.org "
        "Authorization Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c3ItMSJ9.abc123sig "
        "rawjwt=eyJhbGciOiJSUzI1NiJ9.eyJpc3MiOiJpZHAifQ.xyz987sig "
        "sk_live_supersecret999 AKIAIOSFODNN7EXAMPLE api_key=key_secret_123 password=Pass!23 "
        "postgresql+asyncpg://medivora:TopSecretPass@localhost:5433/db "
        "-----BEGIN PRIVATE KEY-----\nMIIBVwIBADANBgkqhkiG9w0BAQEF\n-----END PRIVATE KEY-----"
    )
    redacted = sanitize_log_text(raw_msg)

    for forbidden in (
        "Asha Verma",
        "MRN-ALPHA-9901",
        "PAT_442",
        "Rohan Sharma",
        "Meera",
        "Kulkarni",
        "123-45-6789",
        "12-3456-7890-1234",
        "1234 5678 9012",
        "9876543210",
        "(555) 234-5678",
        "asha.verma@hospital.org",
        "eyJhbGciOiJIUzI1NiJ9",
        "eyJhbGciOiJSUzI1NiJ9",
        "sk_live_supersecret999",
        "AKIAIOSFODNN7EXAMPLE",
        "key_secret_123",
        "Pass!23",
        "TopSecretPass",
        "MIIBVwIBADANBgkqhkiG9w0BAQEF",
    ):
        assert forbidden not in redacted, f"Sensitive token leaked: {forbidden}"

    for marker in (
        "[REDACTED_NAME]",
        "[REDACTED_MRN]",
        "[REDACTED_SSN]",
        "[REDACTED_ABHA_ID]",
        "[REDACTED_PHONE]",
        "[REDACTED_EMAIL]",
        "[REDACTED_JWT]",
        "[REDACTED_API_KEY]",
        "[REDACTED_CRED]",
        "[REDACTED_PEM]",
    ):
        assert marker in redacted, f"Expected redaction marker {marker} missing"

    # Non-PHI operational text + ISO dates remain intact
    safe_msg = "GET /api/v1/fhir/Patient completed status=200 on 2026-11-27"
    assert sanitize_log_text(safe_msg) == safe_msg

    # Recursive dict/list redaction
    nested = sanitize_log_value(
        {
            "patient_name": "Asha Verma",
            "mrn": "MRN-1",
            "details": ["email test@example.org", {"token": "abc"}],
            "status": "OK",
        }
    )
    assert nested["patient_name"] == "[REDACTED_PHI]"
    assert nested["mrn"] == "[REDACTED_PHI]"
    assert nested["details"][0] == "email [REDACTED_EMAIL]"
    assert nested["details"][1]["token"] == "[REDACTED_PHI]"
    assert nested["status"] == "OK"

    # 2. Structured JSON logger + PhiPiiRedactionFilter integration with correlation/trace context
    stream = io.StringIO()
    test_logger = logging.getLogger("medivora.phase6g.test")
    test_logger.handlers.clear()
    test_logger.filters.clear()
    test_logger.propagate = False
    test_logger.setLevel(logging.INFO)

    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonLogFormatter(service_name="medivora-ai"))
    handler.addFilter(PhiPiiRedactionFilter())
    test_logger.addHandler(handler)
    configure_logging(service_name="medivora-ai", logger_names=("medivora.phase6g.test",))

    c_tok = correlation_id_ctx.set("corr-json-001")
    t_tok = trace_id_ctx.set("11112222333344445555666677778888")
    s_tok = span_id_ctx.set("aaaabbbbccccdddd")
    try:
        try:
            raise ValueError("Lookup failed for MRN-88412 patient_name=Kiran Rao")
        except ValueError:
            test_logger.exception(
                "Encounter lookup for Patient Kiran Rao MRN-88412 with Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig123"
            )
    finally:
        span_id_ctx.reset(s_tok)
        trace_id_ctx.reset(t_tok)
        correlation_id_ctx.reset(c_tok)

    line = stream.getvalue().strip().splitlines()[-1]
    parsed = json.loads(line)
    # Valid ISO-8601 timestamp
    datetime.fromisoformat(parsed["timestamp"])
    assert parsed["level"] == "ERROR"
    assert parsed["service"] == "medivora-ai"
    assert parsed["correlation_id"] == "corr-json-001"
    assert parsed["trace_id"] == "11112222333344445555666677778888"
    assert parsed["span_id"] == "aaaabbbbccccdddd"
    assert "Kiran Rao" not in parsed["message"]
    assert "MRN-88412" not in parsed["message"]
    assert "eyJhbGciOiJIUzI1NiJ9" not in parsed["message"]
    assert "[REDACTED_NAME]" in parsed["message"]
    assert "[REDACTED_MRN]" in parsed["message"]
    assert "[REDACTED_JWT]" in parsed["message"]
    assert "MRN-88412" not in parsed["exception"]
    assert "Kiran Rao" not in parsed["exception"]
    assert "[REDACTED_MRN]" in parsed["exception"]
    assert "[REDACTED_NAME]" in parsed["exception"]
