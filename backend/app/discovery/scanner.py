"""Walks any JSON-like value (table rows, nested objects or plain text) and
returns located findings. Holds original values only in memory."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterator

from . import fields, ner
from .entities import info
from .names import find_names
from .recognizers import INJECTION, Span, find_patterns, normalize, resolve

Path = tuple  # e.g. (3, "customer_name")
TOKEN = re.compile(r"\b[A-Z][A-Z_]{1,30}_[0-9A-HJKMNP-TV-Z]{8,16}\b")
MAX_NER_TEXTS = 5000
# What a transformation leaves behind; scanning it again would only find itself.
PLACEHOLDER = re.compile(r"\[[A-Z]+ REMOVED\]|\[generalised\]|\*{4}\w{0,4}(?!\w)")
# The pipeline scans data and instructions together so they share tokens.
ROOTS = {"§data": "", "§instructions": "your instructions"}


@dataclass
class Leaf:
    path: Path
    field: str | None
    value: Any
    whole: Span | None = None        # the entire value is this entity
    spans: list[Span] = field(default_factory=list)  # entities inside the text


@dataclass
class ScanResult:
    leaves: list[Leaf]
    ml_ok: bool = True
    ml_note: str = ""
    injection: list[str] = field(default_factory=list)  # paths

    def entities(self) -> Iterator[tuple[Leaf, Span]]:
        for leaf in self.leaves:
            if leaf.whole:
                yield leaf, leaf.whole
            for s in leaf.spans:
                yield leaf, s


def clean(value: Any) -> Any:
    """Normalise every string (keys too) so later stages see what we scanned."""
    if isinstance(value, str):
        return normalize(value)
    if isinstance(value, dict):
        return {normalize(str(k)): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    return value


def lift_keys(value: Any) -> Any:
    """{"Ahmad Khalil": 4500} hides a name in a key. Turn such objects into
    [{"key": ..., "value": ...}] so the name is scanned like any other value."""
    keys: set[str] = set()

    def collect(v):
        if isinstance(v, dict):
            keys.update(v)
            for x in v.values():
                collect(x)
        elif isinstance(v, list):
            for x in v:
                collect(x)
    collect(value)
    unknown = [k for k in keys if not fields.classify(k) and not fields.benign(k)]
    risky = {k for k in unknown if find_patterns(k) or find_names(k, True)}
    rest = [k for k in unknown if k not in risky and " " in k.strip()]
    try:
        for k, spans in zip(rest, ner.find_many(rest)):
            if any(s.entity_type == "PERSON" and s.end - s.start >= len(k.strip()) for s in spans):
                risky.add(k)
    except ner.NERUnavailable:
        pass  # scan() reports the outage and the pipeline blocks

    def lift(v):
        if isinstance(v, dict):
            if risky & v.keys():
                return [{"key": k, "value": lift(x)} for k, x in v.items()]
            return {k: lift(x) for k, x in v.items()}
        return [lift(x) for x in v] if isinstance(v, list) else v
    return lift(value) if risky else value


def walk(value: Any, path: Path = (), name: str | None = None) -> Iterator[Leaf]:
    if isinstance(value, dict):
        for k, v in value.items():
            yield from walk(v, (*path, k), None if k in ROOTS else k)
    elif isinstance(value, list):
        if len(value) >= 32 and all(isinstance(v, float) for v in value):
            yield Leaf(path, name, value)  # a vector is one thing
        else:
            for i, v in enumerate(value):
                yield from walk(v, (*path, i), name)
    else:
        yield Leaf(path, name, value)


def column(path: Path) -> str:
    """Path with row numbers removed: the unit people think in."""
    if path and path[0] in ROOTS:
        if path[0] == "§instructions":
            return ROOTS[path[0]]
        path = path[1:]
    return ".".join("*" if isinstance(p, int) else str(p) for p in path) or "text"


def field_label(leaf: Leaf) -> str:
    return leaf.field if leaf.field is not None else "text"


def scan(data: Any, dictionary: list[dict] | None = None, skip: set[Path] | None = None,
         known_tokens: set[str] | None = None) -> ScanResult:
    """``skip``: leaves already transformed. ``known_tokens``: tokens we issued;
    anything else shaped like a token is still scanned, so the format cannot be
    used to smuggle an identifier through."""
    skip, known = skip or set(), known_tokens or set()
    terms = [t for t in dictionary or [] if t["match"] == "value"]
    field_terms = {fields.words(t["term"]): t["entity_type"] for t in dictionary or [] if t["match"] == "field"}
    leaves = list(walk(data))
    result = ScanResult(leaves)
    cache: dict[str, list[Span]] = {}
    need_ner: dict[str, list[Leaf]] = defaultdict(list)

    for leaf in leaves:
        if leaf.path in skip or leaf.value is None or isinstance(leaf.value, bool):
            continue
        if isinstance(leaf.value, list):
            leaf.whole = Span("BIOMETRIC", 0, 0, .9, "field")
            continue
        sem = None
        if leaf.field is not None:
            sem = field_terms.get(fields.words(leaf.field)) or fields.classify(leaf.field)
        etype = fields.plausible(sem, leaf.value) if sem else None
        text = leaf.value if isinstance(leaf.value, str) else None
        if text is None:  # numbers
            if etype:
                leaf.whole = Span(etype, 0, 0, .95, "field")
            elif isinstance(leaf.value, int) and abs(leaf.value) >= 10 ** 6 and not (leaf.field and fields.benign(leaf.field)):
                leaf.whole = Span("REFERENCE_ID", 0, 0, .5, "pattern")
            continue
        body = text
        for m in TOKEN.finditer(text):
            if m.group() in known:
                body = body[:m.start()] + "\x00" * len(m.group()) + body[m.end():]
        if known:
            body = PLACEHOLDER.sub(lambda m: "\x00" * len(m.group()), body)
        if not body.strip("\x00 \n\t"):
            continue
        if INJECTION.search(body):
            result.injection.append(column(leaf.path))
        if body not in cache:
            found = find_patterns(body)
            low = body.casefold()
            for t in terms:
                needle, at = normalize(t["term"]).casefold(), 0
                while needle and len(low) == len(body) and (at := low.find(needle, at)) >= 0:
                    found.append(Span(t["entity_type"], at, at + len(needle), .95, "dictionary"))
                    at += len(needle)
            cache[body] = resolve(found)
        spans = [Span(**vars(s)) for s in cache[body]]
        if etype:
            leaf.whole = Span(etype, 0, len(text), .95, "field")
            # A secret inside a field with an innocent name is still a secret.
            leaf.spans = [s for s in spans if info(s.entity_type).level > info(etype).level]
            # Location/date/amount headers should not hide a name or number put in them.
            if info(etype).level < 2 and any(info(s.entity_type).level >= 2 and s.confidence >= .8 for s in spans):
                leaf.whole = None
                leaf.spans = spans
            continue
        full = next((s for s in spans if s.start == 0 and s.end >= len(text.rstrip())), None)
        if full:
            leaf.whole = full
            continue
        leaf.spans = spans
        if any(c.isalpha() for c in body):
            need_ner[body].append(leaf)

    _names(result, need_ner)
    _columns(leaves, skip)
    return result


def _names(result: ScanResult, need: dict[str, list[Leaf]]) -> None:
    texts = list(need)
    if not texts:
        return
    if len(texts) > MAX_NER_TEXTS:
        result.ml_ok, result.ml_note = False, f"more than {MAX_NER_TEXTS} distinct free-text values to analyse"
        texts = texts[:MAX_NER_TEXTS]
    try:
        model = ner.find_many(texts)
    except ner.NERUnavailable as exc:
        result.ml_ok, result.ml_note = False, str(exc)
        model = [[] for _ in texts]
    for text, spans in zip(texts, model):
        extra = find_names(text, whole_value=len(text) < 60) + spans
        for leaf in need[text]:
            merged = resolve(leaf.spans + [Span(**vars(s)) for s in extra if "\x00" not in text[s.start:s.end]])
            full = next((s for s in merged if s.start == 0 and s.end >= len(text.rstrip())), None)
            if full and leaf.field is not None:
                leaf.whole, leaf.spans = full, []
            else:
                leaf.spans = merged


def _columns(leaves: list[Leaf], skip: set[Path]) -> None:
    """If most of an unlabelled column is one kind of identifier, treat all of it so."""
    groups: dict[str, list[Leaf]] = defaultdict(list)
    for leaf in leaves:
        if any(isinstance(x, int) for x in leaf.path) and isinstance(leaf.value, (str, int)) and not isinstance(leaf.value, bool) and leaf.path not in skip:
            groups[column(leaf.path)].append(leaf)
    for group in groups.values():
        if len(group) < 5:
            continue
        kinds = defaultdict(int)
        for leaf in group:
            if leaf.whole and leaf.whole.method != "field" and info(leaf.whole.entity_type).level >= 2:
                kinds[leaf.whole.entity_type] += 1
        if kinds:
            kind, n = max(kinds.items(), key=lambda kv: kv[1])
            if n >= .5 * len(group):
                for leaf in group:
                    if leaf.whole is None and str(leaf.value).strip():
                        leaf.whole = Span(kind, 0, len(str(leaf.value)), .7, "column")


def mask(value: Any, etype: str) -> str:
    """A preview that helps someone recognise a value without revealing it."""
    text = str(value)
    if info(etype).role == "secret" or etype == "BIOMETRIC":
        return "••••••"
    if etype in {"ACCOUNT_NUMBER", "IBAN", "CREDIT_CARD", "PHONE", "NATIONAL_ID", "PASSPORT", "MEDICAL_RECORD", "REFERENCE_ID"}:
        return "••••" + text[-2:] if len(text) > 5 else "••••"
    if etype == "EMAIL":
        user, _, host = text.partition("@")
        return f"{user[:1]}•••@{host[:1]}•••"
    if info(etype).level <= 1 or etype == "AMOUNT":
        return text[:40]
    return " ".join(w[0] + "•••" for w in text.split()[:4] if w)


def summarize(result: ScanResult) -> list[dict]:
    """One row per (column, entity type), safe to show and store."""
    rows: dict[tuple, dict] = {}
    for leaf, s in result.entities():
        e = info(s.entity_type)
        key = (column(leaf.path), s.entity_type)
        value = leaf.value if leaf.whole is s else str(leaf.value)[s.start:s.end]
        r = rows.setdefault(key, {
            "location": key[0], "field": field_label(leaf), "entity_type": s.entity_type, "label": e.label,
            "category": e.category, "level": e.level, "count": 0, "confidence": 1.0, "methods": set(), "examples": [],
            "first_position": {"path": [str(p) for p in leaf.path], "start": s.start, "end": s.end}})
        r["count"] += 1
        r["confidence"] = min(r["confidence"], s.confidence)
        r["methods"].add(s.method)
        m = mask(value, s.entity_type)
        if len(r["examples"]) < 2 and m not in r["examples"]:
            r["examples"].append(m)
    for r in rows.values():
        r["methods"] = sorted(r["methods"])
    return sorted(rows.values(), key=lambda r: (-r["level"], r["location"]))
