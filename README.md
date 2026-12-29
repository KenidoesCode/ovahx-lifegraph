# OVAHX LifeGraph

**Connecting health data into intelligence.**

Messy, fragmented healthcare records go in. Cleaned, standardised, linked, pseudonymised and queryable data comes out.
This is a local technical demonstration of a data infrastructure layer. It runs on one machine and needs no cloud
service, API key or language model.

> **SYNTHETIC DATA ONLY.** Every person, record and identifier is generated. Nothing here is clinically validated,
> assessed for regulatory compliance, or fit for diagnosis or treatment decisions.

## What it demonstrates

- Ingesting laboratory CSVs, a FHIR R4 subset and free-text notes, with a reason for every rejected record.
- Linking records across sources, holding uncertain matches for a human decision.
- Pseudonymisation, per-patient date shifting, age bands and note redaction, **with measured misses**.
- Explicit terminology mapping and unit conversion.
- A knowledge graph of patient records and reference biology.
- Three deterministic research questions with record-level evidence.
- CSV/JSON export behind an identifier scan that blocks unsafe output.

## What it does not demonstrate

Anonymisation in a legal sense, full FHIR support, natural-language understanding, clinical reasoning,
authentication or multi-user access, scale beyond a few thousand records, or a reviewed scientific knowledge base.

## Run it

Requires Python 3.11–3.13 (verified on 3.13), Node 20.19+ (verified on 22), `make`, and internet access **for setup only**
(PyPI, npm, the spaCy model on GitHub, the Playwright browser).

```bash
make setup
```

```bash
make demo
```

```bash
make reset
```

- The committed reference file was verified on 2026-12-29 against UniProt 2026_04, Reactome release 99 and NCBI
  Gene: all 75 records and 64 of 115 relationships. See [scientific sources](docs/scientific-sources.md).
- `make setup` creates `.venv`, installs pinned Python and Node packages, builds the frontend, queries the scientific
  sources (unreachable ones leave records marked illustrative), and creates the synthetic files and database.
- `make demo` starts the API on `127.0.0.1:8000` and the UI on `http://127.0.0.1:5173`. Override with
  `LIFEGRAPH_API_PORT` / `LIFEGRAPH_WEB_PORT`; `NO_OPEN=1` stops it opening a browser.
- `make reset` regenerates `data/generated`, `data/samples` and `data/ground_truth`, then drops and recreates the
  database (all imports, decisions, run and export history). It keeps dependencies, source code, reference data and
  the pseudonym key. `make reset NEW_KEY=1` also rotates the key, which changes identity tokens and date offsets.

The app opens empty. Press **Load sample dataset** on Ingest.

## Architecture

```text
CSV / FHIR / notes ─► READ ─► MATCH ─► DE-IDENTIFY ─► STANDARDISE ─► CONNECT ─► SCORE
                      └──────────── in memory ───────────────┘       │ one transaction
                                                                      ▼
                   React + Cytoscape  ◄── FastAPI ◄── SQLite (vault_* tables | de-identified tables)
```

A modular monolith. Details: [architecture](docs/architecture.md), [data model](docs/data-model.md),
[pipeline](docs/ingestion-pipeline.md), [de-identification](docs/deidentification.md),
[scientific sources](docs/scientific-sources.md), [limitations](docs/limitations.md), [demo script](docs/demo.md).

**Stack:** Python, FastAPI, Pydantic, SQLAlchemy, SQLite, Microsoft Presidio, spaCy `en_core_web_sm`; React,
TypeScript, Vite, Cytoscape.js, plain CSS; pytest, Vitest, Playwright. Pandas, NumPy and BioPython are **not** used:
ingestion is row-by-row validation where the standard `csv` module gives row-level errors, and nothing needs
sequence analysis.

## Layout

```text
backend/app/       api, schemas, models, services/{ingestion,matching,deidentification,
                   standardisation,graph,scoring,query_engine,export}, pipeline.py, review.py
backend/scripts/   generate_data, reference, reset, demo
backend/tests/     pytest suite
frontend/src/      app, pages (4), components, hooks, services, styles
tests/e2e/         Playwright: demo flow and every-control specs
data/reference/    curated reference collection (versioned)
data/{generated,samples,ground_truth,runtime}/   created locally, git-ignored
docs/  screenshots/
```

## Matching

Automatic link only when name, birth date and phone agree (or the phone is absent, or a minor spelling slip with
birth date and phone equal). Anything weaker but plausible goes to the review queue and stays a separate record
until a person decides. A name alone never matches. Rules and thresholds: `services/matching/matcher.py`.

## Standardisation

An explicit alias table maps test names to LOINC 4548-4 (HbA1c), 2160-0 (serum creatinine) and 2345-7 (glucose).
Those two chemistry codes are mass-concentration codes, so the canonical unit is mg/dL:
`µmol/L = mg/dL × 88.4`, `mmol/L = mg/dL ÷ 18.018`. Unknown or missing units are flagged and never converted.

## Supported questions

1. Diabetic patients over 50 with worsening kidney results: latest creatinine ≥ 25 % above earliest, ≥ 90 days
   apart. Band 50–59 is reported as AGE AMBIGUOUS, not matched. *Demo rule only — not clinical guidance.*
2. Patients with hypertension and an `active` record for a chosen medication.
3. Genes and pathways associated with a chosen condition (reference data only, with verification status).

## Testing

```bash
make test
```

On Linux, the browser suite can also run in a network namespace with loopback only:

```bash
make test-offline
```

Browser tests use their own temporary data directory and ports 8799/5199. They block all non-loopback traffic
and start with a negative control that proves an external request fails.

## Screenshots

| Ingest | Graph |
|---|---|
| ![Ingest](screenshots/02-ingest.png) | ![Graph](screenshots/05-graph-evidence-path.png) |
| **Ask** | **Export** |
| ![Ask](screenshots/04-ask-kidney.png) | ![Export](screenshots/09-export.png) |

## Data attribution

Protein records and disease entry names in `data/reference/` come from [UniProt](https://www.uniprot.org) (release
2026_04), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); descriptions are OVAHX's own summaries.
Pathway identifiers come from [Reactome](https://reactome.org/license) and gene identifiers from NCBI Gene; see their
terms.

## Known limitations and next steps

See [docs/limitations.md](docs/limitations.md). The next technical milestone is an independent de-identification
evaluation set (text not written by this generator) with a review workflow for missed spans, followed by a
versioned terminology service in place of the hand-written alias table.
