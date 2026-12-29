# Changelog

All notable changes to **Project 16 — n8n Employee IT Onboarding** are documented here.

## [1.0.0] - 2026-12-22

### Fixed (2026-12-23)
- PDF report: Windows commands now print in full. `build-pdf.py` had dropped some backslashes and letters.
- Redrew the architecture diagrams so text stays inside its boxes and connector lines no longer cut through them. The deck and PDF report use the corrected versions.
- `bootstrap.sh` and `bootstrap.ps1` now wait for `/healthz/readiness`, so the import and owner setup no longer race the first n8n database migration.
- Added `.gitattributes` so Windows clones keep LF line endings in the shell scripts.
- The `bootstrap.ps1` changes are syntax-checked only, because PowerShell 7 is not installed on this PC.

### Verified on Windows 11 (2026-12-23)
- `verify.sh` passed 18/18 from a fresh standalone setup (n8n 3.5.8, Docker Desktop, mock data): `benchmarks/verify-windows-standalone-2026-12-23-0109.txt`.

### Added
- **RBAC Role-Based Provisioning Matrix (`config/role-profiles.json`):** Deterministic entitlements for `engineering`, `devops`, `product`, `finance`, and `support` across Google Workspace, Microsoft Entra ID, Slack SCIM, GitHub Org Teams, Jira Cloud, and Laptop Asset Desk kits.
- **FastAPI Enterprise Provisioning Hub (`onboarding-hub/app.py`):** 5-system idempotent provisioning engine, `CONNECTOR_MODE=mock|live` toggle, per-connector transient 503 fault injection, selective retry engine, laptop subtask tracker, HMAC-SHA256 Alert Sink (`/api/alerts/sink`), and monochrome Control UI (`/`).
- **Internal-Only PostgreSQL 16 Schema (`postgres/meta-init.sql`):** 6 normalized tables (`onboarding_runs`, `provisioned_accounts`, `laptop_tasks`, `connector_events`, `hmac_alerts`, `watchdog_checks`) on private bridge network `onboard_net`.
- **3 n8n Workflows (`workflows/`):** `01-employee-it-onboarding.json`, `02-retry-and-laptop-tracker.json`, and `03-onboarding-sla-watchdog.json`.
- **Grafana OSS Telemetry (`grafana/`):** Auto-provisioned Postgres datasource and `onboard-overview` dashboard.
- **Cross-Platform Automation & Verification (`scripts/`):** Bash (`bootstrap.sh`, `verify.sh` 18/18), PowerShell 7 (`bootstrap.ps1`, `verify.ps1` 9/9, 0 PSScriptAnalyzer findings), `security-checklist.py` (9/9 PASS), `benchmark.py`, `scan-secrets.py` (0 hits), `record-demo.py`, and `build-pdf.py`.
- **Portfolio Documentation & Demo:** Monochrome SVG workflow diagram, 12-page formal PDF documentation, MP4/GIF Playwright demo, and 3x `1280x720` live screenshots.
