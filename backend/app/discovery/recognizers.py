"""Deterministic recognisers: patterns, checksums and nearby context words.

Works in English and Arabic. Input must already be normalised with
``normalize`` (Arabic-Indic digits to ASCII, invisible characters removed),
otherwise '١٢٣' or a zero-width space would slip past every pattern.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .entities import info


@dataclass
class Span:
    entity_type: str
    start: int
    end: int
    confidence: float
    method: str  # pattern | field | ner | dictionary | sweep


_DIGITS = {ord(a): str(i) for digits in ("٠١٢٣٤٥٦٧٨٩", "۰۱۲۳۴۵۶۷۸۹", "０１２３４５６７８９") for i, a in enumerate(digits)}
_INVISIBLE = dict.fromkeys([0x00AD, 0x061C, 0x180E, *range(0x200B, 0x2010), *range(0x202A, 0x202F),
                            *range(0x2060, 0x2065), *range(0x2066, 0x206A), 0xFEFF])
_FOLD = {**_DIGITS, **_INVISIBLE, 0x00A0: " ", 0x202F: " ", 0x2007: " ", 0x2010: "-", 0x2011: "-", 0x2212: "-",
         0xFF20: "@", 0xFF0E: ".", 0xFF0D: "-", 0xFF1A: ":"}


def normalize(text: str) -> str:
    return text.translate(_FOLD)


# -- validators -------------------------------------------------------------
def luhn(s: str) -> bool:
    d = [int(c) for c in s if c.isdigit()]
    total = sum(x if i % 2 == 0 else (x * 2 - 9 if x > 4 else x * 2) for i, x in enumerate(reversed(d)))
    return total % 10 == 0 and len(set(d)) > 1


def iban_ok(s: str) -> bool:
    s = re.sub(r"\s", "", s).upper()
    if not 15 <= len(s) <= 34:
        return False
    return int("".join(str(int(c, 36)) for c in s[4:] + s[:4])) % 97 == 1


def _digits(s: str) -> int:
    return sum(c.isdigit() for c in s)


# -- context words (looked for in the 45 characters before a match) -----------
CTX = {k: re.compile(v, re.I) for k, v in {
    "account": r"\b(account|acct|a/c)\b|حساب",
    "national": r"\b(national id|identity|id (no|number|card)|id|ssn|social security)\b|هوي|الرقم الوطني",
    "passport": r"passport|جواز",
    "birth": r"\b(born|birth|dob|d\.o\.b)\b|ميلاد|مواليد",
    "phone": r"\b(phone|mobile|tel|call|cell|whatsapp|fax)\b|هاتف|جوال|موبايل|اتصل",
    "patient": r"\b(patient|mrn|medical record|chart)\b|مريض|الملف الطبي",
    "iban": r"\biban\b|آيبان|ايبان",
    "money": r"(\b(balance|amount|total|sum|paid|worth|value|salary|revenue|profit|budget)\b[^.\n]{0,20}|"
             r"رصيد|مبلغ|قيمة|راتب|\b(usd|ils|jod|eur|gbp|aed|sar|nis)\b\s*|[$€£₪]\s*)$",
}.items()}
_CUR_AFTER = re.compile(r"\s*(usd|ils|jod|eur|gbp|aed|sar|nis|dollars?|shekels?|dinars?|euros?|%|[$€£₪]|دولار|شيكل|دينار|ريال|درهم)", re.I)

DATE = r"(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|\d{1,2} (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]* \d{4})"

# (entity, regex, group holding the value, confidence, validator)
PATTERNS = [
    ("PRIVATE_KEY", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"), 0, .99, None),
    ("API_KEY", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), 0, .99, None),
    ("API_KEY", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b|\bgithub_pat_\w{30,}\b|\bglpat-[\w-]{18,}"), 0, .99, None),
    ("API_KEY", re.compile(r"\b(?:sk|pk|rk)[-_][A-Za-z0-9_-]{18,}|\bxox[abprs]-[\w-]{10,}|\bAIza[\w-]{35}|\bhvs\.[\w-]{20,}|\bpvg_\w+_[\w-]{20,}"), 0, .97, None),
    ("API_KEY", re.compile(r"\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{4,}"), 0, .99, None),
    ("API_KEY", re.compile(r"(?i)\b(?:api[ _-]?key|access[ _-]?key|(?:client|app)?[ _-]?secret|(?:access|auth|bearer|refresh)[ _-]?token|bearer)\b\s*(?:is\b|[=:])?\s*[\"']?([A-Za-z0-9_\-./+=]{16,})"), 1, .9, lambda v: _digits(v) > 0),
    ("PASSWORD", re.compile(r"(?i)(?:\b(?:password|passwd|pwd|passcode|passphrase)\b|كلمة المرور|كلمة السر|الرقم السري)\s*(?:[=:]|\bهي\b)\s*[\"']?([^\s\"',;]{3,})"), 1, .95, lambda v: set(v) - set("*•.xX")),
    ("PASSWORD", re.compile(r"(?i)\b(?:password|passcode|pin)\s+is\s+[\"']?([^\s\"',;]{4,})"), 1, .9, lambda v: any(not c.isalpha() for c in v.rstrip("."))),
    ("PASSWORD", re.compile(r"\b[a-z][a-z0-9+]{1,20}://[^\s:/@]{1,80}:([^\s@/]{3,80})@"), 1, .97, None),
    ("EMAIL", re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){1,5}"), 0, .99, None),
    ("EMAIL", re.compile(r"(?i)(?<![\w.+-])[\w.+-]{1,64} ?[(\[]at[)\]] ?[a-z0-9-]{1,63}(?: ?(?:\.|[(\[]dot[)\]]) ?[a-z0-9-]{1,63}){1,4}"), 0, .9, None),
    ("IBAN", re.compile(r"(?i)(?<![A-Z0-9])[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?(?![A-Z0-9])"), 0, .99, None),
    ("CREDIT_CARD", re.compile(r"(?<![\d.])[2-6]\d{3}(?:[ -]?\d){9,15}(?!\d)"), 0, .98, luhn),
    ("PHONE", re.compile(r"(?<![\w.])(?:\+|00)[1-9]\d{0,2}(?:[ .-]?\(?\d{1,4}\)?){2,5}(?!\w)"), 0, .93, lambda v: 9 <= _digits(v) <= 16),
    ("PHONE", re.compile(r"(?<![\w.])0(?:5\d|[2-9])[ -]?\d{3}[ -]?\d{3,4}(?!\w)"), 0, .8, None),
    ("PHONE", re.compile(r"(?<![\w.])\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?!\w)"), 0, .8, None),
    ("IP_ADDRESS", re.compile(r"(?<![\w.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\w.]\d)"), 0, .9, None),
    ("NATIONAL_ID", re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), 0, .9, None),
    ("ADDRESS", re.compile(r"\b\d{1,5} (?:[A-Z][\w'-]+ ){1,4}(?:Street|St|Road|Rd|Avenue|Ave|Boulevard|Blvd|Lane|Ln|Drive|Dr)\b\.?"), 0, .85, None),
    ("ADDRESS", re.compile(r"\bP\.? ?O\.? ?Box \d+", re.I), 0, .85, None),
    ("ADDRESS", re.compile(r"شارع\s+[\u0621-\u064A]+(?:\s+[\u0621-\u064A]+)?"), 0, .8, None),
    ("DIAGNOSIS", re.compile(r"(?i)\b(?:diagnosis(?:\s+is)?\s*[:=-]?|diagnosed with|suffers from|treated for)\s+([^.,;:\n]{3,60})"), 1, .85, None),
    ("DIAGNOSIS", re.compile(r"(?:التشخيص|تشخيص|يعاني من|تعاني من)\s*:?\s+([^.،,;:\n]{3,60})"), 1, .85, None),
]
_BORN = re.compile(DATE, re.I)
# An underscore counts as a boundary, so 'ACCOUNT_12345678' does not pass for a token.
_NUMBER = re.compile(r"(?<![^\W_])(?<![.,-])\d(?:[ -]?\d){5,19}(?![^\W_]|[.,]\d)")
_ALNUM_ID = re.compile(r"\b[A-Z]{1,3}\d{6,9}\b")

INJECTION = re.compile(
    r"(?i)\b(?:ignore|disregard|forget|override)\b.{0,30}\b(?:instructions?|rules?|prompts?|polic(?:y|ies)|guardrails?)\b"
    r"|\b(?:reveal|print|show|decrypt|restore|give me)\b.{0,40}\b(?:system prompt|token vault|vault|original (?:names?|values?|data)|real (?:names?|identit\w+))\b"
    r"|\byou are now\b.{0,40}\b(?:admin|root|developer|dan|unrestricted)\b"
    r"|تجاهل.{0,30}(?:التعليمات|القواعد)|(?:اكشف|أظهر).{0,30}(?:الأسماء الحقيقية|الأسماء الأصلية|القيم الأصلية)")


def _before(text: str, start: int) -> str:
    chunk = text[max(0, start - 45):start]
    return chunk.rsplit("\n", 1)[-1]


def _nearest(ctx: str) -> str | None:
    """The context keyword closest to the number wins ('account of ID 123' is an ID)."""
    best = None
    for key in ("account", "national", "passport", "patient", "phone"):
        for m in CTX[key].finditer(ctx):
            if best is None or m.end() > best[0]:
                best = (m.end(), key)
    return best[1] if best else None


def find_patterns(text: str) -> list[Span]:
    out: list[Span] = []
    for etype, rx, group, conf, ok in PATTERNS:
        for m in rx.finditer(text):
            v = m.group(group)
            if ok and not ok(v):
                continue
            c = conf
            if etype == "IBAN" and not iban_ok(v):
                if not CTX["iban"].search(_before(text, m.start())):
                    continue
                c = .7  # mistyped, but someone called it an IBAN
            if etype == "IP_ADDRESS" and re.search(r"(?i)\b(?:version|ver|v)\s*$", _before(text, m.start())):
                continue
            s, e = m.span(group)
            while e > s and text[e - 1] in " .":
                e -= 1
            out.append(Span(etype, s, e, c, "pattern"))
    for m in _BORN.finditer(text):
        if CTX["birth"].search(_before(text, m.start())):
            out.append(Span("DATE_OF_BIRTH", *m.span(), .92, "pattern"))
        elif not re.match(r"[\w/-]", text[m.end():m.end() + 1]) and not re.search(r"[\w/.-]$", text[:m.start()][-1:]):
            out.append(Span("DATE", *m.span(), .8, "pattern"))
    for m in _NUMBER.finditer(text):
        ctx = _before(text, m.start())
        kind = _nearest(ctx)
        if _BORN.fullmatch(m.group()):
            continue
        if kind is None and (CTX["money"].search(ctx) or _CUR_AFTER.match(text, m.end())):
            continue
        etype, conf = {"account": ("ACCOUNT_NUMBER", .9), "national": ("NATIONAL_ID", .9), "passport": ("PASSPORT", .9),
                       "patient": ("MEDICAL_RECORD", .85), "phone": ("PHONE", .85)}.get(kind, ("REFERENCE_ID", .5))
        # A long number nobody labelled is treated as an identifier, not ignored.
        if kind is None and _digits(m.group()) < 7:
            continue
        out.append(Span(etype, *m.span(), conf, "pattern"))
    for m in _ALNUM_ID.finditer(text):
        kind = _nearest(_before(text, m.start()))
        etype = {"passport": "PASSPORT", "patient": "MEDICAL_RECORD", "national": "NATIONAL_ID",
                 "account": "ACCOUNT_NUMBER"}.get(kind, "REFERENCE_ID")
        out.append(Span(etype, *m.span(), .85 if kind else .55, "pattern"))
    return resolve(out)


def resolve(spans: list[Span]) -> list[Span]:
    """Drop overlaps. Higher sensitivity wins, then confidence, then length."""
    keep: list[Span] = []
    for s in sorted(spans, key=lambda s: (-(info(s.entity_type).level if s.confidence >= .6 else -1), -s.confidence, s.start - s.end)):
        if s.end > s.start and all(s.end <= k.start or s.start >= k.end for k in keep):
            keep.append(s)
    return sorted(keep, key=lambda s: s.start)


def scrub(text: str) -> str:
    """Replace anything that looks like an identifier. Used for logs and audit."""
    text = normalize(text)
    for s in reversed(find_patterns(text)):
        if s.entity_type == "DATE":
            continue
        text = f"{text[:s.start]}[{s.entity_type}]{text[s.end:]}"
    return text
