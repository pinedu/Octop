#!/usr/bin/env bash
# ZERON 薪莫愁 — Health & operational status check.
set -euo pipefail

BASE_DIR="${ZERON_BASE_DIR:-/opt/zeron-xmc}"
ENV_FILE="${BASE_DIR}/config/.env"
COMPOSE_FILE="${BASE_DIR}/compose/docker-compose.prod.yml"

if [ -f "${ENV_FILE}" ]; then
  set -a
  # shellcheck disable=SC1090
  source "${ENV_FILE}"
  set +a
fi

PORT="${ZERON_PORT:-8098}"

echo "=== Containers ==="
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" ps

echo ""
echo "=== API Health (127.0.0.1:${PORT}) ==="
curl -fsS --max-time 5 "http://127.0.0.1:${PORT}/api/health" && echo ""
curl -fsS --max-time 5 "http://127.0.0.1:${PORT}/api/ext/health" && echo ""
curl -fsS --max-time 5 "http://127.0.0.1:${PORT}/api/ext/platform/policy" && echo ""
curl -fsS --max-time 5 "http://127.0.0.1:${PORT}/api/setup/status" && echo ""

echo ""
echo "=== PostgreSQL ==="
docker exec zeron-xmc-pg pg_isready -U "${ZERON_DB_USER:-zeron}" -d "${ZERON_DB_NAME:-zeron_xmc}"
docker exec zeron-xmc-pg psql -U "${ZERON_DB_USER:-zeron}" -d "${ZERON_DB_NAME:-zeron_xmc}" -Atc "SELECT 'pgvector=' || extversion FROM pg_extension WHERE extname = 'vector';" || true

echo ""
echo "=== Disk & Backups ==="
df -h "${BASE_DIR}"
ls -lh "${BASE_DIR}/backups" 2>/dev/null | tail -n 10 || echo "(no backups yet)"

echo ""
echo "=== Recent Releases ==="
tail -n 5 "${BASE_DIR}/logs/releases.log" 2>/dev/null || echo "(no release records yet)"
