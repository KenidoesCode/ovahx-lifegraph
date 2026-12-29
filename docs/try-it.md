# Check that it works

About five minutes, in a browser. The hosted demo already has the synthetic sample loaded. Locally, run `make demo` and click **Load sample dataset** first.

The example files are in [`examples/`](../examples). On GitHub, open a file and use the download button, or download the repository ZIP.

> If someone else has used the hosted demo, the numbers may differ. Click **Clear data**, then **Load sample dataset**, to start fresh.

## Steps

| # | Do this | You should see |
| --- | --- | --- |
| 1 | Open **Ask**, click **Run question 1** | `13` matching patients, each with creatinine evidence |
| 2 | Click **Show path in graph** on the first card | A small graph: patient, condition, two lab results |
| 3 | Open **Ingest**, click **Browse files**, pick `1_new_patients.json` | Success; 3 new patients |
| 4 | Upload `2_lab_results.csv` | 3 valid records, 0 new patients (linked to people from step 3) |
| 5 | Upload `3_doctor_note.txt` | 1 valid record, 1 new patient |
| 6 | Upload `4_bad_rows.csv` | 1 valid, 3 invalid, each with a reason |
| 7 | Upload `5_rejected_file.json` | An error: malformed JSON, nothing imported |
| 8 | **Ask → Run question 1** again | `14`, with "Answer changed: 13 → 14" |
| 9 | Open **Export**, click **Preview export**, then download | A de-identified file with no names or phone numbers |
| 10 | Tick **Include redacted notes**, preview again | **Export blocked**: the scan found addresses the redactor missed |

Step 10 is meant to happen. The de-identifier misses some landmark-style addresses, and the export scan stops them leaving.

## Your own files

Only ever use made-up data. Accepted formats, up to 10 files of 5 MB each:

| Type | Needs |
| --- | --- |
| `.csv` lab results | A name, test, value and date column, plus date of birth or phone. See `2_lab_results.csv` |
| `.json` | A FHIR R4 `Bundle` with `Patient`, `Condition`, `Observation`, `MedicationRequest` |
| `.txt` doctor notes | Each note starts `=== CLINICAL NOTE <id> ===`. See `3_doctor_note.txt` |
