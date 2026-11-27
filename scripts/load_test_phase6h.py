"""Phase 6H Reproducible Async Load & Reliability Runner for MediVora AI.

Runs staged concurrency scenarios (smoke, baseline, sustained, stress, spike,
and bounded soak) against a local MediVora AI FastAPI/Uvicorn instance,
covering Authentication, EHR, Sentinel, Predictive Inference, FHIR, HL7,
and Operational Monitoring (/metrics, /health/live).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx


@dataclass
class ScenarioResult:
    name: str
    concurrency_profile: str
    duration_s: float
    total_requests: int
    success_2xx: int
    client_4xx: int
    server_5xx: int
    network_errors: int
    rps: float
    error_rate_pct: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float
    domain_breakdown: dict[str, dict[str, Any]] = field(default_factory=dict)
    status_counts: dict[str, int] = field(default_factory=dict)


def percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = (len(sorted_vals) - 1) * (pct / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(sorted_vals[lo], 2)
    return round(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (idx - lo), 2)


async def authenticate(client: httpx.AsyncClient, base_url: str, email: str, password: str) -> str:
    resp = await client.post(
        f"{base_url}/api/v1/auth/login",
        json={"email": email, "password": password},
        timeout=10.0,
    )
    resp.raise_for_status()
    data = resp.json()
    return data["access_token"]


async def worker_loop(
    client: httpx.AsyncClient,
    base_url: str,
    headers: dict[str, str],
    stop_at: float,
    records: list[tuple[str, int, float]],
    worker_id: int,
) -> None:
    endpoints: list[tuple[str, str, str]] = [
        ("auth", "GET", "/api/v1/auth/me"),
        ("ehr", "GET", "/api/v1/patients"),
        ("ehr", "GET", "/api/v1/dashboard/metrics"),
        ("sentinel", "GET", "/api/v1/sentinel/operations/summary"),
        ("sentinel", "GET", "/api/v1/sentinel/census"),
        ("predictive", "GET", "/api/v1/predictive-intelligence/evaluation-summary"),
        ("predictive", "GET", "/api/v1/predictive-intelligence/sentinel-overview"),
        ("fhir", "GET", "/api/v1/fhir/metadata"),
        ("fhir", "GET", "/api/v1/fhir/Patient"),
        ("hl7", "GET", "/api/v1/interoperability/summary"),
        ("monitoring", "GET", "/metrics"),
        ("monitoring", "GET", "/health/live"),
    ]
    idx = worker_id % len(endpoints)
    while time.perf_counter() < stop_at:
        domain, method, path = endpoints[idx]
        idx = (idx + 1) % len(endpoints)
        t0 = time.perf_counter()
        status = 0
        try:
            resp = await client.request(method, f"{base_url}{path}", headers=headers, timeout=10.0)
            status = resp.status_code
        except Exception:
            status = 0
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        records.append((domain, status, elapsed_ms))


async def run_stage(
    client: httpx.AsyncClient,
    base_url: str,
    headers: dict[str, str],
    concurrency: int,
    duration_s: float,
    records: list[tuple[str, int, float]],
) -> None:
    stop_at = time.perf_counter() + duration_s
    tasks = [
        asyncio.create_task(worker_loop(client, base_url, headers, stop_at, records, i))
        for i in range(concurrency)
    ]
    await asyncio.gather(*tasks)


def summarize(name: str, profile: str, duration_s: float, records: list[tuple[str, int, float]]) -> ScenarioResult:
    total = len(records)
    latencies = sorted(r[2] for r in records)
    status_counter: Counter[str] = Counter()
    s2xx = s4xx = s5xx = net_err = 0
    by_domain: dict[str, list[tuple[int, float]]] = {}

    for domain, status, lat in records:
        status_counter[str(status)] += 1
        by_domain.setdefault(domain, []).append((status, lat))
        if 200 <= status < 300:
            s2xx += 1
        elif 400 <= status < 500:
            s4xx += 1
        elif status >= 500:
            s5xx += 1
        else:
            net_err += 1

    err_count = s5xx + net_err
    domain_summary: dict[str, dict[str, Any]] = {}
    for dom, items in sorted(by_domain.items()):
        dom_lats = sorted(x[1] for x in items)
        dom_errs = sum(1 for st, _ in items if st >= 500 or st == 0)
        domain_summary[dom] = {
            "requests": len(items),
            "errors_5xx_or_net": dom_errs,
            "p50_ms": percentile(dom_lats, 50),
            "p95_ms": percentile(dom_lats, 95),
        }

    return ScenarioResult(
        name=name,
        concurrency_profile=profile,
        duration_s=round(duration_s, 2),
        total_requests=total,
        success_2xx=s2xx,
        client_4xx=s4xx,
        server_5xx=s5xx,
        network_errors=net_err,
        rps=round(total / duration_s, 2) if duration_s > 0 else 0.0,
        error_rate_pct=round((err_count / total) * 100.0, 2) if total > 0 else 0.0,
        p50_ms=percentile(latencies, 50),
        p95_ms=percentile(latencies, 95),
        p99_ms=percentile(latencies, 99),
        max_ms=round(max(latencies), 2) if latencies else 0.0,
        domain_breakdown=domain_summary,
        status_counts=dict(status_counter),
    )


async def run_all(base_url: str, email: str, password: str) -> list[ScenarioResult]:
    limits = httpx.Limits(max_connections=50, max_keepalive_connections=25)
    async with httpx.AsyncClient(limits=limits) as client:
        token = await authenticate(client, base_url, email, password)
        headers = {"Authorization": f"Bearer {token}"}

        scenarios: list[tuple[str, str, list[tuple[int, float]]]] = [
            ("smoke", "2 VU x 5s", [(2, 5.0)]),
            ("baseline", "5 VU x 10s", [(5, 10.0)]),
            ("sustained", "8 VU x 15s", [(8, 15.0)]),
            ("stress", "5 -> 12 -> 20 VU (5s each)", [(5, 5.0), (12, 5.0), (20, 5.0)]),
            ("spike", "2 -> 25 -> 2 VU (3s/5s/3s)", [(2, 3.0), (25, 5.0), (2, 3.0)]),
            ("soak", "6 VU x 20s", [(6, 20.0)]),
        ]

        results: list[ScenarioResult] = []
        for name, profile, stages in scenarios:
            records: list[tuple[str, int, float]] = []
            t0 = time.perf_counter()
            for conc, dur in stages:
                await run_stage(client, base_url, headers, conc, dur, records)
            elapsed = time.perf_counter() - t0
            res = summarize(name, profile, elapsed, records)
            results.append(res)
            print(
                f"[{res.name:9s}] reqs={res.total_requests:5d} rps={res.rps:6.1f} "
                f"err={res.error_rate_pct:4.2f}% p50={res.p50_ms:6.1f}ms "
                f"p95={res.p95_ms:6.1f}ms p99={res.p99_ms:6.1f}ms max={res.max_ms:6.1f}ms"
            )
        return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 6H Load Runner")
    parser.add_argument("--base-url", default="http://127.0.0.1:18000")
    parser.add_argument("--email", default="admin@medivora.ai")
    parser.add_argument("--password", default="Admin@123")
    parser.add_argument(
        "--out",
        default="medivora-ai/docs/operations/phase6h_load_results.json",
    )
    args = parser.parse_args()

    results = asyncio.run(run_all(args.base_url, args.email, args.password))
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps([r.__dict__ for r in results], indent=2),
        encoding="utf-8",
    )
    print(f"Saved results to {out_path}")


if __name__ == "__main__":
    main()
