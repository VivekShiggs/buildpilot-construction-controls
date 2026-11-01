#!/usr/bin/env bash
# Restore a BuildPilot PostgreSQL backup into a target database.
#
# DANGER: this replaces objects in the target database.
#
# Usage:
#   DATABASE_URL="postgresql+psycopg://user:pass@host:5432/buildpilot" \
#     ./scripts/restore_postgres.sh ./backups/buildpilot-20260101T000000Z.dump
set -euo pipefail

: "${DATABASE_URL:?DATABASE_URL must be set}"
BACKUP_FILE="${1:?Usage: restore_postgres.sh <backup.dump>}"
[ -f "$BACKUP_FILE" ] || { echo "Backup file not found: $BACKUP_FILE" >&2; exit 1; }

PG_URL="${DATABASE_URL/postgresql+psycopg/postgresql}"
PG_URL="${PG_URL/postgresql+psycopg2/postgresql}"

read -r -p "Restore $(basename "$BACKUP_FILE") into the configured database? Type 'restore' to continue: " CONFIRM
[ "$CONFIRM" = "restore" ] || { echo "Aborted."; exit 1; }

echo "[restore] restoring $BACKUP_FILE"
pg_restore --clean --if-exists --no-owner --no-acl --dbname="$PG_URL" "$BACKUP_FILE"

echo "[restore] applying any newer migrations"
alembic upgrade head
echo "[restore] done. Verify with: curl -fsS http://<host>/api/health"
