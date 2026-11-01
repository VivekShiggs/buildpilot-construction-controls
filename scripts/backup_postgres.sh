#!/usr/bin/env bash
# PostgreSQL logical backup for BuildPilot.
#
# Usage:
#   DATABASE_URL="postgresql+psycopg://user:pass@host:5432/buildpilot" ./scripts/backup_postgres.sh
#
# Optional environment:
#   BACKUP_DIR             local directory (default ./backups)
#   BACKUP_S3_URI          e.g. s3://buildpilot-backups/prod  (uploads with SSE)
#   BACKUP_RETENTION_DAYS  local retention (default 14)
set -euo pipefail

: "${DATABASE_URL:?DATABASE_URL must be set}"

PG_URL="${DATABASE_URL/postgresql+psycopg/postgresql}"
PG_URL="${PG_URL/postgresql+psycopg2/postgresql}"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_DIR="${BACKUP_DIR:-./backups}"
mkdir -p "$OUT_DIR"
FILE="$OUT_DIR/buildpilot-${STAMP}.dump"

echo "[backup] dumping database to $FILE"
pg_dump --no-owner --no-acl --format=custom --file="$FILE" "$PG_URL"

if [ -n "${BACKUP_S3_URI:-}" ]; then
  echo "[backup] uploading to ${BACKUP_S3_URI}/$(basename "$FILE")"
  aws s3 cp "$FILE" "${BACKUP_S3_URI}/$(basename "$FILE")" --sse AES256
fi

if [ -n "${BACKUP_RETENTION_DAYS:-}" ]; then
  find "$OUT_DIR" -name 'buildpilot-*.dump' -type f -mtime "+${BACKUP_RETENTION_DAYS}" -print -delete
fi

echo "[backup] done: $FILE ($(du -h "$FILE" | cut -f1))"
