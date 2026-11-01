#!/usr/bin/env sh
# Container entrypoint: optionally wait for the database, migrate, then start.
set -eu

if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
  echo "[entrypoint] Waiting for the database"
  python - <<'PY'
import sys
import time

from sqlalchemy import create_engine, text

from backend.app.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)
last_error = None
for attempt in range(1, 31):
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        print(f"[entrypoint] Database is reachable (attempt {attempt})")
        break
    except Exception as exc:  # pragma: no cover - container startup path
        last_error = exc
        print(f"[entrypoint] Database not ready (attempt {attempt}/30): {exc}")
        time.sleep(2)
else:
    sys.exit(f"[entrypoint] Database did not become ready: {last_error}")

engine.dispose()
PY

  echo "[entrypoint] Running database migrations (alembic upgrade head)"
  alembic upgrade head
fi

if [ "${SEED_DEMO_DATA:-0}" = "1" ]; then
  echo "[entrypoint] Seeding demo data (idempotent)"
  python -m backend.app.seed
fi

exec "$@"
