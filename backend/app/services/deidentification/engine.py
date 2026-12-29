"""Stage 3 DE-IDENTIFY: Microsoft Presidio with a local spaCy model and custom recognisers.

Recognisers: spaCy PERSON/LOCATION, plus regex recognisers for phone, ABHA-style id,
medical record number, address, dates and labelled header lines, plus a per-note deny
list built from that record's own structured identity fields. The ground-truth
inventory is never read here.
"""
from __future__ import annotations

import logging
import re
from functools import lru_cache

from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerRegistry
from presidio_analyzer.nlp_engine import NlpEngineProvider
from presidio_analyzer.predefined_recognizers import SpacyRecognizer

SPACY_MODEL = "en_core_web_sm"
# Highest priority wins when detections overlap.
PRIORITY = ["ABHA_ID", "MEDICAL_RECORD_ID", "PHONE_NUMBER", "DATE_TIME", "ADDRESS", "LOCATION", "PERSON"]
LABELS = {"ABHA_ID": "[ABHA_ID]", "MEDICAL_RECORD_ID": "[RECORD_ID]", "PHONE_NUMBER": "[PHONE]",
          "DATE_TIME": "[DATE]", "ADDRESS": "[ADDRESS]", "LOCATION": "[ADDRESS]", "PERSON": "[PERSON]"}
TYPE_NAMES = {"ABHA_ID": "ABHA_ID", "MEDICAL_RECORD_ID": "RECORD_ID", "PHONE_NUMBER": "PHONE",
              "DATE_TIME": "DATE", "ADDRESS": "ADDRESS", "LOCATION": "ADDRESS", "PERSON": "PERSON"}

PATTERNS = {
    "ABHA_ID": [r"\b\d{2}-?\d{4}-?\d{4}-?\d{4}\b"],
    "MEDICAL_RECORD_ID": [r"\bMRN[-\s]?\d{4,10}\b"],
    "PHONE_NUMBER": [r"(?<![\w-])(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?![\w-])"],
    "DATE_TIME": [r"\b\d{4}-\d{2}-\d{2}\b", r"\b\d{1,2}/\d{1,2}/\d{4}\b",
                  r"\b\d{1,2}[- ](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[- ]\d{4}\b"],
    "ADDRESS": [r"(?<![\w/-])\d{1,4},?\s+(?:[A-Z][a-z]+\s){1,3}(?:Street|Road|Lane|Avenue|Nagar|Colony)"
                r"(?:,\s*[A-Z][a-z]+(?:\s[A-Z][a-z]+)?)?"],
    "PERSON": [r"(?m)(?<=^Patient: ).+$", r"(?<=\bDr\. )[A-Z][a-z]+(?: [A-Z][a-z]+)?"],
}


def _regex(entity: str) -> PatternRecognizer:
    return PatternRecognizer(supported_entity=entity, name=f"ovahx_{entity.lower()}",
                             patterns=[Pattern(entity, p, 0.8) for p in PATTERNS[entity]],
                             global_regex_flags=re.MULTILINE)


@lru_cache(maxsize=1)
def analyzer() -> AnalyzerEngine:
    logging.getLogger("presidio-analyzer").setLevel(logging.ERROR)
    nlp = NlpEngineProvider(nlp_configuration={
        "nlp_engine_name": "spacy",
        "models": [{"lang_code": "en", "model_name": SPACY_MODEL}],
        "ner_model_configuration": {
            "model_to_presidio_entity_mapping": {"PERSON": "PERSON", "GPE": "LOCATION", "LOC": "LOCATION",
                                                 "FAC": "LOCATION"},
            "labels_to_ignore": ["ORG", "NORP", "DATE", "TIME", "CARDINAL", "ORDINAL", "QUANTITY", "PERCENT",
                                 "MONEY", "EVENT", "LAW", "LANGUAGE", "PRODUCT", "WORK_OF_ART"],
        },
    }).create_engine()
    registry = RecognizerRegistry(supported_languages=["en"])
    registry.add_recognizer(SpacyRecognizer(supported_entities=["PERSON", "LOCATION"]))
    for entity in PATTERNS:
        registry.add_recognizer(_regex(entity))
    return AnalyzerEngine(registry=registry, nlp_engine=nlp, supported_languages=["en"])


def detect(text: str, known_names: list[str] = (), known_address: str = "") -> list[tuple[int, int, str]]:
    """Return merged, non-overlapping (start, end, entity_type) spans."""
    words = sorted({w for n in known_names for w in re.findall(r"[^\W\d_]{3,}", n)})
    ad_hoc = []
    if words:
        ad_hoc.append(PatternRecognizer(supported_entity="PERSON", deny_list=words, name="ovahx_known_name"))
    if known_address:
        ad_hoc.append(PatternRecognizer(supported_entity="ADDRESS", deny_list=[known_address], name="ovahx_known_address"))
    results = analyzer().analyze(text=text, language="en", entities=PRIORITY, ad_hoc_recognizers=ad_hoc or None)
    spans = sorted(piece for r in results for piece in _clip(text, r.start, r.end, r.entity_type))
    merged: list[tuple[int, int, str]] = []
    for start, end, kind in spans:
        if merged and start < merged[-1][1]:
            s, e, k = merged[-1]
            merged[-1] = (s, max(e, end), min(k, kind, key=PRIORITY.index))
        else:
            merged.append((start, end, kind))
    return merged


FIELD_LABEL = re.compile(r"[A-Za-z][A-Za-z .]{0,24}:")


def _clip(text: str, start: int, end: int, kind: str):
    """Split a detection at line breaks and drop pieces that are only the next line's field label.

    spaCy often runs a name across the newline into "DOB" or "Visit date"; redacting that
    would destroy the note's structure without protecting anything.
    """
    offset = start
    for line in text[start:end].split("\n"):
        s, e = offset, offset + len(line)
        offset = e + 1
        at_line_start = s == 0 or text[s - 1] == "\n"
        label = FIELD_LABEL.match(text, s) if at_line_start else None
        if label:
            s = max(s, label.end())
        while s < e and text[s] in " \t":
            s += 1
        if s < e:
            yield s, e, kind


def redact(text: str, spans: list[tuple[int, int, str]]) -> str:
    for start, end, kind in sorted(spans, reverse=True):
        text = text[:start] + LABELS[kind] + text[end:]
    return text
