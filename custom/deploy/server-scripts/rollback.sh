#!/usr/bin/env bash
# ZERON 薪莫愁 — Roll back application container to previous (or given) image tag.
set -euo pipefail

BASE_DIR="${ZERON_BASE_DIR:-/opt/zeron-xmc}"
ENV_FILE="${BASE_DIR}/config/.env"
COMPOSE_FILE="${BASE_DIR}/compose/docker-compose.prod.yml"
TARGET_TAG="${1:-previous}"

if ! docker image inspect "zeron-xmc-app:${TARGET_TAG}" >/dev/null 2>&1; then
  echo "[ERROR] Image zeron-xmc-app:${TARGET_TAG} not found. Available tags:" >&2
  docker images zeron-xmc-app --format '  - {{.Tag}} ({{.CreatedSince}})' >&2
  exit 1
fi

docker tag "zeron-xmc-app:${TARGET_TAG}" zeron-xmc-app:current
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" up -d --no-deps --force-recreate app
printf '%s rollback=%s status=OK\n' "$(date -Iseconds)" "${TARGET_TAG}" >> "${BASE_DIR}/logs/releases.log"
echo "[OK] Rolled back to zeron-xmc-app:${TARGET_TAG}. Run ${BASE_DIR}/scripts/status.sh to verify."
