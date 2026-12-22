#!/bin/sh
set -eu
psql -v ON_ERROR_STOP=1 -v pw="$(cat /run/secrets/db_vault)" <<'SQL'
CREATE ROLE privai_vault LOGIN PASSWORD :'pw' NOSUPERUSER;
CREATE DATABASE privai_vault OWNER privai_vault;
REVOKE ALL ON DATABASE privai_vault FROM PUBLIC;
SQL
