#!/usr/bin/env bash
set -euo pipefail
: "${RESTORE_TEST_DATABASE_URL:?Set an isolated disposable database URL}"
: "${1:?Provide backup filename}"
test "${CONFIRM_DISPOSABLE_RESTORE:-}" = YES
pg_restore --exit-on-error --no-owner --no-privileges --dbname="$RESTORE_TEST_DATABASE_URL" "$1"
psql "$RESTORE_TEST_DATABASE_URL" -v ON_ERROR_STOP=1 -c 'SELECT version FROM schema_migrations ORDER BY version'
