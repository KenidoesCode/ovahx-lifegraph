<div align="center">

<img src="frontend/public/wordmark.svg" alt="OVAHX" width="220">

# OVAHX LifeGraph

**Connecting health data into intelligence.**

Messy healthcare records go in. Cleaned, linked, pseudonymised and queryable data comes out, on one machine.

[![CI](https://github.com/KenidoesCode/ovahx-lifegraph/actions/workflows/ci.yml/badge.svg)](https://github.com/KenidoesCode/ovahx-lifegraph/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11%E2%80%933.13-222?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-222?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-222?logo=react&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-222?logo=typescript&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-222?logo=sqlite&logoColor=white)
![Data](https://img.shields.io/badge/data-synthetic%20only-555)
![Clinical use](https://img.shields.io/badge/clinical%20use-no-555)
![PRs welcome](https://img.shields.io/badge/PRs-welcome-555)

[Quick start](#quick-start) · [Check it works](docs/try-it.md) · [How it works](#how-it-works) · [Screens](#screens) · [Docs](docs/README.md) · [Contributing](CONTRIBUTING.md)

<img src="docs/images/tour.gif" alt="Tour of the application: ingest, ask, graph, export" width="860">

</div>

> **SYNTHETIC DATA ONLY.** Every person, record and identifier is generated. Nothing here is clinically validated,
> assessed for regulatory compliance, or fit for diagnosis or treatment decisions.

## What you get

| | Feature | In one line |
| --- | --- | --- |
| 📥 | Ingest | Lab CSVs, a FHIR R4 subset and doctor notes, with a reason for every rejected record |
| 🔗 | Match | Links one patient across sources; unsure cases wait for a person |
| 🕶️ | De-identify | Pseudonyms, shifted dates, age bands, redacted notes, **with measured misses** |
| 📏 | Standardise | Explicit test-name mapping and unit conversion |
| 🕸️ | Graph | Patient records next to reference genes, proteins and pathways |
| ❓ | Ask | Three rule-based research questions, each answer traced to its records |
| 📤 | Export | CSV or JSON, scanned first and blocked if an identifier is found |

## Quick start

Needs Python 3.11–3.13, Node 20.19+, `make`, and internet **for setup only**.

```bash
git clone https://github.com/KenidoesCode/ovahx-lifegraph.git
```

```bash
cd ovahx-lifegraph && make setup
```

```bash
make demo
```

Open `http://127.0.0.1:5173`, press **Load sample dataset**, then follow [Check it works](docs/try-it.md).

| Command | Does |
| --- | --- |
| `make demo` | Starts the API and the UI |
| `make reset` | Regenerates the synthetic files and empties the database (`NEW_KEY=1` also rotates the key) |
| `make test` | Backend, frontend and browser tests |
| `make test-offline` | Browser tests with no network at all (Linux) |
| `make screenshots` | Recaptures the images in this README |

## How it works

### The pipeline

```mermaid
flowchart LR
    F[CSV · FHIR · notes] --> R[1 Read]
    R --> M[2 Match]
    M --> D[3 De-identify]
    D --> S[4 Standardise]
    S --> C[5 Connect]
    C --> Q[6 Score]
    R -. rejected, with reason .-> X[Run report]
    M -. unsure .-> H[Human review]
```

Stages 1–4 run in memory. Stage 5 saves everything in one transaction, so a failed run leaves nothing half-imported.

### When are two records the same person?

```mermaid
flowchart TD
    A[Incoming record] --> B{Name, birth date<br>and phone agree?}
    B -- yes, or phone absent,<br>or a small spelling slip --> L[Link automatically]
    B -- no --> P{Close enough<br>to be plausible?}
    P -- yes --> V[Keep separate and<br>ask a person]
    P -- no --> N[New patient]
```

A name alone never matches.

### What happens to identifying details

```mermaid
flowchart LR
    I[Identity] --> K[Keyed pseudonym<br>OVH-P-0001]
    I --> V[(vault tables<br>never exported)]
    B[Birth date] --> G[Age band]
    E[Event dates] --> T[Shifted per patient,<br>intervals kept]
    N[Note text] --> Rd[Redacted by<br>Presidio + spaCy]
    Rd --> Sc{Export scan}
    Sc -- identifier found --> Bl[Blocked]
    Sc -- clean --> Ok[Download]
```

### The system

```mermaid
flowchart LR
    U[React + Cytoscape] <-->|JSON| A[FastAPI]
    A --> P[Pipeline]
    A --> Qe[Query rules]
    P --> DB[(SQLite)]
    Qe --> DB
    Ref[Versioned reference file<br>UniProt · Reactome · NCBI] --> DB
```

No external API, CDN or language model is called while it runs.

## Screens

### Ingest: six stages you can inspect

![Pipeline stages with counts and log](docs/images/pipeline.png)

### Before and after de-identification

![One synthetic note, original beside redacted](docs/images/before-after.png)

<table>
<tr>
<td width="50%" valign="top"><b>Data quality, before → after</b><br><img src="docs/images/quality-score.png" alt="Quality score table"></td>
<td width="50%" valign="top"><b>De-identification, misses included</b><br><img src="docs/images/deidentification-evaluation.png" alt="Precision and recall table"></td>
</tr>
</table>

### Uncertain matches wait for a person

![Match review queue](docs/images/match-review.png)

### Ask: every answer shows its evidence

![Evidence for one matching patient](docs/images/evidence-card.png)

![Answer changing from 13 to 14 after an upload](docs/images/answer-changed.png)

### Graph: follow the path behind an answer

| Evidence path | Condition, patients and biology |
| --- | --- |
| ![Patient, condition and lab results](docs/images/graph-evidence-path.png) | ![CKD cohort with genes and pathways](docs/images/graph-biology.png) |

### Biology is labelled by what was verified

![Genes, proteins and pathways with verification status](docs/images/verification-labels.png)

### Export refuses to leak

![Export blocked because identifiers were found](docs/images/export-blocked.png)

## The three questions

1. **Diabetic patients over 50 with worsening kidney results:** latest creatinine at least 25 % above the earliest,
   90 or more days apart. Band 50–59 is reported as *age ambiguous*, not matched. Demo rule, not clinical guidance.
2. **Patients with hypertension on a chosen medication** (`active` records).
3. **Genes and pathways associated with a chosen condition**, from reference data, with verification status.

## Project layout

```text
backend/     FastAPI app, pipeline services, scripts, pytest
frontend/    React + TypeScript, four screens
tests/e2e/   Playwright browser tests and screenshot capture
data/        curated reference file (everything else is generated locally)
docs/        guides, design notes and images
examples/    synthetic files to upload
```

## What it does not do

Legal anonymisation, full FHIR, natural-language understanding, clinical reasoning, logins or multiple users, scale
beyond a few thousand records, or a reviewed scientific knowledge base. The full list is in
[limitations](docs/limitations.md), and ideas are in the [roadmap](docs/roadmap.md).

## Data attribution

Protein records and disease entry names in `data/reference/` come from [UniProt](https://www.uniprot.org) (release
2026_04), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); descriptions are OVAHX's own summaries.
Pathway identifiers come from [Reactome](https://reactome.org/license) and gene identifiers from NCBI Gene; see their
terms. The file was checked on 2026-12-29 (Reactome release 99): all 75 records and 64 of 115 relationships are
verified. See [scientific sources](docs/scientific-sources.md).
