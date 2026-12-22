"""Policy documents and their deterministic evaluation."""
from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..discovery.entities import ENTITIES, SECRETS, info
from ..discovery.fields import words

Action = Literal["RETAIN", "GENERALIZE", "MASK", "TOKENIZE", "REDACT", "BLOCK"]
STRICT = {"RETAIN": 0, "GENERALIZE": 1, "MASK": 2, "TOKENIZE": 3, "REDACT": 4, "BLOCK": 5}


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(max_length=40)
    name: str = Field("", max_length=120)
    field: str = Field("", max_length=120, description="Column name or pattern, e.g. 'balance' or '*_ref'")
    entity_type: str = Field("", max_length=60)
    action: Action
    mandatory: bool = False
    token_strategy: Literal["random", "session", "deterministic"] = "random"
    consistency: Literal["task", "department", "institution"] = "task"
    generalize_to: Literal["year", "month", "decade", "range"] = "month"
    reidentify_roles: list[str] = Field(default_factory=lambda: ["ANALYST"])
    # Empty means "applies to everyone / everything"
    departments: list[str] = []
    purposes: list[str] = []
    roles: list[str] = []
    providers: list[str] = []
    note: str = Field("", max_length=300)

    @field_validator("entity_type")
    @classmethod
    def known(cls, v: str) -> str:
        if v and v not in ENTITIES:
            raise ValueError(f"unknown data type '{v}'")
        return v

    @model_validator(mode="after")
    def sane(self):
        if not self.field and not self.entity_type:
            raise ValueError("a rule needs a field name or a data type")
        if self.entity_type in SECRETS and self.action not in ("BLOCK", "REDACT"):
            raise ValueError("passwords and keys can only be blocked or redacted")
        if self.token_strategy == "random" and self.consistency != "task":
            raise ValueError("random tokens are only consistent within one task; use deterministic tokens to match across tasks")
        return self


class Thresholds(BaseModel):
    model_config = ConfigDict(extra="forbid")
    allow: int = Field(20, ge=0, le=100)
    controls: int = Field(40, ge=0, le=100)
    review: int = Field(60, ge=0, le=100)
    block: int = Field(80, ge=0, le=100)

    @model_validator(mode="after")
    def ordered(self):
        if not self.allow <= self.controls <= self.review <= self.block:
            raise ValueError("thresholds must increase")
        return self


