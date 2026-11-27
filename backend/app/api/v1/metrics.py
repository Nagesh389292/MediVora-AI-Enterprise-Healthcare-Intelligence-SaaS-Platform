"""
Prometheus /metrics Exposition Endpoint (Phase 6G).
"""
from __future__ import annotations

from fastapi import APIRouter, Response
from prometheus_client import CONTENT_TYPE_LATEST

from app.core.telemetry import render_prometheus_metrics

router = APIRouter(tags=["Observability"])


@router.get("/metrics", include_in_schema=False)
async def prometheus_metrics() -> Response:
    """Expose Prometheus operational metrics without leaking PHI or high-cardinality IDs."""
    payload = render_prometheus_metrics()
    return Response(content=payload, media_type=CONTENT_TYPE_LATEST)
