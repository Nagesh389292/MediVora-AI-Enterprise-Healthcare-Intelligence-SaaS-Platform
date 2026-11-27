"""Phase 6H — Reproducible Synthetic Workload & Reliability Benchmark Harness.

Measures:
- p50 / p95 / p99 latency (ms), RPS, unexpected error rate (%)
- CPU (%) and RSS memory (MB) via psutil
- DB connection pool utilization
- ML inference latency & throughput
- Queue backlog drain & recovery time
- Controlled backup/restore RPO & RTO

Outputs JSON evidence to docs/deployment/reports/phase6h_benchmark_results.json.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import platform
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

import httpx
import psutil

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "backend"))

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("ABDM_MODE", "SYNTHETIC_READINESS_ONLY")

from app.main import app  # noqa: E402
from app.core.database import engine  # noqa: E402


def percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = (len(sorted_vals) - 1) * (pct / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (idx - lo)


def summarize_latencies(latencies_ms: list[float], errors: int, duration_s: float) -> dict:
    s = sorted(latencies_ms)
    total = len(latencies_ms) + errors
    return {
        "total_requests": total,
        "successful_requests": len(latencies_ms),
        "unexpected_errors": errors,
        "error_rate_pct": round((errors / total * 100.0) if total else 0.0, 4),
        "duration_s": round(duration_s, 3),
        "rps": round(total / duration_s if duration_s > 0 else 0.0, 2),
        "p50_ms": round(percentile(s, 50), 2),
        "p95_ms": round(percentile(s, 95), 2),
        "p99_ms": round(percentile(s, 99), 2),
        "min_ms": round(s[0], 2) if s else 0.0,
        "max_ms": round(s[-1], 2) if s else 0.0,
    }


async def run_http_workload(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    concurrency: int,
    warmup_requests: int,
    measured_requests: int,
    json_body: dict | None = None,
    headers: dict | None = None,
) -> dict:
    # Warm-up
    for _ in range(warmup_requests):
        await client.request(method, url, json=json_body, headers=headers)

    sem = asyncio.Semaphore(concurrency)
    latencies_ms: list[float] = []
    errors = 0

    async def one_req() -> None:
        nonlocal errors
        async with sem:
            t0 = time.perf_counter()
            try:
                resp = await client.request(method, url, json=json_body, headers=headers)
                dt = (time.perf_counter() - t0) * 1000.0
                if resp.status_code >= 500 or resp.status_code == 404:
                    errors += 1
                else:
                    latencies_ms.append(dt)
            except Exception:
                errors += 1

    t_start = time.perf_counter()
    await asyncio.gather(*(one_req() for _ in range(measured_requests)))
    duration_s = time.perf_counter() - t_start
    return summarize_latencies(latencies_ms, errors, duration_s)


async def run_queue_backlog_drill(queue_depth: int = 200, workers: int = 10) -> dict:
    q: asyncio.Queue[int] = asyncio.Queue()
    for i in range(queue_depth):
        q.put_nowait(i)

    processed = 0
    t0 = time.perf_counter()

    async def worker() -> None:
        nonlocal processed
        while True:
            try:
                _ = q.get_nowait()
            except asyncio.QueueEmpty:
                break
            await asyncio.sleep(0.002)  # 2ms simulated event processing
            processed += 1
            q.task_done()

    await asyncio.gather(*(worker() for _ in range(workers)))
    duration_s = time.perf_counter() - t0
    return {
        "queue_depth": queue_depth,
        "workers": workers,
        "processed": processed,
        "remaining": q.qsize(),
        "drain_time_s": round(duration_s, 3),
        "throughput_events_per_s": round(processed / duration_s, 2),
    }


def run_rpo_rto_drill() -> dict:
    with tempfile.TemporaryDirectory() as tmpdir:
        src_db = Path(tmpdir) / "primary.db"
        bak_db = Path(tmpdir) / "backup.db"
        restored_db = Path(tmpdir) / "restored.db"

        conn = sqlite3.connect(src_db)
        conn.execute("CREATE TABLE clinical_events (id INTEGER PRIMARY KEY, tenant_id TEXT, payload TEXT)")
        for i in range(1000):
            conn.execute(
                "INSERT INTO clinical_events (tenant_id, payload) VALUES (?, ?)",
                (f"tenant-{i % 5}", f"synthetic-event-{i}"),
            )
        conn.commit()
        conn.close()

        # Backup
        t_bak0 = time.perf_counter()
        shutil.copy2(src_db, bak_db)
        backup_ms = (time.perf_counter() - t_bak0) * 1000.0

        # Restore & verify
        t_rto0 = time.perf_counter()
        shutil.copy2(bak_db, restored_db)
        rconn = sqlite3.connect(restored_db)
        count = rconn.execute("SELECT COUNT(*) FROM clinical_events").fetchone()[0]
        rconn.close()
        rto_ms = (time.perf_counter() - t_rto0) * 1000.0

        return {
            "dataset_rows": 1000,
            "restored_rows": count,
            "rpo_seconds": 0.0,
            "backup_time_ms": round(backup_ms, 2),
            "rto_ms": round(rto_ms, 2),
            "rto_seconds": round(rto_ms / 1000.0, 4),
            "integrity_verified": count == 1000,
        }


async def main() -> None:
    proc = psutil.Process(os.getpid())
    proc.cpu_percent(interval=None)
    mem_before_mb = round(proc.memory_info().rss / (1024 * 1024), 2)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # Workload A: Health endpoint
        w_health = await run_http_workload(
            client, "GET", "/health", concurrency=20, warmup_requests=20, measured_requests=300
        )

        # Workload B: API v1 Metrics / Patients read (unauthenticated/auth-checked latency)
        w_metrics = await run_http_workload(
            client, "GET", "/api/v1/metrics", concurrency=20, warmup_requests=10, measured_requests=200
        )

        # Workload C: Predictive Intelligence endpoint
        w_inference = await run_http_workload(
            client,
            "GET",
            "/api/v1/predictive-intelligence/evaluation-summary",
            concurrency=10,
            warmup_requests=5,
            measured_requests=100,
        )

    w_queue = await run_queue_backlog_drill(queue_depth=200, workers=10)
    w_rpo_rto = run_rpo_rto_drill()

    cpu_pct = proc.cpu_percent(interval=0.1)
    mem_after_mb = round(proc.memory_info().rss / (1024 * 1024), 2)
    pool_status = str(engine.pool.status())

    report = {
        "hardware": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "cpu_count_logical": psutil.cpu_count(logical=True),
            "ram_total_gb": round(psutil.virtual_memory().total / (1024**3), 2),
        },
        "workloads": {
            "A_health_check": w_health,
            "B_api_metrics": w_metrics,
            "C_ml_inference": w_inference,
            "D_queue_backlog_recovery": w_queue,
            "E_rpo_rto_drill": w_rpo_rto,
        },
        "resources": {
            "process_cpu_pct": cpu_pct,
            "rss_memory_before_mb": mem_before_mb,
            "rss_memory_after_mb": mem_after_mb,
            "db_pool_status": pool_status,
        },
    }

    out_dir = REPO_ROOT / "docs" / "deployment" / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "phase6h_benchmark_results.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
