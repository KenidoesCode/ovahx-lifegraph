# De-identification

This is **pseudonymisation**, not legal anonymisation.

## Structured records
Name, phone, address, record number and ABHA-style id are not copied into the application tables. They go only to
the `vault_*` tables. Birth date becomes an age band computed at 2026-01-01.

## Pseudonyms and dates
A random 32-byte key is created at `data/runtime/pseudonym.key` (mode 0600). `HMAC-SHA-256(key, name|dob|phone)`
identifies an identity; the first time one is seen it receives the next `OVH-P-NNNN`. Numbers therefore depend on
import order, and stay stable because the mapping is stored. Each patient gets one non-zero offset in ±180 days,
derived from the same key, applied to every clinical date, so intervals are preserved.

## Free text
Microsoft Presidio with spaCy `en_core_web_sm`, run locally. Recognisers:

- spaCy `PERSON` and place entities (places count as ADDRESS);
- custom patterns for phone, 14-digit ABHA-style id, `MRN-` numbers, house-number-and-street addresses, dates,
  `Patient:` lines and `Dr.` names;
- a per-note deny list built from that record's own header name and address.

Spans are clipped so they do not swallow the next line's field label. Replacements: `[PERSON] [PHONE] [ADDRESS]
[RECORD_ID] [ABHA_ID] [DATE]`.

## Evaluation
The generator records the exact character span of every identifier it plants in a note, under
`data/ground_truth/` (testing only; no API serves it). A planted identifier counts as detected only if **every
character** is covered. A false positive is a detection overlapping no planted identifier.
`precision = TP/(TP+FP)`, `recall = TP/(TP+FN)`, `N/A` for a zero denominator.

Result on the seeded dataset (63 notes):

| Type | Planted | Detected | Missed | False positives | Precision | Recall |
|---|---|---|---|---|---|---|
| ABHA id | 63 | 63 | 0 | 0 | 100.0% | 100.0% |
| Address | 74 | 63 | 11 | 35 | 64.3% | 85.1% |
| Date | 139 | 139 | 0 | 0 | 100.0% | 100.0% |
| Person | 151 | 151 | 0 | 15 | 91.0% | 100.0% |
| Phone | 77 | 77 | 0 | 0 | 100.0% | 100.0% |
| Record id | 76 | 76 | 0 | 0 | 100.0% | 100.0% |
| **All** | 580 | 569 | 11 | 50 | 91.9% | 98.1% |

All 11 misses are landmark-style addresses ("behind the old water tank…").

## Read these numbers carefully
The recognisers and the notes were written by the same author, from the same templates. The patterns fit the
formats the generator uses, and the deny list covers the patient's own name. **Real clinical text would score far
worse.** The figures show that the measurement works, not that the redaction is safe.

## Where redacted notes can appear
Never in the graph, search or patient endpoints. In exports only when explicitly requested, where the scanner
blocks notes containing a known or planted identifier. The single original-text view is the sample-note comparison
on Ingest.

## Export scanner
Checks every string against identifiers seen in structured fields, the planted inventory (when present) and
patterns for phone, ABHA-style and record numbers. It can only find what it knows or can pattern-match: with real
data there is no planted inventory, and a narrative-only identifier that redaction misses would pass.
