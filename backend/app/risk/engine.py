"""Residual-risk scoring: seven weighted dimensions, each 0-100, each explained."""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from ..discovery.entities import info
from ..discovery.scanner import ScanResult, column

WEIGHTS = {"direct_identifiers": .25, "linkability": .20, "category_sensitivity": .15, "volume": .10,
           "context": .10, "destination": .10, "environment": .10}
LABELS = {"direct_identifiers": "Direct identifiers", "linkability": "Linkability", "category_sensitivity": "Data category",
          "volume": "Volume and detail", "context": "Context and purpose", "destination": "AI destination", "environment": "Access and environment"}


@dataclass
class Exposure:
    """What a reader of the data could see."""
    entities: Counter = field(default_factory=Counter)   # entity -> readable occurrences
    tokens: int = 0
    records: int = 1
    fields: int = 1
    unique_share: float = 0.0     # rows singled out by their quasi-identifiers
    quasi_fields: list[str] = field(default_factory=list)
    text_level: int = 0
    text_confidence: float = 0.0


@dataclass
class Environment:
    external: bool = False
    provider_trust: int = 15      # 0 in-process, 15 internal model, 90 external
    purpose_registered: bool = True
    control_gaps: list[tuple[str, int]] = field(default_factory=list)
    anomaly: str = ""


def tables(data: Any) -> list[list[dict]]:
    """Every list of records in the data, wherever it is nested."""
    if isinstance(data, list):
        if data and all(isinstance(r, dict) for r in data):
            return [data] + [t for r in data for v in r.values() if isinstance(v, (list, dict)) for t in tables(v)]
        return [t for v in data for t in tables(v)]
    if isinstance(data, dict):
        inner = [t for v in data.values() for t in tables(v)]
        flat = {k: v for k, v in data.items() if not isinstance(v, (dict, list))}
        return inner + ([[flat]] if flat else [])
    return []


def linkability(found: list[list[dict]], quasi_columns: set[str]) -> float:
    """Largest share of rows, in any table, whose combination of quasi-identifiers
    is unique (k = 1). Small tables score high by nature: in a table of three
    people a city can single someone out."""
    names, worst = sorted({c.split(".")[-1] for c in quasi_columns}), 0.0
    for rows in found:
        cols = [c for c in names if any(c in r for r in rows)]
        if cols:
            combos = Counter(tuple(str(r.get(c, "")) for c in cols) for r in rows)
            worst = max(worst, sum(1 for n in combos.values() if n == 1) / len(rows))
    return worst


def exposure(data: Any, scan: ScanResult, tokens: int = 0, text_level: int = 0, text_confidence: float = 0.0,
             generalized: set[str] = frozenset()) -> Exposure:
    ents: Counter = Counter()
    quasi: set[str] = set(generalized)  # a birth decade still narrows things down
    for leaf, s in scan.entities():
        ents[s.entity_type] += 1
        if info(s.entity_type).role == "quasi" and leaf.whole is s:
            quasi.add(column(leaf.path))
    found = tables(data)
    records = max((len(t) for t in found), default=1)
    cols = {column(leaf.path) for leaf in scan.leaves}
    return Exposure(ents, tokens, records, max(len(cols), 1), linkability(found, quasi), sorted(quasi), text_level, text_confidence)


def score(x: Exposure, env: Environment) -> tuple[float, list[dict]]:
    dims: dict[str, tuple[float, str]] = {}
    direct = {e: n for e, n in x.entities.items() if info(e).role in ("direct", "secret")}
    if direct:
        worst = max(info(e).level for e in direct)
        v = min(100, 55 + 10 * worst + 8 * (len(direct) - 1))
        dims["direct_identifiers"] = v, "Readable: " + ", ".join(sorted(info(e).label.lower() for e in direct))
    elif x.tokens:
        dims["direct_identifiers"] = 8, f"No readable identifiers. {x.tokens} token{'s' if x.tokens != 1 else ''} can be resolved only through the vault"
    else:
        dims["direct_identifiers"] = 0, "No direct identifiers"

    if direct:
        dims["linkability"] = 95, "Records are linked to people directly"
    elif x.quasi_fields:
        v = 100 * x.unique_share * min(1, .25 + .25 * len(x.quasi_fields))
        names = ", ".join(c.split(".")[-1] for c in x.quasi_fields)
        dims["linkability"] = v, f"{x.unique_share:.0%} of rows are unique on {names}"
    else:
        dims["linkability"] = 0, "No combination of fields that singles someone out was found"

    if x.entities:
        top = max(x.entities, key=lambda e: info(e).level)
        level = max(info(top).level, x.text_level if x.text_confidence >= .6 else 0)
        dims["category_sensitivity"] = level * 25, f"Most sensitive readable data: {info(top).label.lower()}"
    else:
        level = x.text_level if x.text_confidence >= .6 else 0
        dims["category_sensitivity"] = level * 25, "Judged from the wording of the text" if level else "Nothing sensitive is readable"

    v = min(100, 20 * math.log10(x.records) + 2 * min(x.fields, 20))
    dims["volume"] = v, f"{x.records:,} record{'s' if x.records != 1 else ''}, {x.fields} field{'s' if x.fields != 1 else ''}"

    base = 10 if env.purpose_registered else 80
    lift = 20 * x.text_level * x.text_confidence
    dims["context"] = min(100, base + lift), ("Registered purpose" if env.purpose_registered else "Purpose is not registered in the policy") + (
        f"; text reads as {['public', 'internal', 'confidential', 'restricted'][min(x.text_level, 3)]}" if x.text_confidence else "")

    dims["destination"] = env.provider_trust, "Leaves the institution" if env.external else (
        "Processed inside PrivAI, no AI model" if env.provider_trust == 0 else "Internal model")

    gaps = sum(n for _, n in env.control_gaps)
    if env.anomaly:
        dims["environment"] = max(85, min(100, gaps)), f"Unusual activity: {env.anomaly}"
    else:
        dims["environment"] = min(100, 5 + gaps), "; ".join(t for t, _ in env.control_gaps) or "Enterprise controls in place"

    total = sum(WEIGHTS[k] * v for k, (v, _) in dims.items())
    rows = [{"dimension": k, "label": LABELS[k], "weight": int(WEIGHTS[k] * 100), "score": round(dims[k][0], 1), "why": dims[k][1]} for k in WEIGHTS]
    return round(total, 1), rows


def reduction(before: float, after: float) -> float | None:
    return None if before == 0 else round((before - after) / before * 100, 1)


def matrix(residual: float, t, external: bool) -> tuple[str, str]:
    """(decision, status) from the specification's decision matrix."""
    if residual < t.allow:
        return "ALLOW", "APPROVED"
    if residual < t.controls:
        return "ALLOW_WITH_CONTROLS", "APPROVED"
    if residual < t.review:
        return "REVIEW", "REVIEW"
    if residual < t.block:
        return ("BLOCK", "BLOCKED") if external else ("REVIEW", "REVIEW")
    return "CRITICAL_BLOCK", "BLOCKED"
