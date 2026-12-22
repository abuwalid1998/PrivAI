"""Applies policy decisions to data. The input is never modified."""
from __future__ import annotations

import copy
import re
import secrets
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from ..discovery.entities import info
from ..discovery.recognizers import Span
from ..discovery.scanner import Leaf, ScanResult, column, field_label
from ..policies.model import Evaluator, Match
from ..vault.service import ALPHABET


@dataclass
class Scopes:
    task: str
    department: str

    def resolve(self, consistency: str) -> str:
        return {"task": f"task:{self.task}", "department": f"dept:{self.department or '-'}", "institution": "institution"}[consistency]


@dataclass
class Edit:
    leaf: Leaf
    span: Span
    match: Match
    whole: bool = False          # replaces the entire value, not a part of it
    replacement: str | None = None

    @property
    def original(self) -> str:
        text = str(self.leaf.value)
        return (text if self.whole else text[self.span.start:self.span.end]).strip()


@dataclass
class Transformed:
    data: Any
    tokens: dict[str, list[str]] = field(default_factory=dict)      # token -> [entity type, scope, rule id]
    handled: set[tuple] = field(default_factory=set)                # leaves replaced whole
    blocks: list[dict] = field(default_factory=list)
    applied: list[dict] = field(default_factory=list)
    retained: list[tuple[str, str]] = field(default_factory=list)   # (entity, column) deliberately kept
    counts: Counter = field(default_factory=Counter)


class DryRunVault:
    """Same token shapes, nothing stored. For previews and simulations."""

    def tokenize(self, tenant: str, items: list[dict]) -> list[str]:
        made: dict[tuple, str] = {}
        return [made.setdefault((i["scope_id"], i["entity_type"], i["value"]),
                                f"{i['prefix']}_" + "".join(secrets.choice(ALPHABET) for _ in range(8))) for i in items]


def _set(root: Any, path: tuple, value: Any) -> Any:
    if not path:
        return value
    node = root
    for p in path[:-1]:
        node = node[p]
    node[path[-1]] = value
    return root


