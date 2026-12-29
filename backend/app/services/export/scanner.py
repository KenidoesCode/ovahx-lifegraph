"""Last line of defence: scan export content for known and planted identifiers. Findings carry no values."""
from __future__ import annotations

import json
import re

from sqlalchemy import select

from app import config
from app.models import tables as t
from app.services.deidentification.engine import PATTERNS
from app.utils.normalise import parse_date

FREE_TEXT = {"redacted_text", "original_test_name", "original_unit"}


def _compile(values: set[str]) -> re.Pattern | None:
    if not values:
        return None
    body = "|".join(re.escape(v) for v in sorted(values, key=len, reverse=True))
    return re.compile(rf"(?<!\w)(?:{body})(?!\w)", re.I)


def identifier_inventory(session) -> dict[str, dict]:
    """category -> {'anywhere': values checked in every text field, 'free_text': checked in free text only}."""
    inv: dict[str, dict[str, set]] = {}
    def add(category, value, scope="anywhere"):
        if value and len(value) >= 4:
            inv.setdefault(category, {"anywhere": set(), "free_text": set()})[scope].add(value)

    for category, value in session.execute(select(t.VaultKnownValue.category, t.VaultKnownValue.value)):
        if category == "PHONE":
            add(category, value)
            add(category, f"{value[:5]} {value[5:]}")
        elif category == "DOB":
            d = parse_date(value)
            add("DATE_OF_BIRTH", value)
            add("DATE_OF_BIRTH", d.strftime("%d/%m/%Y") if d else "")
        else:
            add(category, value)
            if category == "PERSON":
                for part in re.findall(r"[^\W\d_]{4,}", value):
                    add(category, part, "free_text")
    # Controlled evaluation only: the planted inventory catches identifiers that appear in narrative alone.
    path = config.GROUND_TRUTH / "notes.json"
    if path.exists():
        for note in json.loads(path.read_text(encoding="utf-8")):
            for i in note["identifiers"]:
                # Visit dates would collide with legitimately shifted dates, so check dates in free text only.
                add(i["type"], i["value"], "free_text" if i["type"] == "DATE" else "anywhere")
    return inv


def scan(tables: dict[str, list[dict]], inventory: dict) -> list[dict]:
    matchers = {c: (_compile(v["anywhere"]), _compile(v["free_text"])) for c, v in inventory.items()}
    patterns = {c: re.compile("|".join(PATTERNS[c]), re.M) for c in ("ABHA_ID", "MEDICAL_RECORD_ID", "PHONE_NUMBER")}
    findings = []
    for table, rows in tables.items():
        for n, row in enumerate(rows, 1):
            for field, value in row.items():
                if not isinstance(value, str) or not value:
                    continue
                hit = {c for c, (every, free) in matchers.items()
                       if (every and every.search(value)) or (field in FREE_TEXT and free and free.search(value))}
                hit |= {{"MEDICAL_RECORD_ID": "RECORD_ID", "PHONE_NUMBER": "PHONE"}.get(c, c)
                        for c, p in patterns.items() if p.search(value)}
                for category in sorted(hit):
                    findings.append({"table": table, "row": n, "record_ref": row.get("source_ref") or row.get("patient_id"),
                                     "field": field, "category": category})
    return findings