class PolicyDoc(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field("", max_length=1000)
    rules: list[Rule] = Field(default_factory=list, max_length=500)
    # What happens to detected data that no rule mentions, by sensitivity level 0-4
    default_actions: list[Action] = ["RETAIN", "RETAIN", "TOKENIZE", "TOKENIZE", "BLOCK"]
    purposes: list[str] = ["MONTHLY_REPORT", "DATA_ANALYSIS", "DOCUMENT_SUMMARY"]
    allowed_providers: list[str] = ["builtin", "ollama"]
    thresholds: Thresholds = Thresholds()
    retention_days: int = Field(30, ge=1, le=3650)
    token_days: int = Field(90, ge=1, le=3650)
    session_token_hours: int = Field(24, ge=1, le=720)
    bulk_detokenize_threshold: int | None = Field(None, ge=0)

    @model_validator(mode="after")
    def check(self):
        if len(self.default_actions) != 5:
            raise ValueError("default_actions needs one action for each of the 5 sensitivity levels")
        if self.default_actions[4] not in ("BLOCK", "REDACT"):
            raise ValueError("critical data can only be blocked or redacted by default")
        if len({r.id for r in self.rules}) != len(self.rules):
            raise ValueError("rule ids must be unique")
        return self


@dataclass
class Context:
    department: str
    roles: set[str]
    purpose: str
    provider: str


@dataclass
class Match:
    action: str
    rule: Rule | None
    reason: str


class Evaluator:
    def __init__(self, doc: PolicyDoc, ctx: Context) -> None:
        self.doc = doc
        self.rules = [r for r in doc.rules if self._applies(r, ctx)]
        self._memo: dict[tuple, Match] = {}

    @staticmethod
    def _applies(r: Rule, c: Context) -> bool:
        return ((not r.departments or c.department in r.departments) and (not r.purposes or c.purpose in r.purposes)
                and (not r.providers or c.provider in r.providers) and (not r.roles or bool(set(r.roles) & c.roles)))

    @staticmethod
    def _field_hit(rule: Rule, name: str | None) -> bool:
        return bool(rule.field) and name is not None and (
            fnmatch.fnmatch(name.lower(), rule.field.lower()) or words(name) == words(rule.field))

    def decide(self, field: str | None, entity: str | None, embedded: bool = False) -> Match:
        """Mandatory rules first, then the most specific, then the strictest.

        An embedded entity (an account number inside a 'notes' cell) is judged by
        its own type, plus any field rule that is stricter: keeping 'notes' does
        not keep what is written in it."""
        key = (field, entity, embedded)
        if key not in self._memo:
            self._memo[key] = self._decide(field, entity, embedded)
        return self._memo[key]

    def _decide(self, field, entity, embedded) -> Match:
        hits = []
        for r in self.rules:
            by_field, by_type = self._field_hit(r, field), bool(entity) and r.entity_type == entity
            if r.field and r.entity_type:
                ok, rank = by_field and by_type, 3
            elif r.field:
                ok, rank = by_field, 2
                if ok and embedded and r.action in ("RETAIN", "GENERALIZE"):
                    ok = False
            else:
                ok, rank = by_type, 1
            if ok:
                hits.append((r.mandatory, rank, STRICT[r.action], r))
        if hits:
            must = [h for h in hits if h[0]]
            best = max(must, key=lambda h: h[2])[3] if must else max(hits, key=lambda h: (h[1], h[2]))[3]
            action = best.action
            if entity in SECRETS and STRICT[action] < STRICT["REDACT"]:
                return Match("BLOCK", best, "Credentials can never be kept, whatever a field rule says")
            return Match(action, best, best.name or f"Rule {best.id}")
        if entity is None:
            return Match("RETAIN", None, "Not recognised as sensitive")
        level = info(entity).level
        return Match(self.doc.default_actions[level], None, f"Default for level {level} data")


def _r(i, name, action, **kw):
    return Rule(id=f"R{i:03d}", name=name, action=action, **kw)


def starter_policy() -> PolicyDoc:
    """The policy the specification illustrates, ready to adjust."""
    return PolicyDoc(
        description="Starting point for customer reporting. Identities become tokens, analytical values stay usable.",
        rules=[
            _r(1, "Tokenise account numbers", "TOKENIZE", entity_type="ACCOUNT_NUMBER", mandatory=True),
            _r(2, "Tokenise names", "TOKENIZE", entity_type="PERSON", mandatory=True),
            _r(3, "Block passwords", "BLOCK", entity_type="PASSWORD", mandatory=True),
            _r(4, "Block API keys and tokens", "BLOCK", entity_type="API_KEY", mandatory=True),
            _r(5, "Block private keys", "BLOCK", entity_type="PRIVATE_KEY", mandatory=True),
            _r(6, "Keep amounts for analysis", "RETAIN", entity_type="AMOUNT"),
            _r(7, "Keep country and city", "RETAIN", entity_type="LOCATION"),
            _r(8, "Remove national IDs", "REDACT", entity_type="NATIONAL_ID", mandatory=True, reidentify_roles=[]),
            _r(9, "Remove passport numbers", "REDACT", entity_type="PASSPORT", mandatory=True, reidentify_roles=[]),
            _r(10, "Shorten dates to the month", "GENERALIZE", entity_type="DATE", generalize_to="month"),
            _r(11, "Shorten dates of birth to the decade", "GENERALIZE", entity_type="DATE_OF_BIRTH", generalize_to="decade"),
            _r(12, "Remove biometric data", "REDACT", entity_type="BIOMETRIC", mandatory=True, reidentify_roles=[]),
            _r(13, "Tokenise IBANs", "TOKENIZE", entity_type="IBAN", mandatory=True),
            _r(14, "Tokenise payment cards", "TOKENIZE", entity_type="CREDIT_CARD", mandatory=True),
        ])
