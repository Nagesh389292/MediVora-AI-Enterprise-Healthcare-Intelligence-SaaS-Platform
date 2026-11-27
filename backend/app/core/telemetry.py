"""
OpenTelemetry Distributed Tracing, Correlation Context, and Prometheus Metrics (Phase 6G).

Security & Cardinality Guarantees:
- HTTP metric labels strictly use parameterized route templates (never raw patient/resource IDs).
- OpenTelemetry spans attach only non-PHI operational attributes (`http.method`, `http.route`,
  `correlation.id`) — never query parameters, patient names, MRNs, or request payloads.
"""
from __future__ import annotations

from contextvars import ContextVar
import logging
import os
import re
import time
import uuid
from typing import Any, Optional, Tuple

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, REGISTRY, generate_latest
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import settings

logger = logging.getLogger("medivora.telemetry")

# ContextVars propagated across async request handlers and structured JSON logs
correlation_id_ctx: ContextVar[Optional[str]] = ContextVar("medivora_correlation_id", default=None)
trace_id_ctx: ContextVar[Optional[str]] = ContextVar("medivora_trace_id", default=None)
span_id_ctx: ContextVar[Optional[str]] = ContextVar("medivora_span_id", default=None)

_CORRELATION_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_STATIC_SYSTEM_PATHS = frozenset({"/metrics", "/health", "/health/live", "/health/ready", "/", "/docs", "/redoc", "/openapi.json"})

# Prometheus Metrics (default global registry unless explicitly swapped in isolated unit checks)
METRICS_REGISTRY: CollectorRegistry = REGISTRY

