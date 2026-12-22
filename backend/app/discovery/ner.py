"""Statistical NER: Microsoft Presidio on a local spaCy model.

If the model cannot run, ``NERUnavailable`` is raised and the pipeline blocks.
It never carries on with fewer detections than the policy assumes."""
from __future__ import annotations

import logging
import re
import threading

from ..core.config import get_settings
from .recognizers import Span

log = logging.getLogger("privai.ner")
MAP = {"PERSON": "PERSON", "LOCATION": "LOCATION", "ORGANIZATION": "ORGANIZATION"}
_LATIN = re.compile(r"[A-Za-z]")
_ARABIC_RUN = re.compile(r"[\u0600-\u06FF][\u0600-\u06FF\s]*")
_lock = threading.Lock()
_engine = None


class NERUnavailable(Exception):
    pass


def _load():
    global _engine
    with _lock:
        if _engine is None:
            from presidio_analyzer import BatchAnalyzerEngine, AnalyzerEngine, RecognizerRegistry
            from presidio_analyzer.nlp_engine import NlpEngineProvider
            from presidio_analyzer.predefined_recognizers import SpacyRecognizer
            for name in ("presidio-analyzer", "spacy"):
                logging.getLogger(name).setLevel(logging.ERROR)
            nlp = NlpEngineProvider(nlp_configuration={
                "nlp_engine_name": "spacy",
                "models": [{"lang_code": "en", "model_name": get_settings().ner_model}]}).create_engine()
            reg = RecognizerRegistry(supported_languages=["en"])
            reg.add_recognizer(SpacyRecognizer(supported_language="en", supported_entities=list(MAP)))
            _engine = BatchAnalyzerEngine(AnalyzerEngine(nlp_engine=nlp, registry=reg, supported_languages=["en"]))
    return _engine


def available() -> bool:
    try:
        return get_settings().ner_enabled and _load() is not None
    except Exception:
        return False


def find_many(texts: list[str]) -> list[list[Span]]:
    if not get_settings().ner_enabled:
        raise NERUnavailable("the detection model is switched off")
    out: list[list[Span]] = [[] for _ in texts]
    # The model only knows Latin script: blank Arabic runs (same length, so offsets hold).
    idx = [i for i, t in enumerate(texts) if _LATIN.search(t)]
    if not idx:
        return out
    try:
        clean = [_ARABIC_RUN.sub(lambda m: " " * len(m.group()), texts[i]) for i in idx]
        clean = [c.title() if c.isupper() and len(c) < 60 else c for c in clean]
        results = list(_load().analyze_iterator(clean, language="en", batch_size=64))
    except Exception as exc:
        log.error("NER failed: %s", type(exc).__name__)
        raise NERUnavailable("the detection model is unavailable") from exc
    for i, res in zip(idx, results):
        for r in res:
            val = texts[i][r.start:r.end]
            start, end = r.start, r.end
            if "\n" in val:  # names do not span lines
                end = start + val.index("\n")
                val = texts[i][start:end]
            if r.entity_type in MAP and len(val.strip()) > 2 and not any(c.isdigit() for c in val):
                out[i].append(Span(MAP[r.entity_type], start, end, round(float(r.score), 2), "ner"))
    return out
