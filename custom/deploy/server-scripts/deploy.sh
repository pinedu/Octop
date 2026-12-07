#!/usr/bin/env bash
# ZERON 薪莫愁 — Standardized release build, rollout, and health verification.
set -euo pipefail

BASE_DIR="${ZERON_BASE_DIR:-/opt/zeron-xmc}"
ENV_FILE="${BASE_DIR}/config/.env"
COMPOSE_FILE="${BASE_DIR}/compose/docker-compose.prod.yml"
LOG_DIR="${BASE_DIR}/logs"
RELEASE_LOG="${LOG_DIR}/releases.log"

mkdir -p "${LOG_DIR}"
if [ ! -f "${ENV_FILE}" ]; then
  echo "[ERROR] Missing ${ENV_FILE}. Copy server.env.example and configure secrets first." >&2
  exit 1
fi

set -a
# shellcheck disable=SC1090
source "${ENV_FILE}"
set +a

PORT="${ZERON_PORT:-8098}"
STAMP="$(date +%Y%m%d-%H%M%S)"
REV="${1:-${STAMP}}"
RELEASE_TAG="rel-${REV}"

echo "=== [ZERON 薪莫愁] Deploying release: ${RELEASE_TAG} ==="
echo "Compose : ${COMPOSE_FILE}"
echo "Source  : ${ZERON_SRC_DIR:-${BASE_DIR}/src}"
echo "Port    : ${PORT}"

# Preserve current image as rollback target if it exists.
if docker image inspect zeron-xmc-app:current >/dev/null 2>&1; then
  docker tag zeron-xmc-app:current zeron-xmc-app:previous
  echo "[INFO] Tagged previous image as zeron-xmc-app:previous"
fi

# Build pgvector-enabled PostgreSQL + new app image and tag immutably + current.
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" build pg app
docker tag zeron-xmc-app:current "zeron-xmc-app:${RELEASE_TAG}"

# Start/recreate PostgreSQL first, wait until ready, and ensure pgvector extension exists.
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" up -d pg
DB_USER="${ZERON_DB_USER:-zeron}"
DB_NAME="${ZERON_DB_NAME:-zeron_xmc}"
PG_READY=0
for i in $(seq 1 30); do
  if docker exec zeron-xmc-pg pg_isready -U "${DB_USER}" -d "${DB_NAME}" >/dev/null 2>&1; then
    PG_READY=1
    break
  fi
  sleep 2
done
if [ "${PG_READY}" -ne 1 ]; then
  echo "[ERROR] PostgreSQL did not become ready in time." >&2
  docker logs --tail 40 zeron-xmc-pg >&2 || true
  exit 1
fi
docker exec zeron-xmc-pg psql -U "${DB_USER}" -d "${DB_NAME}" -c "CREATE EXTENSION IF NOT EXISTS vector;" >/dev/null
echo "[OK] pgvector  : CREATE EXTENSION IF NOT EXISTS vector verified"

docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" up -d --no-deps --force-recreate app

echo "[INFO] Waiting for http://127.0.0.1:${PORT}/api/health ..."
READY=0
for i in $(seq 1 60); do
  if curl -fsS --max-time 3 "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1 \
     && curl -fsS --max-time 3 "http://127.0.0.1:${PORT}/api/ext/health" >/dev/null 2>&1; then
    READY=1
    break
  fi
  sleep 2
done

if [ "${READY}" -ne 1 ]; then
  echo "[ERROR] Health check timed out after 120s. Recent app logs:" >&2
  docker logs --tail 80 zeron-xmc-app >&2 || true
  exit 1
fi

# Verify managed platform policy & setup lockdown.
POLICY_JSON="$(curl -fsS "http://127.0.0.1:${PORT}/api/ext/platform/policy")"
EXT_HEALTH_JSON="$(curl -fsS "http://127.0.0.1:${PORT}/api/ext/health")"
SETUP_CODE="$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' -d '{"driver":"sqlite"}' "http://127.0.0.1:${PORT}/api/setup/database")"

echo "[OK] Policy    : ${POLICY_JSON}"
echo "[OK] ExtHealth : ${EXT_HEALTH_JSON}"
echo "[OK] SetupLock : POST /api/setup/database -> HTTP ${SETUP_CODE}"

if [ "${SETUP_CODE}" != "403" ]; then
  echo "[WARN] Expected HTTP 403 on /api/setup/database, got ${SETUP_CODE}" >&2
fi
if ! printf '%s' "${EXT_HEALTH_JSON}" | grep -q '"knowledge_ready":true'; then
  echo "[WARN] Knowledge base is not reporting knowledge_ready=true yet: ${EXT_HEALTH_JSON}" >&2
fi

printf '%s release=%s status=OK port=%s\n' "$(date -Iseconds)" "${RELEASE_TAG}" "${PORT}" >> "${RELEASE_LOG}"

# Prune old release tags beyond latest 5 (keep current & previous).
OLD_TAGS="$(docker images --format '{{.Tag}}' zeron-xmc-app | grep '^rel-' | sort -r | tail -n +6 || true)"
if [ -n "${OLD_TAGS}" ]; then
  for tag in ${OLD_TAGS}; do
    docker rmi "zeron-xmc-app:${tag}" >/dev/null 2>&1 || true
  done
fi

echo "=== [ZERON 薪莫愁] Release ${RELEASE_TAG} is LIVE on port ${PORT} ==="
