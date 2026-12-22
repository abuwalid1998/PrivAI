"""Contextual sensitivity classifier (character n-gram logistic regression).

The model is stored as JSON weights, not a pickle: loading it cannot run code.
It is used only if the registry marks that exact file (by SHA-256) APPROVED."""
from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from functools import lru_cache
from pathlib import Path

log = logging.getLogger("privai.ml")
REGISTRY = Path(__file__).resolve().parents[3] / "ml" / "registry"
if not REGISTRY.exists():  # container layout
    REGISTRY = Path("/app/ml/registry")
CLASSES = ["Public", "Internal", "Confidential", "Restricted"]


class ModelUnavailable(Exception):
    pass


def registry() -> list[dict]:
    return json.loads((REGISTRY / "registry.json").read_text())["models"]


@lru_cache(1)
def _model() -> dict:
    try:
        entry = next(m for m in registry() if m["name"] == "context-sensitivity" and m["status"] == "APPROVED")
        raw = (REGISTRY / entry["file"]).read_bytes()
        if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
            raise ModelUnavailable("model file does not match its approved checksum")
        return json.loads(raw)
    except ModelUnavailable:
        raise
    except Exception as exc:
        raise ModelUnavailable("no approved context-sensitivity model") from exc


def ngrams(text: str) -> list[str]:
    """Must match ml/training/train_sensitivity.py."""
    text = re.sub(r"\d", "0", text.lower())
    out = []
    for w in re.findall(r"\w+", text):
        w = f" {w} "
        for n in (3, 4):
            out += [w[i:i + n] for i in range(len(w) - n + 1)]
    return out


def predict(text: str) -> tuple[int, float]:
    """(level 0-3, probability)."""
    m = _model()
    counts: dict[int, float] = {}
    for g in ngrams(text[:20000]):
        j = m["vocab"].get(g)
        if j is not None:
            counts[j] = counts.get(j, 0) + 1
    vec = {j: (1 + math.log(c)) * m["idf"][j] for j, c in counts.items()}
    norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
    logits = [b + sum(w[j] * v / norm for j, v in vec.items()) for w, b in zip(m["coef"], m["intercept"])]
    top = max(logits)
    exp = [math.exp(x - top) for x in logits]
    probs = [x / sum(exp) for x in exp]
    k = max(range(len(probs)), key=probs.__getitem__)
    return k, round(probs[k], 3)


def available() -> bool:
    try:
        _model()
        return True
    except ModelUnavailable:
        return False
