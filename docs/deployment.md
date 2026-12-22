# Enterprise deployment

You need one Linux server with Docker and Compose 2.24 or newer, 4 CPU cores and 16 GB of memory. A language model on the same server needs more; a GPU helps a lot.

## Install

On Ubuntu or Debian, one command installs Docker if needed, downloads the project, creates the secrets and builds the images:

```bash
curl -fsSL https://raw.githubusercontent.com/abuwalid1998/PrivAI/main/install.sh | bash -s -- --enterprise privai.bank.local admin@bank.example BANK
```

Or step by step:

```bash
cd deployment/compose
```

```bash
./setup.sh privai.bank.local admin@bank.example BANK
```

```bash
docker compose up -d --build
```

`setup.sh` creates random secrets, a test certificate and `.env`. It prints where the first administrator password is. Replace `certs/server.crt` and `certs/server.key` with your own, then sign in, add people and change the administrator's password.

## Choose the AI

`providers.yaml` lists the models. To run Ollama on this server:

```bash
docker compose --profile ollama up -d
```

Its network has no internet access. Load a model through a temporary container that shares the same volume:

```bash
docker run -d --name model-loader -v privai_models:/root/.ollama ollama/ollama && docker exec model-loader ollama pull qwen2.5:7b && docker rm -f model-loader
```

For a model on another machine, add it to `providers.yaml` and give the gateway a route:

```bash
docker compose -f compose.yaml -f compose.lan-ai.yaml up -d
```

A policy must also list the provider under **Allowed AI**.

## Single sign-on

Register a confidential client with the redirect address `https://<your host>/api/v1/auth/oidc/callback`. Send the roles `ANALYST`, `REVIEWER`, `POLICY_MANAGER`, `AUDITOR` or `ADMIN` in a `roles` claim and the department in a `department` claim. Set the `PRIVAI_OIDC_*` lines in `.env`, write the client secret to `secrets/privai_oidc_client_secret`, and run `docker compose up -d`.

If your identity provider uses an internal certificate authority, mount its certificate into `api` and set `SSL_CERT_FILE` to it.

## Keys in HashiCorp Vault or OpenBao

Enable the Transit engine and create a token that may create, update, encrypt, decrypt, rotate and HMAC with keys named `privai-*`. Write it to `secrets/privai_vault_transit_token`, set `PRIVAI_KMS=transit` and `PRIVAI_TRANSIT_ADDR` in `.env`, then:

```bash
docker compose -f compose.yaml -f compose.kms.yaml up -d
```

Choose this before you store data. Moving existing data from the key file to a KMS is not supported.

## Backup and restore

```bash
./backup.sh
```

Move `keys-KEEP-SEPARATELY.tar` to a more restricted place than the rest: together they reveal everything. With an external KMS, back up the KMS as well.

```bash
./restore.sh ../../backups/<folder>
```

The restore checks the files first and verifies the audit trail at the end.

## A server without internet

On a connected computer, run `./offline-bundle.sh`. Copy `dist-offline/` to the server, check it with `sha256sum -c SHA256SUMS`, then `docker load -i images.tar.gz`, unpack `deployment.tar.gz`, and run `setup.sh` and `docker compose up -d`.

## Monitoring

```bash
docker compose --profile monitoring up -d
```

Prometheus answers on http://localhost:9090 on the server itself. Alerts are in `deployment/monitoring/alerts.yml`; connect your Alertmanager to receive them. `/health` shows whether the database, vault and detection model work.

## Several institutions on one server

```bash
docker compose exec api python -m app.cli add-tenant --code BANK2 --name "Second bank" --email admin@bank2.example
```
