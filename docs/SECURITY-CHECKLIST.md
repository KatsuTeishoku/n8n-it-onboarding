# Security & Secrets Checklist — Project 16 (v1.0.0)

All 9 controls below are verified live by `python3 scripts/security-checklist.py` (saved to `benchmarks/security-checklist.json`).

| Gate | Control | Verification |
| --- | --- | --- |
| `SEC-01` | `.env` file permissions restricted to owner (`0600`) | PASS |
| `SEC-02` | Zero `0.0.0.0` / wildcard host port bindings (strict `127.0.0.1`) | PASS |
| `SEC-03` | PostgreSQL 16 (`onboard-meta-pg`) has zero host-exposed ports | PASS |
| `SEC-04` | Hub API rejects missing/invalid `X-Onboard-Token` with HTTP `401` | PASS |
| `SEC-05` | n8n WF-01 rejects invalid `X-Onboard-Token` with HTTP `401` (constant-time) | PASS |
| `SEC-06` | HMAC Alert Sink rejects forged/missing `X-Signature-256` with HTTP `401` | PASS |
| `SEC-07` | HMAC Alert Sink verifies valid `X-Signature-256` with HTTP `200` | PASS |
| `SEC-08` | Strict schema validation blocks path traversal (`../`) and unknown RBAC roles (`400`) | PASS |
| `SEC-09` | Control UI `/api/ui/overview` exposes zero tokens, HMAC keys, or DB passwords | PASS |

## Secret Hygiene Policy
- `.env` is listed in `.gitignore` and generated dynamically at bootstrap with cryptographically random hex tokens.
- Run `python3 scripts/scan-secrets.py` before every commit or release archive to guarantee **0 secret hits** across tracked files.
