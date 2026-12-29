# Architecture

## Shape
One FastAPI process and one static React app, over one SQLite file. The frontend calls only `/api/*`
(proxied by Vite), and holds no dataset of its own.

## Backend modules (`backend/app`)
| Module | Responsibility |
|---|---|
| `api/routes.py` | HTTP, upload validation, mapping domain errors to responses |
| `schemas/api.py` | Request/response models. None has a field for original identifiers |
| `services/pipeline.py` | Stage order, status, timing, the single persistence transaction |
| `services/ingestion` | Parsers producing `RawRecord`s; no database access |
| `services/matching` | Pure matching rules and candidate blocking |
| `services/deidentification` | Presidio engine; separate evaluator that alone reads ground truth for scoring |
| `services/standardisation` | Alias, code and unit tables |
| `services/graph` | Rebuilds graph tables from processed tables |
| `services/scoring` | Quality metrics |
| `services/query_engine` | Three query functions and a strict text parser |
| `services/export` | Cohort selection, files, data dictionary, identifier scanner |
| `services/review.py` | Human link / keep-separate decisions |

## Frontend modules
`pages/` (Ingest, Graph, Ask, Export), `components/` (status marks, panels, scorecards, review queue, record
preview, Cytoscape canvas), `services/api.ts`, `styles/` (tokens plus one stylesheet). Exploration state on Graph
and Ask lives in module memory so it survives switching screens; everything durable is in SQLite.

## Data flow and transactions
READ to STANDARDISE work on in-memory records and commit only their stage-status rows, which the UI polls.
CONNECT writes patients, clinical rows, vault entries, fingerprints and the graph in **one** transaction. A failure
there leaves the dataset as it was. SCORE runs afterwards and only adds a result row. A process lock allows one
import or review decision at a time.

## Decisions
- **SQLite file, two table groups.** `vault_*` tables hold identifying linkage data. One database keeps imports
  atomic. The cost: the separation is by code path, not by file permissions or encryption.
- **Graph in relational tables, rebuilt per import.** It cannot drift from the source tables. Fine at this size;
  an incremental builder is needed at scale.
- **Background thread plus polling** for progress; no queue or websocket.
- **Uploads are processed in memory and never written to disk**, so there is no upload folder holding originals.
- **No interactive API docs page**, because the standard one loads assets from a CDN. The schema is at
  `/api/openapi.json`.
- **Local-only guards:** loopback bind, trusted-host and origin checks, CSP `default-src 'self'`, no-store responses,
  validation errors that never echo input, logs that record exception types only.

## Extension points
A new source format: add a reader returning `RawRecord`s. A new test: one entry in `TESTS` plus aliases. A new
question: a function in `query_engine`, a template, a parser rule. A new reference source: a verifier in
`scripts/reference.py`.
