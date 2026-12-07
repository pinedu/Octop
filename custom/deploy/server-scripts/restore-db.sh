#!/usr/bin/env bash
# ZERON 薪莫愁 — Restore PostgreSQL database from a backup .sql.gz file.
set -euo pipefail

BASE_DIR="${ZERON_BASE_DIR:-/opt/zeron-xmc}"
ENV_FILE="${BASE_DIR}/config/.env"
COMPOSE_FILE="${BASE_DIR}/compose/docker-compose.prod.yml"
SQL_GZ="${1:-}"
CONFIRM="${2:-}"

if [ -z "${SQL_GZ}" ] || [ ! -f "${SQL_GZ}" ]; then
  echo "Usage: $0 /opt/zeron-xmc/backups/zeron-db-YYYYMMDD-HHMMSS.sql.gz --yes" >&2
  exit 1
fi
if [ "${CONFIRM}" != "--yes" ]; then
  echo "[ABORT] This will overwrite the live database. Re-run with --yes to confirm." >&2
  exit 1
fi

set -a
# shellcheck disable=SC1090
source "${ENV_FILE}"
set +a

echo "[INFO] Stopping app container before restore..."
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" stop app

echo "[INFO] Restoring ${SQL_GZ} into ${ZERON_DB_NAME:-zeron_xmc}..."
gunzip -c "${SQL_GZ}" | docker exec -i zeron-xmc-pg psql \
  -v ON_ERROR_STOP=1 \
  -U "${ZERON_DB_USER:-zeron}" \
  -d "${ZERON_DB_NAME:-zeron_xmc}" >/dev/null

echo "[INFO] Restarting app container..."
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" start app
echo "[OK] Database restored. Run ${BASE_DIR}/scripts/status.sh to verify."
