#!/usr/bin/env bash
# Saves both databases, the encrypted reports and the vault keys.
#   ./backup.sh [folder]
# Original values inside are encrypted, but whoever has the data AND the keys can
# read them. Move keys-*.tar to a different, more restricted place than the rest.
set -euo pipefail
cd "$(dirname "$0")"
out=${1:-../../backups/$(date -u +%Y%m%dT%H%M%SZ)}
umask 077; mkdir -p "$out"
dc() { docker compose "$@"; }
dc exec -T vault-db pg_dump -U postgres -Fc privai_vault > "$out/vault.dump"
dc exec -T db pg_dump -U postgres -Fc privai > "$out/app.dump"
dc exec -T api tar -C /data -cf - . > "$out/artifacts.tar"
dc exec -T vault tar -C /var/lib/privai-vault -cf - . > "$out/keys-KEEP-SEPARATELY.tar"
(cd "$out" && sha256sum -- * > SHA256SUMS)
echo "Backup written to $out"
