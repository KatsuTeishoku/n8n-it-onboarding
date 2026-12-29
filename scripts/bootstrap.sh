#!/usr/bin/env bash
set -euo pipefail

MODE="${1:-standalone}"
if [ "$MODE" != "standalone" ] && [ "$MODE" != "attach" ]; then
  echo "Usage: $0 [standalone|attach]" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
cd "$PROJECT_ROOT"

# shellcheck disable=SC1091
source "$SCRIPT_DIR/lib.sh"

rand_hex() {
  python3 -c "import secrets; print(secrets.token_hex($1))"
}

echo "[bootstrap.sh] Project 16: n8n Employee IT Onboarding (mode=$MODE)"

if [ ! -f .env ]; then
  echo "[bootstrap.sh] Generating .env with cryptographically random secrets..."
  cat > .env <<EOF
PROJECT_VERSION=1.0.0
TZ=Asia/Manila
CONNECTOR_MODE=mock
DEFAULT_IDP_PROVIDER=google_workspace
GOOGLE_WORKSPACE_DOMAIN=company.local
ENTRA_TENANT_ID=
ENTRA_CLIENT_ID=
ENTRA_CLIENT_SECRET=
SLACK_SCIM_TOKEN=
GITHUB_ORG=company-eng
GITHUB_TOKEN=
JIRA_BASE_URL=
JIRA_API_EMAIL=
JIRA_API_TOKEN=
META_PG_DB=onboard_meta
META_PG_USER=onboard_admin
META_PG_PASSWORD=$(rand_hex 20)
HUB_HOST_PORT=8106
ONBOARD_API_TOKEN=$(rand_hex 24)
ONBOARD_HMAC_SECRET=$(rand_hex 32)
LAPTOP_SLA_HOURS=48
GRAFANA_HOST_PORT=3008
GRAFANA_ADMIN_USER=admin
GRAFANA_ADMIN_PASSWORD=$(rand_hex 16)
N8N_HOST_PORT=5686
N8N_ENCRYPTION_KEY=$(rand_hex 24)
N8N_OWNER_EMAIL=admin@onboard.local
N8N_OWNER_PASSWORD=Onb!$(rand_hex 10)
N8N_WEBHOOK_BASE=http://127.0.0.1:5686
N8N_CONTAINER=onboard-n8n
EOF
  chmod 600 .env
fi

load_env

if [ "$MODE" = "standalone" ]; then
  $DK compose --profile standalone up -d --build
else
  $DK compose up -d --build
  $DK network connect onboard_net n8n 2>/dev/null || true
fi

echo "[bootstrap.sh] Waiting for it-onboarding-hub and Grafana..."
for _ in $(seq 1 45); do
  if curl -fsS "http://127.0.0.1:${HUB_HOST_PORT}/health" >/dev/null 2>&1 && \
     curl -fsS "http://127.0.0.1:${GRAFANA_HOST_PORT}/api/health" | grep -q '"ok"'; then
    break
  fi
  sleep 2
done

if [ "$MODE" = "standalone" ]; then
  echo "[bootstrap.sh] Waiting for standalone n8n on 127.0.0.1:${N8N_HOST_PORT}..."
  for _ in $(seq 1 45); do
    if curl -fsS "http://127.0.0.1:${N8N_HOST_PORT}/healthz/readiness" >/dev/null 2>&1; then
      break
    fi
    sleep 2
  done

  curl -sS -X POST "http://127.0.0.1:${N8N_HOST_PORT}/rest/owner/setup" \
    -H "Content-Type: application/json" \
    -d "{\"email\":\"${N8N_OWNER_EMAIL}\",\"firstName\":\"Jhaycee\",\"lastName\":\"Acain\",\"password\":\"${N8N_OWNER_PASSWORD}\"}" \
    >/dev/null 2>&1 || true

  echo "[bootstrap.sh] Importing and activating n8n workflows 01-03..."
  for wf in /workflows/01-employee-it-onboarding.json /workflows/02-retry-and-laptop-tracker.json /workflows/03-onboarding-sla-watchdog.json; do
    $DK exec "$N8N_CONTAINER" n8n import:workflow --input="$wf" >/dev/null
  done
  for wid in onboard-wf-01 onboard-wf-02 onboard-wf-03; do
    $DK exec "$N8N_CONTAINER" n8n publish:workflow --id="$wid" >/dev/null 2>&1 || \
      $DK exec "$N8N_CONTAINER" n8n update:workflow --id="$wid" --active=true >/dev/null 2>&1 || true
  done
  $DK restart "$N8N_CONTAINER" >/dev/null
  for _ in $(seq 1 45); do
    if curl -fsS "http://127.0.0.1:${N8N_HOST_PORT}/healthz/readiness" >/dev/null 2>&1; then
      break
    fi
    sleep 2
  done
fi

echo "[bootstrap.sh] Stack ready!"
echo "  Control UI : http://127.0.0.1:${HUB_HOST_PORT}/"
echo "  Grafana    : http://127.0.0.1:${GRAFANA_HOST_PORT}/d/onboard-overview"
if [ "$MODE" = "standalone" ]; then
  echo "  n8n        : http://127.0.0.1:${N8N_HOST_PORT}/"
fi
