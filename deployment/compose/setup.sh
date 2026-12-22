#!/usr/bin/env bash
# Creates .env, random secrets and, unless you supply your own, a test certificate.
# Safe to run again: it never replaces anything that exists.
#   ./setup.sh privai.bank.local admin@bank.example BANK
set -euo pipefail
cd "$(dirname "$0")"
host=${1:?usage: ./setup.sh <host name> <administrator email> [institution code]}
email=${2:?usage: ./setup.sh <host name> <administrator email> [institution code]}
tenant=${3:-BANK}
[[ $host =~ ^[A-Za-z0-9.-]+$ && $tenant =~ ^[A-Za-z0-9-]{2,30}$ && $email =~ ^[^[:space:]\'\"\$]+@[^[:space:]\'\"\$]+$ ]] || { echo "Check the host name, email and institution code."; exit 1; }
umask 077
mkdir -p secrets certs && chmod 700 secrets certs
# Files are readable inside the containers; on this server the 0700 folder protects them.
put() { [ -e "secrets/$1" ] || { printf %s "$2" > "secrets/$1"; chmod 444 "secrets/$1"; }; }
rnd() { openssl rand -hex "${1:-32}"; }
for s in db_admin db_owner db_app db_vault redis_password privai_session_secret privai_vault_client_secret privai_gateway_client_secret; do put $s "$(rnd)"; done
put privai_bootstrap_admin_password "$(rnd 12)"
for s in privai_oidc_client_secret privai_vault_transit_token privai_s3_access_key privai_s3_secret_key; do put $s ""; done
put privai_database_url "postgresql+psycopg://privai_app:$(cat secrets/db_app)@db/privai"
put privai_owner_database_url "postgresql+psycopg://privai_owner:$(cat secrets/db_owner)@db/privai"
put privai_vault_database_url "postgresql+psycopg://privai_vault:$(cat secrets/db_vault)@vault-db/privai_vault"
put privai_redis_url "redis://:$(cat secrets/redis_password)@redis:6379/0"
if [ ! -e certs/server.crt ]; then
  openssl req -x509 -newkey rsa:3072 -nodes -days 365 -subj "/CN=PrivAI test CA" -keyout certs/ca.key -out certs/ca.crt -addext "basicConstraints=critical,CA:TRUE" 2>/dev/null
  openssl req -newkey rsa:3072 -nodes -subj "/CN=$host" -keyout certs/server.key -out certs/server.csr 2>/dev/null
  openssl x509 -req -in certs/server.csr -CA certs/ca.crt -CAkey certs/ca.key -CAcreateserial -days 365 -out certs/server.crt -extfile <(printf 'subjectAltName=DNS:%s,DNS:localhost\nextendedKeyUsage=serverAuth' "$host") 2>/dev/null
  rm certs/server.csr
  echo "Made a test certificate. For production put your own in certs/server.crt and certs/server.key."
fi
chmod 444 certs/server.crt certs/server.key
if [ ! -e .env ]; then
  sed -e "s|^PRIVAI_HOST=.*|PRIVAI_HOST=$host|" -e "s|^PRIVAI_ADMIN_EMAIL=.*|PRIVAI_ADMIN_EMAIL=$email|" -e "s|^PRIVAI_TENANT=.*|PRIVAI_TENANT=$tenant|" .env.example > .env
fi
echo "Ready. Next: docker compose up -d --build"
echo "Sign in at https://$host as $email. The first password is in $(pwd)/secrets/privai_bootstrap_admin_password"
