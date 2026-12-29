# n8n Employee IT Onboarding (v1.0.0)

Self-hosted, **100% free (`PHP 0/mo`)** enterprise Employee IT Onboarding automation built with **n8n**, a **FastAPI Provisioning Hub**, internal-only **PostgreSQL 16**, and **Grafana OSS**. Deterministically provisions new hires across **Google Workspace or Microsoft Entra ID**, **Slack**, **GitHub**, **Jira**, and **IT Laptop Asset Desk** using RBAC role profiles, strict idempotency, fault-injection selective retry, and HMAC-SHA256 signed audit alerts.

![n8n Employee IT Onboarding Workflow Diagram](docs/diagrams/n8n-onboard-workflow.svg)

## Verified Live Highlights (`v1.0.0`)

- **5-System Onboarding (20 runs, WF-01):** `20/20 (100.0%)`, `100` accounts/tickets across 5 RBAC roles (`10` Google Workspace + `10` Entra ID), E2E p50 `49.35 ms` / p95 `54.22 ms`, Core p50 `12.80 ms` / p95 `16.12 ms`, Throughput `20.49 hires/s`.
- **Idempotent Replay Guard (10 runs):** `10/10` blocked as `idempotent_replay=true`, **`0` duplicate accounts/tickets**, E2E p50 `42.00 ms` / p95 `45.99 ms`.
- **Fault Injection & Selective Retry (WF-02):** `5/5` transient connector `503` failures (`idp`, `slack`, `github`, `jira`, `laptop`) captured as `partial_failed` and **`5/5 (100.0%)`** promoted to `completed` while skipping 4/4 already-provisioned systems (p50 `43.06 ms` / p95 `46.55 ms`).
- **Laptop Asset Lifecycle (WF-02):** `15/15` transitions across `queued -> imaging -> shipped -> delivered` with 5 tracked security subtasks (`Asset Tag`, `MDM enroll`, `Disk Encryption`, `EDR agent`, `Shipment`), p50 `39.58 ms` / p95 `42.38 ms`.
- **SLA & Outage Watchdog (WF-03):** Detected simulated HTTP `503` outage in `37.98 ms` and HTTP `200` recovery in `34.69 ms`; `56` verified `X-Signature-256` HMAC-SHA256 alerts persisted.
- **Verification & Security:** `18/18` Bash (`verify.sh`), `9/9` PowerShell 7 (`verify.ps1`), `0` PSScriptAnalyzer findings, `9/9` live security gates (`security-checklist.py`), `0` secret hits (`scan-secrets.py`).
- **Memory Footprint & Cost:** `743.86 MiB` RAM across 4 standalone containers (`246.76 MiB` in Attach mode) at **`PHP 0/mo ($0)`**.

## Prerequisites

- **Docker Desktop** (Windows 10 build 19041+ / Windows 11 with **WSL 2** backend) or **Docker Engine + Compose v2** (Linux/macOS)
- **PowerShell 7 (`pwsh`)** on Windows 10/11 (`winget install --id Microsoft.PowerShell -e`) or **Bash + curl** on Linux/macOS
- Optional: **Python 3.10+** with `requests` to re-run `scripts/benchmark.py`, `scripts/security-checklist.py`, and `scripts/scan-secrets.py`

## Quick Start (Windows 10/11 + Docker Desktop)

```powershell
# Standalone mode (boots Postgres 16, Provisioning Hub, Grafana, and standalone n8n)
pwsh -NoProfile -ExecutionPolicy Bypass -File .\scripts\bootstrap.ps1 -Mode standalone

# Verify live stack (9/9 checks)
pwsh -NoProfile -ExecutionPolicy Bypass -File .\scripts\verify.ps1

# Attach mode (reuses Project 1 self-hosted n8n at https://localhost:8443)
pwsh -NoProfile -ExecutionPolicy Bypass -File .\scripts\bootstrap.ps1 -Mode attach
```

## Quick Start (Linux / macOS / WSL)

```bash
./scripts/bootstrap.sh standalone
./scripts/verify.sh
python3 ./scripts/security-checklist.py
python3 ./scripts/benchmark.py
```

## Local Endpoints (Strictly `127.0.0.1` Only)

| Service | URL | Notes |
| --- | --- | --- |
| Enterprise Provisioning Control UI & API | `http://127.0.0.1:8106/` | `X-Onboard-Token` auth on `/api/*`; `X-Signature-256` on `/api/alerts/sink` |
| Grafana Telemetry Dashboard | `http://127.0.0.1:3008/d/onboard-overview` | Provisioned Postgres datasource (`admin` / `.env` password) |
| Standalone n8n Orchestrator | `http://127.0.0.1:5686/` | Imports & activates workflows `01`–`03` automatically |
| PostgreSQL 16 (`onboard-meta-pg`) | Internal only (`onboard_net`) | Zero host-exposed ports |

## RBAC Role Profiles (`config/role-profiles.json`)

Supports 5 deterministic roles (`engineering`, `devops`, `product`, `finance`, `support`) across both `google_workspace` and `entra_id` identity providers, Slack SCIM channels, GitHub org teams, Jira project roles, and hardware/MDM laptop kits. Set `CONNECTOR_MODE=live` in `.env` and provide enterprise API credentials to switch from the built-in real-schema mock simulator to live SaaS APIs.

## Deliverables & Documentation

- Formal 12-page PDF documentation: `docs/n8n-IT-Onboarding-Documentation.pdf`
- Monochrome SVG workflow diagram: `docs/diagrams/n8n-onboard-workflow.svg`
- Live Playwright demo: `demo/demo.mp4`, `demo/demo.gif`, and `demo/screenshots/`
- Security & Troubleshooting guides: `docs/SECURITY-CHECKLIST.md`, `docs/TROUBLESHOOTING.md`

## Clean Teardown

```bash
docker compose --profile standalone down -v
```

## License

MIT License — Copyright (c) 2026 Jhaycee Anthony P. Acain.
