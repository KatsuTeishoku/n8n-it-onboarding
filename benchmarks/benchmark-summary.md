# Project 16 — Quantified Benchmark Summary (v1.0.0)

- **5-System Onboarding (20 runs, WF-01):** 20/20 (100.0%), 100 accounts/tickets across 5 RBAC roles (10 Google Workspace + 10 Entra ID), E2E p50 49.35 ms / p95 54.22 ms, Core p50 12.8 ms / p95 16.12 ms, Throughput 20.49 hires/s.
- **Idempotent Replay Guard (10 runs):** 10/10 blocked as idempotent_replay=true, 0 duplicate accounts/tickets, E2E p50 42.0 ms / p95 45.99 ms.
- **Fault Injection & Selective Retry (5 connectors):** 5/5 partial_failed captured, 5/5 (100.0%) recovered via WF-02 with 4/4 healthy systems skipped per run, retry p50 43.06 ms / p95 46.55 ms.
- **Laptop Fulfillment Lifecycle:** 15/15 transitions succeeded, p50 39.58 ms / p95 42.38 ms.
- **Watchdog SLA & Outage Probe (WF-03):** HTTP 503 outage detected in 37.98 ms, HTTP 200 recovery detected in 34.69 ms.
- **HMAC-SHA256 Signed Alerts Persisted:** 56 verified alerts.
- **Live Memory Footprint:** 743.86 MiB across 4 standalone containers (246.76 MiB in Attach mode) at PHP 0/mo ($0).