medivora_http_requests_total = Counter(
    "medivora_http_requests_total",
    "Total HTTP requests processed by MediVora AI API",
    ["method", "endpoint", "status_code"],
    registry=METRICS_REGISTRY,
)
medivora_http_request_duration_seconds = Histogram(
    "medivora_http_request_duration_seconds",
    "HTTP request latency distribution in seconds",
    ["method", "endpoint"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
    registry=METRICS_REGISTRY,
)
medivora_db_pool_in_use = Gauge(
    "medivora_db_pool_in_use",
    "Number of SQLAlchemy database connections currently checked out",
    registry=METRICS_REGISTRY,
)
medivora_db_pool_size = Gauge(
    "medivora_db_pool_size",
    "Configured SQLAlchemy database connection pool size",
    registry=METRICS_REGISTRY,
)
medivora_worker_events_total = Counter(
    "medivora_worker_events_total",
    "Total background worker events processed",
    ["worker_name", "status"],
    registry=METRICS_REGISTRY,
)
medivora_worker_dlq_backlog = Gauge(
    "medivora_worker_dlq_backlog",
    "Current dead-letter queue backlog per worker queue",
    ["queue_name"],
    registry=METRICS_REGISTRY,
)
medivora_inference_duration_seconds = Histogram(
    "medivora_inference_duration_seconds",
    "Governed clinical ML inference duration in seconds",
    ["model_endpoint", "version"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
    registry=METRICS_REGISTRY,
)
medivora_inference_abstentions_total = Counter(
    "medivora_inference_abstentions_total",
    "Total clinical ML inference abstentions by safety/quality reason",
    ["reason"],
    registry=METRICS_REGISTRY,
)
medivora_interop_messages_total = Counter(
    "medivora_interop_messages_total",
    "Total healthcare interoperability messages processed",
    ["protocol", "message_type", "status"],
    registry=METRICS_REGISTRY,
)
medivora_interop_dlq_count = Gauge(
    "medivora_interop_dlq_count",
    "Current dead-letter count for interoperability ingestion events",
    registry=METRICS_REGISTRY,
)

_TRACER_INITIALIZED = False


def init_tracer(
    service_name: str = "medivora-ai",
    otlp_endpoint: Optional[str] = None,
    force: bool = False,
) -> trace.Tracer:
    """
    Initialize OpenTelemetry TracerProvider idempotently with non-blocking optional OTLP export.
    """
    global _TRACER_INITIALIZED
    current_provider = trace.get_tracer_provider()
    if force or not _TRACER_INITIALIZED or not isinstance(current_provider, TracerProvider):
        resource = Resource.create(
            {
                "service.name": service_name,
                "service.version": "1.0.0",
                "deployment.environment": settings.ENVIRONMENT,
            }
        )
        provider = TracerProvider(resource=resource)
        endpoint = (otlp_endpoint or os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT") or "").strip()
        if endpoint:
            try:
                from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

                provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
            except Exception as exc:
                # Never crash startup if optional OTLP exporter dependency/endpoint is unavailable
                logger.warning("OTLP span exporter initialization skipped: %s", exc)
        trace.set_tracer_provider(provider)
        _TRACER_INITIALIZED = True
    return trace.get_tracer(service_name)


def sanitize_correlation_id(raw_value: Optional[str]) -> str:
    """Validate incoming X-Correlation-ID or generate a clean UUID hex correlation ID."""
    if raw_value:
        candidate = raw_value.strip()
        if _CORRELATION_ID_RE.match(candidate):
            return candidate
    return uuid.uuid4().hex


def resolve_route_template(request: Request) -> str:
    """
    Resolve a low-cardinality FastAPI route template (e.g. '/api/v1/patients/{patient_id}').
    Never returns raw path parameters or arbitrary 404 URLs.
    """
    route = request.scope.get("route")
    if route is not None:
        tpl = getattr(route, "path_format", None) or getattr(route, "path", None)
        if isinstance(tpl, str) and tpl:
            return tpl
    raw_path = request.url.path
    if raw_path in _STATIC_SYSTEM_PATHS:
        return raw_path
    return "unmatched"


def _parse_traceparent(raw_header: Optional[str]) -> Optional[trace.SpanContext]:
    if not raw_header:
        return None
    parts = raw_header.strip().split("-")
    if len(parts) != 4:
        return None
    _version, trace_hex, span_hex, flags_hex = parts
    if len(trace_hex) != 32 or len(span_hex) != 16:
        return None
    try:
        tid = int(trace_hex, 16)
        sid = int(span_hex, 16)
        flags = int(flags_hex, 16)
    except ValueError:
        return None
    if tid == 0 or sid == 0:
        return None
    return trace.SpanContext(
        trace_id=tid,
        span_id=sid,
        is_remote=True,
        trace_flags=trace.TraceFlags(flags),
    )


def update_db_pool_metrics(db_engine: Any = None) -> Tuple[int, int]:
    """Update Prometheus SQLAlchemy pool gauges safely across QueuePool/AsyncAdaptedQueuePool/NullPool."""
    target = db_engine
    if target is None:
        from app.core.database import engine as default_engine

        target = default_engine

    pool = getattr(target, "pool", None)
    if pool is None:
        medivora_db_pool_size.set(0)
        medivora_db_pool_in_use.set(0)
        return 0, 0

    size_fn = getattr(pool, "size", None)
    checkedout_fn = getattr(pool, "checkedout", None)
    pool_size = int(size_fn()) if callable(size_fn) else 0
    in_use = int(checkedout_fn()) if callable(checkedout_fn) else 0
    medivora_db_pool_size.set(max(0, pool_size))
    medivora_db_pool_in_use.set(max(0, in_use))
    return in_use, pool_size


def record_worker_event(worker_name: str, status: str) -> None:
    medivora_worker_events_total.labels(worker_name=worker_name, status=status).inc()


def set_worker_dlq_backlog(queue_name: str, count: int) -> None:
    medivora_worker_dlq_backlog.labels(queue_name=queue_name).set(max(0, int(count)))


def observe_inference(
    model_endpoint: str,
    version: str,
    duration_seconds: float,
    abstention_reason: Optional[str] = None,
) -> None:
    medivora_inference_duration_seconds.labels(model_endpoint=model_endpoint, version=version).observe(
        max(0.0, float(duration_seconds))
    )
    if abstention_reason:
        medivora_inference_abstentions_total.labels(reason=abstention_reason).inc()


def record_interop_message(protocol: str, message_type: str, status: str) -> None:
    medivora_interop_messages_total.labels(
        protocol=protocol,
        message_type=message_type,
        status=status,
    ).inc()


def set_interop_dlq_count(count: int) -> None:
    medivora_interop_dlq_count.set(max(0, int(count)))


def render_prometheus_metrics() -> bytes:
    update_db_pool_metrics()
    return generate_latest(METRICS_REGISTRY)


class ObservabilityMiddleware(BaseHTTPMiddleware):
    """
    Attaches X-Correlation-ID + OpenTelemetry span context to every HTTP request and records
    low-cardinality Prometheus request counters and latency histograms.
    """

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        tracer = init_tracer()
        correlation_id = sanitize_correlation_id(request.headers.get("X-Correlation-ID"))
        parent_ctx = _parse_traceparent(request.headers.get("traceparent"))
        ctx = trace.set_span_in_context(trace.NonRecordingSpan(parent_ctx)) if parent_ctx else None

        start = time.perf_counter()
        status_code = 500
        corr_token = correlation_id_ctx.set(correlation_id)
        trace_token = None
        span_token = None

        with tracer.start_as_current_span(f"HTTP {request.method}", context=ctx) as span:
            span_ctx = span.get_span_context()
            trace_id_hex = f"{span_ctx.trace_id:032x}" if span_ctx and span_ctx.trace_id else uuid.uuid4().hex
            span_id_hex = f"{span_ctx.span_id:016x}" if span_ctx and span_ctx.span_id else uuid.uuid4().hex[:16]

            trace_token = trace_id_ctx.set(trace_id_hex)
            span_token = span_id_ctx.set(span_id_hex)

            request.state.correlation_id = correlation_id
            request.state.trace_id = trace_id_hex
            request.state.span_id = span_id_hex

            span.set_attribute("http.method", request.method)
            span.set_attribute("correlation.id", correlation_id)

            try:
                response = await call_next(request)
                status_code = response.status_code
            except Exception as exc:
                span.record_exception(exc)
                span.set_attribute("http.status_code", 500)
                raise
            finally:
                elapsed = max(0.0, time.perf_counter() - start)
                endpoint_label = resolve_route_template(request)
                span.set_attribute("http.route", endpoint_label)
                span.set_attribute("http.status_code", status_code)

                medivora_http_requests_total.labels(
                    method=request.method,
                    endpoint=endpoint_label,
                    status_code=str(status_code),
                ).inc()
                medivora_http_request_duration_seconds.labels(
                    method=request.method,
                    endpoint=endpoint_label,
                ).observe(elapsed)

                if span_token is not None:
                    span_id_ctx.reset(span_token)
                if trace_token is not None:
                    trace_id_ctx.reset(trace_token)
                correlation_id_ctx.reset(corr_token)

        response.headers["X-Correlation-ID"] = correlation_id
        response.headers["X-Trace-ID"] = trace_id_hex
        response.headers["traceparent"] = f"00-{trace_id_hex}-{span_id_hex}-01"
        return response
