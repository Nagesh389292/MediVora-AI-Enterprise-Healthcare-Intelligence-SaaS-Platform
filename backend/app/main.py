from contextlib import asynccontextmanager
import logging
from pathlib import Path
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from app.core.config import settings
from app.core.database import engine, Base
from app.core.kms_secrets import SensitiveLogRedactionFilter
from app.core.logging import configure_logging
from app.core.telemetry import ObservabilityMiddleware, init_tracer
import app.models  # ensure all models are registered
from app.api.v1.metrics import router as metrics_router
from app.api.v1.router import api_v1_router

logger = logging.getLogger("medivora.api")


def _install_sensitive_log_redaction() -> None:
    configure_logging(service_name="medivora-ai")
    init_tracer(service_name="medivora-ai")
    redactor = SensitiveLogRedactionFilter()
    for target_logger in (logging.getLogger(), logger, logging.getLogger("uvicorn.access")):
        if not any(isinstance(f, SensitiveLogRedactionFilter) for f in target_logger.filters):
            target_logger.addFilter(redactor)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _install_sensitive_log_redaction()
    settings.validate_production_secrets()
    if settings.ENVIRONMENT.strip().lower() == "production":
        settings.validate_phase5_production_security()
    else:
        # Development / test table initialization (production uses dedicated Alembic MIGRATION_DATABASE_URL)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    yield
    # Shutdown
    await engine.dispose()


app = FastAPI(
    title=settings.PROJECT_NAME,
    version="1.0.0",
    description="Enterprise Healthcare Intelligence Platform & Clinical Decision Support API",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc"
)

# CORS configuration with explicit methods and headers
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With", "X-Correlation-ID", "traceparent"],
    expose_headers=["X-Correlation-ID", "X-Trace-ID", "traceparent"],
)
app.add_middleware(ObservabilityMiddleware)
_install_sensitive_log_redaction()


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Ensure unhandled server exceptions never expose stack traces or raw SQL details."""
    logger.exception("Unhandled server error processing %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error. Please contact hospital systems support."},
    )

# Register versioned API router and Prometheus /metrics endpoint
app.include_router(api_v1_router)
app.include_router(metrics_router)


async def _check_db_connected() -> bool:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        logger.error("Readiness DB probe failed: %s", exc)
        return False


async def _check_redis_connected() -> str:
    if not settings.REQUIRE_REDIS_READINESS:
        return "skipped"
    try:
        import redis.asyncio as aioredis
        client = aioredis.Redis(
            host=settings.REDIS_HOST,
            port=settings.REDIS_PORT,
            password=settings.REDIS_PASSWORD,
            socket_connect_timeout=2.0,
        )
        try:
            ok = await client.ping()
            return "connected" if ok else "failed"
        finally:
            await client.aclose()
    except Exception as exc:
        logger.error("Readiness Redis probe failed: %s", exc)
        return "failed"


@app.get("/health/live", status_code=status.HTTP_200_OK, tags=["System Health"])
async def liveness_check():
    """Lightweight container liveness probe."""
    return {
        "status": "alive",
        "service": settings.PROJECT_NAME,
        "environment": settings.ENVIRONMENT,
    }


@app.get("/health/ready", tags=["System Health"])
async def readiness_check():
    """Authoritative readiness probe verifying live PostgreSQL connectivity, Redis (if enabled), and ML registry path."""
    db_ok = await _check_db_connected()
    redis_state = await _check_redis_connected()
    registry_path = Path(settings.ML_MODEL_REGISTRY_PATH)
    repo_relative = Path(__file__).resolve().parents[2] / settings.ML_MODEL_REGISTRY_PATH
    registry_ok = registry_path.exists() or repo_relative.exists()

    healthy = db_ok and registry_ok and (redis_state in {"connected", "skipped"})
    payload = {
        "status": "ready" if healthy else "degraded",
        "service": settings.PROJECT_NAME,
        "environment": settings.ENVIRONMENT,
        "database": "connected" if db_ok else "unreachable",
        "redis": redis_state,
        "ml_registry": "present" if registry_ok else "missing",
    }
    return JSONResponse(
        status_code=status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
        content=payload,
    )


@app.get("/health", tags=["System Health"])
async def health_check():
    """Health check endpoint verifying real backend database readiness."""
    db_ok = await _check_db_connected()
    payload = {
        "status": "healthy" if db_ok else "degraded",
        "service": settings.PROJECT_NAME,
        "environment": settings.ENVIRONMENT,
        "database": "connected" if db_ok else "unreachable",
    }
    return JSONResponse(
        status_code=status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
        content=payload,
    )


@app.get("/", tags=["Root"])
async def root():
    return {
        "message": f"Welcome to {settings.PROJECT_NAME} API Gateway",
        "documentation": "/docs",
        "version": "1.0.0"
    }
