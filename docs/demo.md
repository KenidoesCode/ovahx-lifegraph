# Six-minute demonstration

Before: `make reset`, then `make demo`. The app opens on Ingest with no data.

| Time | Do | Say |
|---|---|---|
| 0:00–0:30 | Point at **Source systems** | "Healthcare data exists across disconnected systems. Different formats, inconsistent terminology, duplicated records and sensitive information make it difficult to connect and reuse." |
| 0:30–2:00 | **Load sample dataset**. Walk the six stages and the log; show intake reasons | "LifeGraph takes fragmented information and processes it through patient matching, de-identification, terminology standardisation and graph construction." |
| 2:00–2:45 | Scroll to the scorecards, then the before/after note | Records processed; quality 58.1 → 98.9; 580 planted, 569 detected, **11 missed**, 50 false positives. "This is an evaluation of this demonstration dataset, not a guarantee of de-identification in production." Point at the 7 matches held for review. |
| 2:45–4:15 (optional: question 3 shows verified and illustrative labels side by side) | **Ask** → Run question 1 (13 matches, 4 age-ambiguous). Open the first evidence card → **Show path in graph** → Expand neighbours | "Every match shows the two measurements, the interval and the source records that produced it." |
| 4:15–5:15 | **Ingest** → **Load additional demonstration dataset** → **Ask** → Run question 1 again (13 → 14). Optionally **Graph** → Show newly imported | "The answer changes because new records have entered the connected dataset, not because the question was hard-coded." |
| 5:15–5:45 | **Export** → Base: Kidney query matches → Preview → show scan and dictionary → Download CSV. Optionally tick *Include redacted notes* with All patients to show a **blocked** export | "Nothing leaves without the identifier scan." |
| 5:45–6:00 | | "This is the first piece. Next come more data types, specialised models and a wider biological graph." |
