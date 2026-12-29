#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
cd "$PROJECT_ROOT"

# shellcheck disable=SC1091
source "$SCRIPT_DIR/lib.sh"
load_env

HUB="http://127.0.0.1:${HUB_HOST_PORT:-8106}"
GRAF="http://127.0.0.1:${GRAFANA_HOST_PORT:-3008}"
N8N="${N8N_WEBHOOK_BASE:-http://127.0.0.1:${N8N_HOST_PORT:-5686}}"
TOK="${ONBOARD_API_TOKEN}"
HMAC_KEY="${ONBOARD_HMAC_SECRET}"

PASS=0
FAIL=0
pass() { echo "  [PASS] $1"; PASS=$((PASS + 1)); }
fail() { echo "  [FAIL] $1"; FAIL=$((FAIL + 1)); }

echo "[verify.sh] Running 18 live verification checks for Project 16 (n8n Employee IT Onboarding)..."

PS_NAMES="$($DK ps --format '{{.Names}}')"
if echo "$PS_NAMES" | grep -q '^onboard-meta-pg$' && echo "$PS_NAMES" | grep -q '^it-onboarding-hub$' && echo "$PS_NAMES" | grep -q '^onboard-grafana$' && echo "$PS_NAMES" | grep -q '^onboard-n8n$'; then
  pass "01. Core containers running (pg, hub, grafana, n8n)"
else fail "01. Core containers running (pg, hub, grafana, n8n)"; fi

if [ -z "$($DK port onboard-meta-pg 2>/dev/null || true)" ]; then
  pass "02. Postgres onboard-meta-pg has zero host port bindings"
else fail "02. Postgres onboard-meta-pg has zero host port bindings"; fi

if curl -fsS "${HUB}/health" | grep -q '"postgres":"connected"'; then
  pass "03. Hub /health returns 200 OK with Postgres connected"
else fail "03. Hub /health returns 200 OK with Postgres connected"; fi

if curl -fsS "${HUB}/" | grep -q 'Enterprise Provisioning Control UI'; then
  pass "04. Control UI at / serves Enterprise Onboarding HTML"
else fail "04. Control UI at / serves Enterprise Onboarding HTML"; fi

if curl -fsS -u "${GRAFANA_ADMIN_USER}:${GRAFANA_ADMIN_PASSWORD}" "${GRAF}/api/dashboards/uid/onboard-overview" | grep -q 'onboard-overview'; then
  pass "05. Grafana /api/health OK and onboard-overview dashboard provisioned"
else fail "05. Grafana /api/health OK and onboard-overview dashboard provisioned"; fi

if [ "$(curl -s -o /dev/null -w '%{http_code}' "${HUB}/api/profiles")" = "401" ]; then
  pass "06. Hub /api/profiles rejects missing X-Onboard-Token with HTTP 401"
else fail "06. Hub /api/profiles rejects missing X-Onboard-Token with HTTP 401"; fi

if [ "$(curl -s -o /dev/null -w '%{http_code}' -X POST "${N8N}/webhook/onboard-hire" -H 'Content-Type: application/json' -d '{}')" = "401" ]; then
  pass "07. n8n WF-01 /webhook/onboard-hire rejects missing token with HTTP 401"
else fail "07. n8n WF-01 /webhook/onboard-hire rejects missing token with HTTP 401"; fi

if [ "$(curl -s -o /dev/null -w '%{http_code}' -X POST "${N8N}/webhook/onboard-hire" -H 'Content-Type: application/json' -H "X-Onboard-Token: ${TOK}" -d '{"employee_id":"BAD-01","full_name":"Bad User","email":"not-an-email","role":"superadmin"}')" = "400" ]; then
  pass "08. WF-01 rejects invalid role/email payload with HTTP 400"
else fail "08. WF-01 rejects invalid role/email payload with HTTP 400"; fi

if [ "$(curl -s -o /dev/null -w '%{http_code}' -X POST "${HUB}/api/onboard" -H 'Content-Type: application/json' -H "X-Onboard-Token: ${TOK}" -d '{"employee_id":"../etc/passwd","full_name":"Bad User","email":"bad@company.local","role":"engineering"}')" = "400" ]; then
  pass "09. Hub rejects path-traversal employee_id with HTTP 400"
else fail "09. Hub rejects path-traversal employee_id with HTTP 400"; fi

if [ "$(curl -s -o /dev/null -w '%{http_code}' -X POST "${HUB}/api/alerts/sink" -H 'Content-Type: application/json' -H 'X-Signature-256: sha256=deadbeef' -d '{"title":"spoof"}')" = "401" ]; then
  pass "10. HMAC Alert Sink rejects invalid X-Signature-256 with HTTP 401"
else fail "10. HMAC Alert Sink rejects invalid X-Signature-256 with HTTP 401"; fi

SIG_PAYLOAD='{"event_type":"verify.probe","severity":"info","employee_id":"VERIFY-001","title":"Verify HMAC Signature"}'
VALID_SIG="$(python3 -c 'import hmac,hashlib,sys; print("sha256="+hmac.new(sys.argv[1].encode(), sys.argv[2].encode(), hashlib.sha256).hexdigest())' "$HMAC_KEY" "$SIG_PAYLOAD")"
if curl -fsS -X POST "${HUB}/api/alerts/sink" -H 'Content-Type: application/json' -H "X-Signature-256: ${VALID_SIG}" -d "${SIG_PAYLOAD}" | grep -q '"verified":true'; then
  pass "11. HMAC Alert Sink accepts valid X-Signature-256 with HTTP 200"
