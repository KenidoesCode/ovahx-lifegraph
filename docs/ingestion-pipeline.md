# Ingestion pipeline

Order is fixed. Each stage records status, records processed, records flagged, duration and a log. A failed stage
stops the run; later stages stay PENDING.

## 1 READ
Accepts `.csv`, `.json` (FHIR R4 Bundle) and `.txt` notes, up to 10 files of 5 MB each. The upload API checks
extension, MIME type, size and structure first, and imports nothing if any file fails.

- CSV needs name, test, value and date columns under known aliases. Slash dates are read **day-first**.
- FHIR: `Patient`, `Condition`, `Observation`, `MedicationRequest`. Anything else: `Unsupported FHIR resource: X`.
- Notes: blocks starting `=== CLINICAL NOTE <id> ===` with labelled header lines.

Row reasons include `Missing patient identifier` (needs a name plus birth date or phone), `Invalid date`,
`Missing observation value`, `Ambiguous or non-numeric value` (for example `<0.2`, `pending`), `Repeated resource id`.
Identical file content is skipped as `ALREADY_IMPORTED`.

## 2 MATCH
Names are lower-cased, stripped of titles and punctuation, and token-sorted; phones reduced to the last 10 digits.

| Rule | Outcome |
|---|---|
| name, birth date, phone equal | HIGH CONFIDENCE |
| name and birth date equal, a phone missing | HIGH CONFIDENCE |
| birth date and phone equal, name similarity ≥ 0.90 | HIGH CONFIDENCE |
| name ≥ 0.90 and birth date equal, phones differ | REVIEW REQUIRED |
| name ≥ 0.90 and phone equal, birth date differs or missing | REVIEW REQUIRED |
| birth date and phone equal, name 0.60–0.89 | REVIEW REQUIRED |
| auto-link rule satisfied by several patients | REVIEW REQUIRED |
| anything else | separate patient |

Similarity is Python `difflib.SequenceMatcher`. A review record is stored as its own patient until decided;
**Link** moves its records (re-shifting dates to the target's offset), **Keep separate** confirms it.
On the Ingest screen "High confidence" counts settled patients seen in more than one file; "single-source"
(UNMATCHED) counts those seen in one.

## 3 DE-IDENTIFY
See [deidentification.md](deidentification.md).

## 4 STANDARDISE
Example: `"  hba1c " 7.2 percent` → HbA1c, LOINC 4548-4, 7.2 %. `S. Creatinine 106.08 µmol/L` → 1.2 mg/dL.
`Creat clearance` → `UNMAPPED_TEST`. `HbA1c 53 mmol/mol` → `UNKNOWN_UNIT`. A LOINC code that disagrees with the
test name is rejected rather than resolved. Fasting glucose maps to 2345-7 with confidence `BROADER`.
Conditions and medications in notes are read only from the `Assessment` and `Current/Previous medications` lines,
so negated narrative ("no history of…") is never turned into a condition.

## 5 CONNECT
Deduplicates (same patient, test, date and converted value to 2 dp), persists everything in one transaction, and
rebuilds the graph.

## 6 SCORE
Population: unique laboratory records received, **including rejected ones**. Five dimensions (completeness,
validity, terminology coverage, unit standardisation, uniqueness) before and after; overall is their unweighted
mean. Linkage is reported separately. Definitions: `services/scoring/quality.py` and the "Scoring method" panel.
