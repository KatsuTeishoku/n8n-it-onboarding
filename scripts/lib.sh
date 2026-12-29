#!/usr/bin/env bash
set -euo pipefail

if docker info >/dev/null 2>&1; then
  DK="docker"
else
  DK="sudo docker"
fi

load_env() {
  if [ -f .env ]; then
    set -a
    # shellcheck disable=SC1091
    source .env
    set +a
  fi
}
