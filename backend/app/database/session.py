"""Engine, tenant-scoped sessions, schema creation and row-level security."""
from __future__ import annotations

import uuid
from functools import lru_cache

from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from ..core.config import get_settings
from ..vault.service import make_engine
from .models import TENANT_TABLES, Base


@lru_cache
def engine() -> Engine:
    eng = make_engine(get_settings().db_url)
    if eng.dialect.name == "sqlite":
        event.listen(eng, "connect", lambda c, _: c.execute("PRAGMA foreign_keys=ON"))
    return eng


@event.listens_for(Session, "after_begin")
def _bind_tenant(session: Session, _tx, connection) -> None:
    """Tell PostgreSQL which tenant this transaction belongs to. The policies in
    ``_postgres_security`` hide every other tenant's rows, even from a query that
    forgot its WHERE clause. Transaction-local, so pooled connections stay clean."""
    if connection.dialect.name == "postgresql" and "tenant" in session.info:
        connection.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(session.info["tenant"] or "")})


def open_session(tenant: uuid.UUID | None) -> Session:
    return sessionmaker(engine(), expire_on_commit=False, info={"tenant": tenant})()


APPEND_ONLY_SQLITE = [
    f"CREATE TRIGGER IF NOT EXISTS audit_no_{op} BEFORE {op} ON audit_events "
    f"BEGIN SELECT RAISE(ABORT, 'audit events are append-only'); END" for op in ("UPDATE", "DELETE")
]


def init_schema(eng: Engine, app_role: str = "privai_app") -> None:
    """Idempotent. On PostgreSQL run it as the owner role, not the app role."""
    Base.metadata.create_all(eng)
    with eng.begin() as c:
        if eng.dialect.name == "sqlite":
            for stmt in APPEND_ONLY_SQLITE:
                c.execute(text(stmt))
        else:
            for stmt in _postgres_security(app_role):
                c.execute(text(stmt))


def _postgres_security(role: str) -> list[str]:
    cond = "tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"
    out = [f"GRANT USAGE ON SCHEMA public TO {role}", f"GRANT SELECT, INSERT, UPDATE ON tenants TO {role}"]
    for t in TENANT_TABLES:
        grants = "SELECT, INSERT" if t == "audit_events" else "SELECT, INSERT, UPDATE, DELETE"
        out += [
            f"GRANT {grants} ON {t} TO {role}",
            f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY",
            f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY",
            f"DROP POLICY IF EXISTS tenant_isolation ON {t}",
            f"CREATE POLICY tenant_isolation ON {t} USING ({cond}) WITH CHECK ({cond})",
        ]
    out += [
        "CREATE OR REPLACE FUNCTION privai_append_only() RETURNS trigger LANGUAGE plpgsql AS "
        "$$ BEGIN RAISE EXCEPTION 'audit events are append-only'; END $$",
        "DROP TRIGGER IF EXISTS audit_append_only ON audit_events",
        "CREATE TRIGGER audit_append_only BEFORE UPDATE OR DELETE ON audit_events "
        "FOR EACH ROW EXECUTE FUNCTION privai_append_only()",
        "DROP TRIGGER IF EXISTS audit_no_truncate ON audit_events",
        "CREATE TRIGGER audit_no_truncate BEFORE TRUNCATE ON audit_events "
        "FOR EACH STATEMENT EXECUTE FUNCTION privai_append_only()",
    ]
    return out
