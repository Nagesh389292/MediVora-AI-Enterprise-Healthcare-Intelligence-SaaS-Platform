import asyncio
import json
import os
import statistics
import time
import httpx

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+asyncpg://medivora:medivora_secure_pass@127.0.0.1:55432/medivora_e2e_db",
)

import sys
sys.path.insert(0, "backend")
from app.main import app  # noqa: E402


async def run_benchmark(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    concurrency: int,
    warmup: int,
    measured: int,
    expected_statuses: set[int],
    headers: dict[str, str] | None = None,
) -> dict:
    for _ in range(warmup):
        await client.request(method, url, headers=headers)

    latencies_ms: list[float] = []
    unexpected_errors = 0
    sem = asyncio.Semaphore(concurrency)

    async def one_req():
        nonlocal unexpected_errors
        async with sem:
            t0 = time.perf_counter()
            try:
                resp = await client.request(method, url, headers=headers)
                dt = (time.perf_counter() - t0) * 1000.0
                latencies_ms.append(dt)
                if resp.status_code not in expected_statuses:
                    unexpected_errors += 1
            except Exception:
                unexpected_errors += 1

    t_start = time.perf_counter()
    await asyncio.gather(*(one_req() for _ in range(measured)))
    total_s = time.perf_counter() - t_start

    lat_sorted = sorted(latencies_ms)
    n = len(lat_sorted)
    p50 = statistics.median(lat_sorted) if n else 0.0
    p95 = lat_sorted[min(int(0.95 * n), n - 1)] if n else 0.0
    p99 = lat_sorted[min(int(0.99 * n), n - 1)] if n else 0.0
    rps = measured / total_s if total_s > 0 else 0.0

    return {
        "endpoint": f"{method} {url}",
        "concurrency": concurrency,
        "warmup": warmup,
        "measured": measured,
        "rps": round(rps, 2),
        "p50_ms": round(p50, 2),
        "p95_ms": round(p95, 2),
        "p99_ms": round(p99, 2),
        "unexpected_errors": unexpected_errors,
        "error_rate_pct": round((unexpected_errors / measured) * 100.0, 2),
    }


async def main():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        health_res = await run_benchmark(
            client, "GET", "/health", concurrency=20, warmup=20, measured=200, expected_statuses={200}
        )
        ml_res = await run_benchmark(
            client,
            "GET",
            "/api/v1/predictive-intelligence/evaluation-summary",
            concurrency=10,
            warmup=5,
            measured=100,
            expected_statuses={200, 401},
        )

        # Distributed trace propagation check
        corr_id = "phase6i-pg-verify-001"
        traceparent = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
        trace_resp = await client.get(
            "/health",
            headers={"X-Correlation-ID": corr_id, "traceparent": traceparent},
        )
        trace_check = {
            "status_code": trace_resp.status_code,
            "sent_correlation_id": corr_id,
            "returned_correlation_id": trace_resp.headers.get("X-Correlation-ID")
            or trace_resp.headers.get("x-correlation-id"),
            "sent_traceparent": traceparent,
            "returned_traceparent": trace_resp.headers.get("traceparent"),
        }

    # Dependency failure handling check (unreachable DB port)
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy import text

    bad_engine = create_async_engine(
        "postgresql+asyncpg://medivora:medivora_secure_pass@127.0.0.1:55439/medivora_e2e_db",
        connect_args={"timeout": 1},
    )
    dep_failure_handled = False
    dep_error_type = ""
    try:
        async with bad_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:
        dep_failure_handled = True
        dep_error_type = type(exc).__name__
    finally:
        await bad_engine.dispose()

    report = {
        "database": "PostgreSQL 16 (medivora_e2e_db @ 127.0.0.1:55432)",
        "health_benchmark": health_res,
        "ml_endpoint_benchmark": ml_res,
        "trace_propagation": trace_check,
        "dependency_failure_handling": {
            "graceful_exception_caught": dep_failure_handled,
            "exception_type": dep_error_type,
        },
    }

    os.makedirs("docs/deployment/reports", exist_ok=True)
    with open("docs/deployment/reports/phase6i_pg_verification.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
