# Data model

Source: `backend/app/models/tables.py`.

## Three layers
1. **Original synthetic sources**: files in `data/generated` and `data/samples`. Contain identifiers.
2. **Protected linkage**: `vault_identities` (HMAC token → pseudonym, normalised name, birth date, phone),
   `vault_patients` (date offset), `vault_known_values` (identifier strings for the export scanner). No API returns them.
3. **De-identified application data**: everything else.

## Tables
| Table | Key fields / relationships |
|---|---|
| `patients` | `id` OVH-P-NNNN, `age_band`, `sex`, `review_pending`, `run_id` |
| `source_files` | label (user filenames are replaced by `upload-N`), kind, status, → `processing_runs` |
| `source_records` | `ref` (file:position), status, reason, → patient |
| `import_fingerprints` | SHA-256 of file content, for idempotency |
| `conditions` | → patient; unique (patient, concept); `source_ref` |
| `observations` | original name/value/unit, standard name/code, converted value, status, shifted date, `source_ref` |
| `medications` | → patient; name, record status, shifted date, `source_ref` |
| `clinical_notes` | redacted text only |
| `biological_entities`, `biological_relationships` | reference data with provenance and verification status |
| `graph_nodes`, `graph_edges` | derived; unique (source, target, type) |
| `match_candidates`, `match_decisions` | review queue and the human decision |
| `processing_runs`, `stage_executions` | status, counts, duration, log |
| `quality_results`, `deid_evaluations` | scores; per-note counts by identifier type, no values |
| `export_history` | format, filters, counts, GENERATED or BLOCKED |

## Identifiers
- Public: `patient:OVH-P-0001`, `lab:OBS-000123`, `condition:T2DM`, `medication:Metformin`, `gene:INS`,
  `protein:INS`, `pathway:glucose-metabolism`, and source refs such as `F003:R12`.
- Internal only: identity tokens, ground-truth `SYN-NNNN` ids (testing), and every source identifier.

## Graph relationships
`HAS_CONDITION`, `HAS_LAB_RESULT`, `RECEIVED_MEDICATION` (each with source refs); `ENCODES`, `ASSOCIATED_WITH`,
`PUBLISHED_RESEARCH_ASSOCIATION` (reference, with verification status). There are no patient-to-gene or
patient-to-pathway edges.
