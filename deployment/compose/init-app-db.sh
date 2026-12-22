#!/bin/sh
# Two roles: the owner creates tables, the app role can only use them and is
# subject to row-level security.
set -eu
psql -v ON_ERROR_STOP=1 -v owner_pw="$(cat /run/secrets/db_owner)" -v app_pw="$(cat /run/secrets/db_app)" <<'SQL'
CREATE ROLE privai_owner LOGIN PASSWORD :'owner_pw' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE privai_app LOGIN PASSWORD :'app_pw' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE privai OWNER privai_owner;
REVOKE ALL ON DATABASE privai FROM PUBLIC;
GRANT CONNECT ON DATABASE privai TO privai_app;
\connect privai
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT ALL ON SCHEMA public TO privai_owner;
SQL
