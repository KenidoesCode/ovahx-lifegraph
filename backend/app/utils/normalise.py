from __future__ import annotations

import re
from datetime import date, datetime

from app import config

TITLES = {"mr", "mrs", "ms", "miss", "dr", "shri", "smt"}
DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%b-%Y", "%d %B %Y")  # slash dates are day-first


def norm_name(raw: str) -> str:
    """Case, spacing, titles and token order are ignored ("RAO, Meera" == "meera rao")."""
    tokens = [t for t in re.sub(r"[^\w\s]", " ", (raw or "").lower()).split() if t not in TITLES]
    return " ".join(sorted(tokens))


def norm_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    return digits[-10:] if len(digits) >= 10 else ""


def parse_date(raw: str) -> date | None:
    text = (raw or "").strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}T", text):
        text = text[:10]
    for fmt in DATE_FORMATS:
        try:
            d = datetime.strptime(text, fmt).date()
        except ValueError:
            continue
        return d if 1900 <= d.year <= 2100 else None
    return None


def age_band(dob: date | None) -> str:
    if dob is None:
        return "unknown"
    ref = config.AGE_REFERENCE_DATE
    age = ref.year - dob.year - ((ref.month, ref.day) < (dob.month, dob.day))
    if age < 0:
        return "unknown"
    if age < 30:
        return "<30"
    if age >= 80:
        return "80+"
    low = age // 10 * 10
    return f"{low}–{low + 9}"
