#!/usr/bin/env bash
# ZERON 薪莫愁 — Tail service logs (app | pg).
set -euo pipefail

BASE_DIR="${ZERON_BASE_DIR:-/opt/zeron-xmc}"
ENV_FILE="${BASE_DIR}/config/.env"
COMPOSE_FILE="${BASE_DIR}/compose/docker-compose.prod.yml"
SERVICE="${1:-app}"
LINES="${2:-200}"

exec docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" logs -f --tail "${LINES}" "${SERVICE}"
