"""Operations: python -m app.cli <command>"""
from __future__ import annotations

import argparse
import getpass
import json
import sys

from sqlalchemy import select
from sqlalchemy.exc import OperationalError


def init_db(_):
    """Create or update tables and security policies as the owner role, then the first institution."""
    import time
    from .core.config import get_settings
    from .core.permissions import ASSIGNABLE
    from .core.security import hash_password
    from .database.bootstrap import create_tenant
    from .database.models import Tenant
    from .database.session import init_schema, open_session
    from .vault.service import make_engine
    cfg = get_settings()
    for attempt in range(30):
        try:
            init_schema(make_engine(cfg.owner_database_url or cfg.db_url))
            break
        except OperationalError:
            if attempt == 29:
                raise
            time.sleep(2)
    with open_session(None) as s:
        exists = s.scalar(select(Tenant).where(Tenant.code == cfg.bootstrap_tenant.upper()))
    if exists is None and cfg.bootstrap_admin_email:
        create_tenant(cfg.bootstrap_tenant, cfg.bootstrap_tenant, cfg.bootstrap_admin_email, hash_password(cfg.bootstrap_admin_password),
                      ["ADMIN"] if cfg.sod else ASSIGNABLE)
        print(f"created institution {cfg.bootstrap_tenant} with administrator {cfg.bootstrap_admin_email}")
    print("database ready")


def add_tenant(a):
    from .core.security import hash_password
    from .database.bootstrap import create_tenant
    pw = sys.stdin.readline().strip() if a.password_stdin else getpass.getpass("Administrator password: ")
    create_tenant(a.code, a.name, a.email, hash_password(pw), ["ADMIN"])
    print(f"created {a.code}")


def verify_audit(_):
    from .audit.service import verify
    from .database.models import Tenant
    from .database.session import open_session
    with open_session(None) as s:
        tenants = s.execute(select(Tenant.id, Tenant.code)).all()
    ok = True
    for tid, code in tenants:
        with open_session(tid) as s:
            r = verify(s, tid)
        ok &= r["intact"]
        print(code, json.dumps(r))
    sys.exit(0 if ok else 1)


def purge(_):
    from .workers.jobs import purge as run
    print(json.dumps(run()))


if __name__ == "__main__":
    p = argparse.ArgumentParser(prog="privai")
    sub = p.add_subparsers(required=True)
    sub.add_parser("init-db").set_defaults(fn=init_db)
    t = sub.add_parser("add-tenant")
    for f in ("--code", "--name", "--email"):
        t.add_argument(f, required=True)
    t.add_argument("--password-stdin", action="store_true")
    t.set_defaults(fn=add_tenant)
    sub.add_parser("verify-audit").set_defaults(fn=verify_audit)
    sub.add_parser("purge").set_defaults(fn=purge)
    a = p.parse_args()
    a.fn(a)
