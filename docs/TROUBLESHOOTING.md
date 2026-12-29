# Troubleshooting & FAQ — Project 16 (v1.0.0)

## 1. Windows 10/11 Docker Desktop & PowerShell 7
- **Use PowerShell 7 (`pwsh`), not Windows PowerShell 5.1:** `verify.ps1` uses `-SkipHttpErrorCheck`, which requires PowerShell 7+. Install via `winget install --id Microsoft.PowerShell -e`.
- **Line endings (`CRLF` vs `LF`):** If cloning via Git on Windows, run `git config --global core.autocrlf input` so shell scripts stay `LF`. Release `.zip` archives already preserve `LF`.
- **WSL 2 backend required:** Enable *Use the WSL 2 based engine* in Docker Desktop Settings -> General.

## 2. Authentication & Webhook Errors
- **HTTP `401` from `/webhook/onboard-hire`:** Confirm the `X-Onboard-Token` header matches `ONBOARD_API_TOKEN` in `.env`. If you changed `.env`, restart `onboard-n8n` and `it-onboarding-hub`.
- **HTTP `401` from `/api/alerts/sink`:** Ensure `X-Signature-256: sha256=<hex>` is computed over the exact raw UTF-8 request body using `ONBOARD_HMAC_SECRET`.
- **HTTP `400` from `/api/onboard`:** Check that `role` is one of `engineering|devops|product|finance|support`, `idp_provider` is `google_workspace|entra_id`, `employee_id` matches `^[A-Za-z0-9][A-Za-z0-9_-]{2,39}$`, and `email` is valid.

## 3. Port Collisions & Attach Mode
- Default host ports (`8106`, `3008`, `5686`) are strictly `127.0.0.1`-bound and non-overlapping with Projects 1–15. Override `HUB_HOST_PORT`, `GRAFANA_HOST_PORT`, or `N8N_HOST_PORT` in `.env` if needed.
- In **Attach Mode** (`-Mode attach`), ensure Project 1's `n8n` container is running so `docker network connect onboard_net n8n` succeeds, and import the 3 workflow JSON files from `workflows/`.

## 4. Clean Reset
```bash
docker compose --profile standalone down -v
./scripts/bootstrap.sh standalone
```
