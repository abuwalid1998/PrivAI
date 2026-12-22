"""Read-only SQL connector. Connection URLs live in secret files or environment
variables; PrivAI stores only the name of the secret."""
from __future__ import annotations

import os
import re
from pathlib import Path

from sqlalchemy import MetaData, Table, create_engine, inspect, select, text

from ..core.config import SECRETS_DIR, get_settings
from .parsers import ParseError, Parsed, _cell

REF = re.compile(r"[a-z0-9_]{1,60}")


def connection_url(ref: str) -> str:
    if not REF.fullmatch(ref):
        raise ParseError("The secret name may contain only lowercase letters, digits and underscores.")
    for folder in (Path(SECRETS_DIR), get_settings().data_dir / "secrets"):
        path = folder / f"privai_source_{ref}"
        if path.is_file():
            return path.read_text().strip()
    url = os.environ.get(f"PRIVAI_SOURCE_{ref.upper()}")
    if not url:
        raise ParseError(f"No secret named privai_source_{ref} is configured on the server.")
    return url


def read_table(ref: str, relation: str, limit: int) -> Parsed:
    schema, _, name = relation.rpartition(".")
    try:
        eng = create_engine(connection_url(ref), connect_args={})
        with eng.connect() as c:
            if eng.dialect.name == "postgresql":
                c.execute(text("SET TRANSACTION READ ONLY"))
            insp = inspect(c)
            if name not in insp.get_table_names(schema or None) + insp.get_view_names(schema or None):
                raise ParseError(f"There is no table or view called {relation}.")
            t = Table(name, MetaData(), schema=schema or None, autoload_with=c)
            rows = [{k: _cell(v) for k, v in r.items()} for r in c.execute(select(t).limit(limit + 1)).mappings()]
        eng.dispose()
    except ParseError:
        raise
    except Exception as exc:
        raise ParseError("The database could not be read. Check the connection secret and that the server is reachable.") from exc
    if not rows:
        raise ParseError("The table is empty.")
    if len(rows) > limit:
        raise ParseError(f"The table has more than {limit:,} rows. Point this source at a view that returns fewer.")
    return Parsed(rows, "table", "Database table")
