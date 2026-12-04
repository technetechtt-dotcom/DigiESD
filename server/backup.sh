#!/usr/bin/env bash
set -euo pipefail
umask 077
: "${BACKUP_DATABASE_URL:?Set a dedicated backup database connection}"
: "${1:?Provide an encrypted-volume destination filename}"
pg_dump --format=custom --no-owner --no-privileges --file="$1" "$BACKUP_DATABASE_URL"
pg_restore --list "$1" >/dev/null
