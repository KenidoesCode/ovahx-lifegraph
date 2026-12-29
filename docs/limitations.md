# Limitations

**Data.** Entirely synthetic, templated and small (200 designed patients). Not representative of any population.

**FHIR.** A subset of R4 (`Patient`, `Condition`, `Observation`, `MedicationRequest`) with structural checks only.
No profile or terminology validation, no `Medication` references, no components, ranges or comparators.

**Matching.** Deterministic rules on three attributes. No phonetic or transliteration handling. Results can depend
on import order: whichever record arrives first becomes the established identity. A review decision cannot be undone
except by `make reset`.

**De-identification.** Pseudonymisation only. Free-text recall measured here does not transfer to real notes (see
[deidentification.md](deidentification.md)). Age band, sex, conditions and medications remain as quasi-identifiers.
Identifying linkage data is stored unencrypted in the local database.

**Terminology.** Three tests, three conditions, eight medications, hand-written aliases. LOINC, SNOMED CT and ICD-10
codes are not verified against their sources (loinc.org
answered automated requests with a bot check). No dose or reference-range handling.

**Reference biology.** A hand-picked set of 30 genes, 30 proteins and 15 pathways. Check each record's verification
status; illustrative ones have not been checked against any source. All 75 records carry source identifiers,
but 51 of the 115 relationships (including every pathway–condition link) remain illustrative. Licence terms for
Reactome and NCBI were not checked. Not a systematic review. Population-level
associations say nothing about any patient.

**Queries.** Three fixed families. The text parser matches keywords and refuses negations and other thresholds; it
does not understand language. The kidney rule compares two values and ignores everything between, and is not
clinical guidance.

**Engineering.** Single user, no authentication, one import at a time, graph rebuilt fully on each import, not
load-tested. `make test-offline` is Linux-only. Verified on Linux with Python 3.13 and Node 22; macOS and Python
3.11/3.12 are untested.

**No clinical validation and no regulatory certification of any kind.**