def generalize(value: Any, how: str, etype: str) -> str:
    text = str(value)
    if how == "range" or (how in ("month", "year", "decade") and isinstance(value, (int, float)) and etype not in ("DATE", "DATE_OF_BIRTH")):
        m = re.search(r"-?\d[\d,]*(?:\.\d+)?", text)
        if not m:
            return "[generalised]"
        n = float(m.group().replace(",", ""))
        step = 10 if etype == "AGE" else 10 ** max(0, len(str(int(abs(n)))) - 1)
        low = int(n // step * step)
        return f"{low}-{low + step - 1}"
    m = re.search(r"\b(?:18|19|20|21)\d{2}\b", text)
    if not m:
        return "[generalised]"
    year = m.group()
    if how == "decade":
        return f"{year[:3]}0s"
    if how == "year":
        return year
    iso = re.match(r"\s*(\d{4})[-/.](\d{1,2})", text)
    dmy = re.search(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", text)
    if iso:
        return f"{iso.group(1)}-{int(iso.group(2)):02d}"
    if dmy and int(dmy.group(1)) > 12:  # only unambiguous day-first dates keep the month
        return f"{dmy.group(3)}-{int(dmy.group(2)):02d}"
    return year


def _mask(value: str) -> str:
    keep = 4 if sum(c.isalnum() for c in value) > 8 else 0
    return "****" + (value[-keep:] if keep else "")


def transform(data: Any, scan: ScanResult, policy: Evaluator, vault, tenant: str, scopes: Scopes,
              skip: set[tuple] = frozenset()) -> Transformed:
    out = Transformed(copy.deepcopy(data))
    doc = policy.doc
    edits: list[Edit] = []
    for leaf in scan.leaves:
        if leaf.value is None or leaf.path in skip:
            continue
        entity = leaf.whole.entity_type if leaf.whole else None
        whole = policy.decide(leaf.field, entity)
        span = leaf.whole or Span("INSTITUTIONAL_TERM", 0, 0, 1, "field")
        inner = [Edit(leaf, s, policy.decide(leaf.field, s.entity_type, embedded=True)) for s in leaf.spans]
        if whole.action != "RETAIN" and str(leaf.value).strip() != "":
            edits.append(Edit(leaf, span, whole, True))
            edits += [e for e in inner if e.match.action == "BLOCK"]  # still block a secret inside
        else:
            if entity:
                out.retained.append((entity, column(leaf.path)))
            for e in inner:
                (edits.append(e) if e.match.action != "RETAIN" else out.retained.append((e.span.entity_type, column(leaf.path))))

    whole_ids = {id(e.leaf) for e in edits if e.whole}
    edits += _sweep(scan, edits, whole_ids, skip)
    if any(e.match.action == "BLOCK" for e in edits):
        vault = DryRunVault()  # nothing will be released, so nothing is stored

    # Tokens are requested in one batch so equal values share a token
    wanted, items = [], []
    now = datetime.now(timezone.utc)
    for e in edits:
        if e.match.action != "TOKENIZE":
            continue
        r = e.match.rule
        strategy = r.token_strategy if r else "random"
        ttl = timedelta(hours=doc.session_token_hours) if strategy == "session" else timedelta(days=doc.token_days)
        wanted.append(e)
        items.append({"value": e.original, "entity_type": e.span.entity_type, "prefix": info(e.span.entity_type).prefix,
                      "strategy": strategy, "scope_id": scopes.resolve(r.consistency if r else "task"),
                      "expires_at": (now + ttl).isoformat()})
    for e, item, token in zip(wanted, items, vault.tokenize(tenant, items)):
        e.replacement = token
        out.tokens[token] = [item["entity_type"], item["scope_id"], e.match.rule.id if e.match.rule else ""]

    rows: dict[tuple, dict] = {}
    by_leaf: dict[int, list[Edit]] = defaultdict(list)
    for e in edits:
        by_leaf[id(e.leaf)].append(e)
        out.counts[e.match.action] += 1
        etype = e.span.entity_type
        row = rows.setdefault((column(e.leaf.path), etype, e.match.action), {
            "location": column(e.leaf.path), "field": field_label(e.leaf), "entity_type": etype, "label": info(etype).label,
            "action": e.match.action, "rule_id": e.match.rule.id if e.match.rule else None, "reason": e.match.reason,
            "mandatory": bool(e.match.rule and e.match.rule.mandatory), "count": 0})
        row["count"] += 1
    out.applied = sorted(rows.values(), key=lambda r: r["location"])
    out.blocks = [r for r in out.applied if r["action"] == "BLOCK"]

    for group in by_leaf.values():
        leaf = group[0].leaf
        if id(leaf) in whole_ids:
            e = next(e for e in group if e.whole)
            out.data = _set(out.data, leaf.path, _replacement(e, leaf.value))
            out.handled.add(leaf.path)
            continue
        text = str(leaf.value)
        for e in sorted(group, key=lambda e: -e.span.start):
            text = text[:e.span.start] + _replacement(e, text[e.span.start:e.span.end]) + text[e.span.end:]
        out.data = _set(out.data, leaf.path, text)
    return out


def _replacement(e: Edit, value: Any) -> str:
    a = e.match.action
    if a == "TOKENIZE":
        return e.replacement
    if a == "GENERALIZE":
        return generalize(value, e.match.rule.generalize_to if e.match.rule else "month", e.span.entity_type)
    if a == "MASK":
        return _mask(str(value))
    return f"[{info(e.span.entity_type).prefix} REMOVED]"


def _sweep(scan: ScanResult, edits: list[Edit], whole_ids: set[int], skip) -> list[Edit]:
    """A name protected in one column may also be mentioned in a comment the
    model missed. Replace every other mention of a protected value."""
    values: dict[str, Edit] = {}
    for e in edits:
        if e.match.action in ("TOKENIZE", "REDACT", "MASK") and not isinstance(e.leaf.value, list):
            v = e.original
            if len(v) >= 5 and info(e.span.entity_type).role in ("direct", "secret"):
                values.setdefault(v.casefold(), e)
    texts = [l for l in scan.leaves if isinstance(l.value, str) and id(l) not in whole_ids and l.path not in skip and len(l.value) >= 5]
    if not values or not texts:
        return []
    # Bounded alternation, longest first, so 'Ahmad Khalil Nasser' beats 'Ahmad Khalil'
    keys = sorted(values, key=len, reverse=True)
    regexes = [re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, keys[i:i + 500])) + r")(?!\w)", re.I) for i in range(0, len(keys), 500)]
    taken: dict[int, list[Span]] = defaultdict(list)
    for e in edits:
        taken[id(e.leaf)].append(e.span)
    extra = []
    for leaf in texts:
        for rx in regexes:
            for m in rx.finditer(leaf.value):
                if all(m.end() <= s.start or m.start() >= s.end for s in taken[id(leaf)]):
                    src = values.get(m.group().casefold())
                    if src is None:
                        continue
                    span = Span(src.span.entity_type, m.start(), m.end(), .99, "sweep")
                    leaf.spans = [s for s in leaf.spans if s.end <= span.start or s.start >= span.end] + [span]
                    taken[id(leaf)].append(span)
                    extra.append(Edit(leaf, span, src.match))
    return extra