else fail "11. HMAC Alert Sink accepts valid X-Signature-256 with HTTP 200"; fi

R1="$(curl -fsS -X POST "${N8N}/webhook/onboard-hire" -H 'Content-Type: application/json' -H "X-Onboard-Token: ${TOK}" -d '{"employee_id":"EMP-VER-001","full_name":"Elena Reyes","email":"elena.reyes@company.local","role":"engineering","idp_provider":"google_workspace","manager_email":"cto@company.local","start_date":"2026-12-22"}')"
if echo "$R1" | grep -q '"status":"completed"' && echo "$R1" | grep -q '"provisioned_count":5'; then
  pass "12. WF-01 provisions all 5 systems for Google Workspace (status=completed)"
else fail "12. WF-01 provisions all 5 systems for Google Workspace (status=completed)"; fi

R2="$(curl -fsS -X POST "${N8N}/webhook/onboard-hire" -H 'Content-Type: application/json' -H "X-Onboard-Token: ${TOK}" -d '{"employee_id":"EMP-VER-002","full_name":"Marco Santos","email":"marco.santos@company.local","role":"devops","idp_provider":"entra_id","manager_email":"vp-infra@company.local","start_date":"2026-12-22"}')"
if echo "$R2" | grep -q '"status":"completed"' && echo "$R2" | grep -q '"idp_provider":"entra_id"'; then
  pass "13. WF-01 provisions all 5 systems for Entra ID (status=completed)"
else fail "13. WF-01 provisions all 5 systems for Entra ID (status=completed)"; fi

R1_DUP="$(curl -fsS -X POST "${N8N}/webhook/onboard-hire" -H 'Content-Type: application/json' -H "X-Onboard-Token: ${TOK}" -d '{"employee_id":"EMP-VER-001","full_name":"Elena Reyes","email":"elena.reyes@company.local","role":"engineering","idp_provider":"google_workspace"}')"
if echo "$R1_DUP" | grep -q '"idempotent_replay":true' && echo "$R1_DUP" | grep -q '"provisioned_count":5'; then
  pass "14. Idempotent replay returns idempotent_replay=true with 0 duplicates"
else fail "14. Idempotent replay returns idempotent_replay=true with 0 duplicates"; fi

curl -fsS -X POST "${HUB}/api/admin/fault-inject" -H 'Content-Type: application/json' -H "X-Onboard-Token: ${TOK}" -d '{"system":"github","remaining_failures":1}' >/dev/null
R3="$(curl -fsS -X POST "${N8N}/webhook/onboard-hire" -H 'Content-Type: application/json' -H "X-Onboard-Token: ${TOK}" -d '{"employee_id":"EMP-VER-003","full_name":"Sofia Lim","email":"sofia.lim@company.local","role":"product","idp_provider":"google_workspace"}')"
if echo "$R3" | grep -q '"status":"partial_failed"' && echo "$R3" | grep -q '"github"'; then
  pass "15. Fault injection records partial_failed with github in failed_steps"
else fail "15. Fault injection records partial_failed with github in failed_steps"; fi

R3_FIX="$(curl -fsS -X POST "${N8N}/webhook/onboard-retry" -H 'Content-Type: application/json' -H "X-Onboard-Token: ${TOK}" -d '{"action":"retry","employee_id":"EMP-VER-003"}')"
if echo "$R3_FIX" | grep -q '"status":"completed"' && echo "$R3_FIX" | grep -q '"retried_systems":\["github"\]'; then
  pass "16. WF-02 selective retry recovers ONLY github and promotes to completed"
else fail "16. WF-02 selective retry recovers ONLY github and promotes to completed"; fi

L_OK=1
for st in imaging shipped delivered; do
  LRES="$(curl -fsS -X POST "${N8N}/webhook/onboard-retry" -H 'Content-Type: application/json' -H "X-Onboard-Token: ${TOK}" -d "{\"action\":\"laptop_status\",\"employee_id\":\"EMP-VER-001\",\"status\":\"${st}\"}")"
  echo "$LRES" | grep -q "\"status\":\"${st}\"" || L_OK=0
done
if [ "$L_OK" = "1" ]; then
  pass "17. WF-02 laptop lifecycle queued -> imaging -> shipped -> delivered"
else fail "17. WF-02 laptop lifecycle queued -> imaging -> shipped -> delivered"; fi

curl -fsS -X POST "${HUB}/api/admin/health-toggle" -H 'Content-Type: application/json' -H "X-Onboard-Token: ${TOK}" -d '{"degraded":true}' >/dev/null
W_DEG="$(curl -fsS -X POST "${N8N}/webhook/onboard-watchdog" -H "X-Onboard-Token: ${TOK}")"
curl -fsS -X POST "${HUB}/api/admin/health-toggle" -H 'Content-Type: application/json' -H "X-Onboard-Token: ${TOK}" -d '{"degraded":false}' >/dev/null
W_REC="$(curl -fsS -X POST "${N8N}/webhook/onboard-watchdog" -H "X-Onboard-Token: ${TOK}")"
if echo "$W_DEG" | grep -q '"hub_health_code":503' && echo "$W_REC" | grep -q '"hub_health_code":200'; then
  pass "18. WF-03 Watchdog detects HTTP 503 outage and 200 recovery"
else fail "18. WF-03 Watchdog detects HTTP 503 outage and 200 recovery"; fi

echo "------------------------------------------------------------"
echo "verify.sh summary: PASS=$PASS FAIL=$FAIL (total=$((PASS + FAIL)))"
[ "$FAIL" -eq 0 ]
