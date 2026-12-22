#!/usr/bin/env bash
# Replaces ALL current data with a backup.   ./restore.sh <folder>
set -euo pipefail
from=$(cd "${1:?usage: ./restore.sh <backup folder>}" && pwd)
cd "$(dirname "$0")"
(cd "$from" && sha256sum -c --quiet SHA256SUMS)
if [ "${2:-}" != "--yes" ]; then read -rp "This replaces all current data with $from. Type RESTORE: " a; [ "$a" = RESTORE ] || exit 1; fi
dc() { docker compose "$@"; }
dc up -d --wait db vault-db
dc stop proxy api worker scheduler vault
load() { dc exec -T "$1" sh -c "psql -q -U postgres -c 'DROP DATABASE IF EXISTS $2 WITH (FORCE)' -c 'CREATE DATABASE $2 OWNER $3' -c 'REVOKE ALL ON DATABASE $2 FROM PUBLIC' ${4:+-c '$4'} && pg_restore -U postgres -d $2 --exit-on-error" < "$5"; }
load vault-db privai_vault privai_vault "" "$from/vault.dump"
load db privai privai_owner "GRANT CONNECT ON DATABASE privai TO privai_app" "$from/app.dump"
dc run --rm -T --no-deps --entrypoint sh api -c 'find /data -mindepth 1 -delete; tar -C /data -xf -' < "$from/artifacts.tar"
dc run --rm -T --no-deps --entrypoint sh vault -c 'find /var/lib/privai-vault -mindepth 1 -delete; tar -C /var/lib/privai-vault -xf -' < "$from/keys-KEEP-SEPARATELY.tar"
dc up -d --wait
dc exec -T api python -m app.cli verify-audit
