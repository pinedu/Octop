#!/usr/bin/env bash
# ZERON 薪莫愁 — Online backup (PostgreSQL SQL.gz + /data/.octop snapshot) with retention.
set -euo pipefail

BASE_DIR="${ZERON_BASE_DIR:-/opt/zeron-xmc}"
ENV_FILE="${BASE_DIR}/config/.env"
BACKUP_DIR="${BASE_DIR}/backups"
RETENTION_DAYS="${ZERON_BACKUP_RETENTION_DAYS:-14}"

mkdir -p "${BACKUP_DIR}"
if [ ! -f "${ENV_FILE}" ]; then
  echo "[ERROR] Missing ${ENV_FILE}" >&2
  exit 1
fi

set -a
# shellcheck disable=SC1090
source "${ENV_FILE}"
set +a

STAMP="$(date +%Y%m%d-%H%M%S)"
DB_OUT="${BACKUP_DIR}/zeron-db-${STAMP}.sql.gz"
DATA_OUT="${BACKUP_DIR}/zeron-data-${STAMP}.tar.gz"

echo "[INFO] Dumping PostgreSQL database '${ZERON_DB_NAME:-zeron_xmc}'..."
docker exec zeron-xmc-pg pg_dump \
  -U "${ZERON_DB_USER:-zeron}" \
  -d "${ZERON_DB_NAME:-zeron_xmc}" \
  --clean --if-exists --no-owner --no-privileges \
  | gzip -9 > "${DB_OUT}"
chmod 600 "${DB_OUT}"

echo "[INFO] Archiving application data directory..."
docker exec zeron-xmc-app tar -czf - \
  --exclude='logs/*' \
  --exclude='pyc/*' \
  -C /data .octop > "${DATA_OUT}"
chmod 600 "${DATA_OUT}"

sha256sum "${DB_OUT}" "${DATA_OUT}" > "${BACKUP_DIR}/zeron-${STAMP}.sha256"
chmod 600 "${BACKUP_DIR}/zeron-${STAMP}.sha256"

# Prune backups older than RETENTION_DAYS
find "${BACKUP_DIR}" -maxdepth 1 -type f -name 'zeron-*' -mtime "+${RETENTION_DAYS}" -delete

echo "[OK] Backup complete:"
ls -lh "${DB_OUT}" "${DATA_OUT}"
