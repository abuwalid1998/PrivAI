#!/usr/bin/env bash
# On a connected computer: packs everything a server without internet needs.
#   ./offline-bundle.sh        writes ../../dist-offline/
# On the server: check SHA256SUMS, unpack, docker load -i images.tar.gz, ./setup.sh ..., docker compose up -d
set -euo pipefail
cd "$(dirname "$0")"
export PRIVAI_HOST=${PRIVAI_HOST:-unused}
out=../../dist-offline; mkdir -p "$out"
docker compose --profile ollama --profile monitoring pull --ignore-buildable -q
docker compose build
docker compose --profile ollama --profile monitoring config --images | sort -u | xargs docker save | gzip > "$out/images.tar.gz"
tar -C ../.. --exclude=deployment/compose/secrets --exclude=deployment/compose/certs --exclude=deployment/compose/.env -czf "$out/deployment.tar.gz" deployment docs README.md
(cd "$out" && sha256sum images.tar.gz deployment.tar.gz > SHA256SUMS)
echo "Bundle written to $(cd "$out" && pwd). Language models are separate: copy the 'privai_models' volume."
