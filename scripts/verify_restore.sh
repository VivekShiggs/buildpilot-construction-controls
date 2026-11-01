#!/usr/bin/env bash
# Verify a backup by restoring it into a scratch database.
#
# Usage (staging example):
#   SOURCE_DATABASE_URL="postgresql+psycopg://.../buildpilot" \
#   SCRATCH_DATABASE_URL="postgresql+psycopg://.../buildpilot_restore_test" \
#     ./scripts/verify_restore.sh ./backups/buildpilot-XXXX.dump
set -euo pipefail

: "${SCRATCH_DATABASE_URL:?SCRATCH_DATABASE_URL must be set}"
BACKUP_FILE="${1:?Usage: verify_restore.sh <backup.dump>}"

echo "[verify] restoring into scratch database"
DATABASE_URL="$SCRATCH_DATABASE_URL" ./scripts/restore_postgres.sh "$BACKUP_FILE" <<< "restore"

echo "[verify] row counts"
DATABASE_URL="$SCRATCH_DATABASE_URL" python - <<'PY'
import os
import sqlalchemy as sa

url = os.environ["DATABASE_URL"].replace("postgresql+psycopg", "postgresql")
engine = sa.create_engine(url)
checks = ["companies", "users", "projects", "tasks", "budgets", "expenses", "documents"]
with engine.connect() as con:
    for table in checks:
        count = con.execute(sa.text(f"select count(*) from {table}")).scalar()
        print(f"  {table:12s} {count}")
PY

echo "[verify] backup restored successfully"
