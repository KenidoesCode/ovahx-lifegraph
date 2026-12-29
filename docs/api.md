# API

All routes are under `/api`. The machine-readable schema is at `/api/openapi.json`.

| Method | Path |
| --- | --- |
| GET | `/api/health` |
| POST | `/api/ingest/sample` |
| POST | `/api/ingest/upload` |
| GET | `/api/ingest/runs` |
| GET | `/api/ingest/runs/{run_id}` |
| GET | `/api/ingest/runs/{run_id}/stages` |
| GET | `/api/ingest/preview` |
| GET | `/api/dashboard/summary` |
| GET | `/api/data/summary` |
| GET | `/api/data/patients` |
| GET | `/api/data/patients/{patient_id}` |
| GET | `/api/quality/summary` |
| GET | `/api/quality/deidentification` |
| GET | `/api/review` |
| POST | `/api/review/{candidate_id}` |
| GET | `/api/graph` |
| GET | `/api/graph/new` |
| GET | `/api/graph/search` |
| GET | `/api/graph/node/{node_id}/neighbours` |
| GET | `/api/graph/node/{node_id}` |
| GET | `/api/query/templates` |
| POST | `/api/query/execute` |
| POST | `/api/export/preview` |
| POST | `/api/export/csv` |
| POST | `/api/export/json` |
| POST | `/api/export/dictionary` |
| GET | `/api/export/history` |
| POST | `/api/system/reset` |
