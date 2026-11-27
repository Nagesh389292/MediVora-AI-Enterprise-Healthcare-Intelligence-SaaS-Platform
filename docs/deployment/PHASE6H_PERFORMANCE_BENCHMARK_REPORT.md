# MediVora AI — Phase 6H Performance Benchmark Report

**Phase:** Phase 6H — Performance & Reliability  
**Date:** 2026-11-27  
**Operating Boundary:** `SYNTHETIC_WORKFLOW_VALIDATION_ONLY` / `ABDM_MODE="SYNTHETIC_READINESS_ONLY"`  
**Evidence Source:** [phase6h_benchmark_results.json](file:///C:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/docs/deployment/reports/phase6h_benchmark_results.json) | [phase6h_benchmark.py](file:///C:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/scripts/phase6h_benchmark.py)

---

## 1. Benchmark Environment & Configuration

| Parameter | Observed Value |
| :--- | :--- |
| **OS** | `Windows-11-10.0.26200-SP0` |
| **Python** | `3.13.5` |
| **CPU** | 12th Gen Intel(R) Core(TM) i7-12700H (20 logical cores) |
| **RAM** | `15.71 GB` |
| **Transport** | In-process ASGI (`httpx.ASGITransport(app=app)`) |
| **DB Pool** | `Pool size: 5  Connections in pool: 5 Current Overflow: 0 Current Checked out connections: 0` |
| **RSS Memory (Before / After)** | `317.21 MB` / `329.46 MB` (+`12.25 MB`) |

---

## 2. Synthetic Workload Results (Exact Observed Numbers)

| Workload | Endpoint / Operation | Concurrency | Warm-up | Measured | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Unexpected Errors | Error Rate |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **A: Health Check** | `GET /health` | 20 | 20 | 300 | `215.15` | `81.46` | `168.58` | `187.11` | 0 | `0.0%` |
| **B: API Metrics** | `GET /api/v1/metrics` | 20 | 10 | 200 | `260.83` | `0.0` | `0.0` | `0.0` | 200 (HTTP 404) | `100.0%` |
| **C: Predictive Intelligence** | `GET /api/v1/predictive-intelligence/evaluation-summary` (auth-gated 401) | 10 | 5 | 100 | `595.70` | `12.15` | `14.05` | `14.19` | 0 | `0.0%` |

> [!NOTE]
> - Workload A (`GET /health`) met the `<= 300 ms` p95 latency target (`168.58 ms`) at `215.15 RPS` with `0.0%` unexpected errors.
> - Workload B (`GET /api/v1/metrics`) returned HTTP `404` on all 200 requests, indicating `/api/v1/metrics` is not mounted at that path in the current router.
> - Workload C measured unauthenticated auth-gate throughput (`595.70 RPS`, p95 `14.05 ms`); full authenticated ML inference was not exercised in this local ASGI run.
