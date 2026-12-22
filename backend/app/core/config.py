"""Application configuration.

Every setting can come from an environment variable (``PRIVAI_<NAME>``) or, for
secrets, from a file named ``privai_<name>`` in /run/secrets (Docker secrets).
The two editions share this file; the edition only changes the defaults and the
start-up checks in ``validate_enterprise``.
"""
from __future__ import annotations

import os
import secrets as _secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

SECRETS_DIR = os.environ.get("PRIVAI_SECRETS_DIR", "/run/secrets")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PRIVAI_",
        secrets_dir=SECRETS_DIR if Path(SECRETS_DIR).is_dir() else None,
        extra="ignore",
    )

    edition: Literal["local", "enterprise"] = "local"
    data_dir: Path = Path("./data")
    public_url: str = "http://localhost:8080"
    allowed_hosts: str = "localhost,127.0.0.1"
    static_dir: Path | None = None

    # Databases. The owner URL is only used by the one-off migration step.
    database_url: str = ""
    owner_database_url: str = ""

    # Sessions
    session_secret: str = ""
    session_minutes: int = 480
    cookie_secure: bool = False

    # OIDC (enterprise)
    oidc_issuer: str = ""
    oidc_discovery_url: str = ""  # only if the back channel differs from the issuer
    oidc_client_id: str = ""
    oidc_client_secret: str = ""
    oidc_tenant: str = ""
    oidc_role_claim: str = "roles"
    oidc_department_claim: str = "department"
    oidc_required_acr: str = ""  # e.g. an MFA assurance level
    password_login: bool = True
    bootstrap_tenant: str = "LOCAL"
    bootstrap_admin_email: str = ""
    bootstrap_admin_password: str = ""

    # Vault client
    vault_mode: Literal["embedded", "remote"] = "embedded"
    vault_url: str = "http://vault:8201"
    vault_client_secret: str = ""

    # AI gateway client
    gateway_mode: Literal["embedded", "remote"] = "embedded"
    gateway_url: str = "http://gateway:8202"
    gateway_client_secret: str = ""

    # Jobs and shared state
    jobs: Literal["thread", "celery"] = "thread"
    redis_url: str = ""

    # Object storage (always client-side encrypted)
    storage: Literal["filesystem", "s3"] = "filesystem"
    s3_endpoint: str = ""
    s3_bucket: str = "privai-artifacts"
    s3_access_key: str = ""
    s3_secret_key: str = ""

    # Controls
    separation_of_duties: bool | None = None  # default: on for enterprise
    bulk_detokenize_threshold: int | None = None  # default: 10 enterprise, 200 local
    assessment_max_age_hours: int = 24
    max_upload_mb: int = 20
    max_records: int = 20000
    rate_limit_per_minute: int = 240
    login_attempts_per_minute: int = 10
    ner_enabled: bool = True
    ner_model: str = "en_core_web_md"

    # Audit export for a SIEM
    audit_log_file: str = ""
    syslog_address: str = ""  # host:port, UDP

    # ---- derived -------------------------------------------------------
    @property
    def sod(self) -> bool:
        return self.edition == "enterprise" if self.separation_of_duties is None else self.separation_of_duties

    @property
    def bulk_threshold(self) -> int:
        return (10 if self.edition == "enterprise" else 200) if self.bulk_detokenize_threshold is None else self.bulk_detokenize_threshold

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{self.data_dir.resolve()}/privai.db"

    def _local_secret(self, name: str) -> str:
        """Local edition: create a random secret on first start (mode 0600)."""
        folder = self.data_dir / "secrets"
        folder.mkdir(parents=True, exist_ok=True)
        os.chmod(folder, 0o700)
        path = folder / name
        if not path.exists():
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as fh:
                fh.write(_secrets.token_urlsafe(48))
        return path.read_text().strip()

    def finalize(self) -> "Settings":
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if self.edition == "local":
            self.session_secret = self.session_secret or self._local_secret("session")
            self.vault_client_secret = self.vault_client_secret or self._local_secret("vault-client")
            self.gateway_client_secret = self.gateway_client_secret or self._local_secret("gateway-client")
        else:
            self.validate_enterprise()
        return self

    def validate_enterprise(self) -> None:
        problems = []
        for name in ("session_secret", "vault_client_secret", "gateway_client_secret"):
            if len(getattr(self, name)) < 32:
                problems.append(f"PRIVAI_{name.upper()} must be set to at least 32 characters")
        if not self.database_url.startswith("postgresql"):
            problems.append("PRIVAI_DATABASE_URL must point at PostgreSQL")
        if self.vault_mode != "remote":
            problems.append("PRIVAI_VAULT_MODE must be 'remote' (the vault runs as its own service)")
        if self.gateway_mode != "remote":
            problems.append("PRIVAI_GATEWAY_MODE must be 'remote' (the AI gateway runs as its own service)")
        if not self.cookie_secure:
            problems.append("PRIVAI_COOKIE_SECURE must be true (serve the UI over HTTPS)")
        if problems:
            raise RuntimeError("Refusing to start the enterprise edition:\n - " + "\n - ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return Settings().finalize()
