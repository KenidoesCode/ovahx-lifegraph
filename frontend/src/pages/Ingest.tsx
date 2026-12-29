import { useCallback, useEffect, useRef, useState, type DragEvent } from "react";
import { Link } from "react-router-dom";
import { ErrorNote, PageHead, Panel, Status } from "../components/ui";
import Scorecards from "../components/Scorecards";
import { ReviewQueue, RecordPreview } from "../components/Records";
import { useApi } from "../hooks/useApi";
import { get, post, upload } from "../services/api";
import type { Run, Summary } from "../types";
import { num, unsupportedFiles } from "../utils/format";

const STAGES = ["READ", "MATCH", "DE-IDENTIFY", "STANDARDISE", "CONNECT", "SCORE"];
const SOURCES = [
  ["Source A · Laboratory CSV", "Three files, three column schemas, mixed date formats and units, duplicates, typos and invalid rows."],
  ["Source B · FHIR R4 JSON", "Patient, Condition, Observation and MedicationRequest only. Other resource types are reported as unsupported."],
  ["Source C · Doctor notes", "Free text with planted names, phones, addresses, record numbers, ABHA-style ids and dates."],
];

export default function Ingest() {
  const summary = useApi<Summary>("/dashboard/summary");
  const runs = useApi<Run[]>("/ingest/runs");
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);
  const [version, setVersion] = useState(0);
  const dialog = useRef<HTMLDialogElement>(null);
  const picker = useRef<HTMLInputElement>(null);

  const refresh = useCallback(() => { summary.reload(); runs.reload(); setVersion((v) => v + 1); }, [summary.reload, runs.reload]);

  // Follow a run by polling the stage rows the backend writes; nothing here is timed or simulated.
  const follow = useCallback(async (id: number) => {
    setBusy(true);
    try {
      for (;;) {
        const current = await get<Run>(`/ingest/runs/${id}`);
        setRun(current);
        if (current.status !== "RUNNING") break;
        await new Promise((r) => setTimeout(r, 200));
      }
    } catch (e: any) {
      setError(e.message);
    }
    setBusy(false);
    refresh();
  }, [refresh]);

  const latest = runs.data?.[0];
  useEffect(() => {
    if (!run && latest) latest.status === "RUNNING" ? follow(latest.id) : setRun(latest);
  }, [latest, run, follow]);

  async function start(request: () => Promise<{ run_id: number }>) {
    setError(null);
    setBusy(true);
    try {
      await follow((await request()).run_id);
    } catch (e: any) {
      setError(e.message);
      setBusy(false);
    }
  }

  function submit(files: File[]) {
    if (!files.length) return;
    const bad = unsupportedFiles(files.map((f) => f.name));
    if (bad.length) return setError(`Unsupported format: ${bad.join(", ")}. Use .csv, .json (FHIR R4 Bundle) or .txt (clinical notes). Nothing was uploaded.`);
    start(() => upload(files));
  }

  function drop(e: DragEvent) {
    e.preventDefault();
    setOver(false);
    if (!busy) submit([...e.dataTransfer.files]);
  }

  async function reset() {
    dialog.current?.close();
    try {
      await post("/system/reset", { confirm: true });
      setRun(null);
      setError(null);
      refresh();
    } catch (e: any) {
      setError(e.message);
    }
  }

  const s = summary.data;
  const sum = run?.summary ?? {};
  return (
    <div className="page">
      <PageHead title="Ingest">
        Fragmented healthcare records go in. LifeGraph links, de-identifies, standardises and connects them into research-ready data.
      </PageHead>
      <ErrorNote message={error ?? summary.error} />

      <div className="cols-ingest">
        <Panel title="Add data">
          <div className="stack">
            <div className={`drop ${over ? "over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
              <p>Drop CSV, FHIR JSON or clinical-note TXT files</p>
              <button disabled={busy} onClick={() => picker.current?.click()}>Browse files</button>
              <input ref={picker} className="sr-only" type="file" multiple accept=".csv,.json,.txt" aria-label="Choose files to upload" tabIndex={-1}
                onChange={(e) => { submit([...(e.target.files ?? [])]); e.target.value = ""; }} />
              <span className="muted">Up to 5 MB per file. Use synthetic data only.</span>
            </div>
            <div className="row">
              <button className="primary" disabled={busy} onClick={() => start(() => post("/ingest/sample", { dataset: "sample" }))}>Load sample dataset</button>
              <button disabled={busy || !s?.loaded} onClick={() => start(() => post("/ingest/sample", { dataset: "demo" }))}
                title={s?.loaded ? "Three new synthetic patients" : "Load the sample dataset first"}>Load additional demonstration dataset</button>
              <button disabled={busy || !s?.latest_run} onClick={() => dialog.current?.showModal()}>Clear data</button>
            </div>
          </div>
        </Panel>
        <Panel title="Source systems">
          <table><tbody>{SOURCES.map(([name, text]) => <tr key={name}><td style={{ whiteSpace: "nowrap" }}><b>{name}</b></td><td className="dim">{text}</td></tr>)}</tbody></table>
        </Panel>
      </div>

      <Panel title="Pipeline" flush aside={run ? <span className="row"><span className="muted">Run {run.id} · {run.trigger}</span><Status value={run.status} /></span> : <span className="muted">Not run yet</span>}>
        <div className="pipeline">
          {STAGES.map((name, i) => {
            const stage = run?.stages.find((x) => x.name === name);
            const done = stage?.status === "SUCCESS";
            const share = stage?.total ? Math.min(100, (100 * stage.processed) / stage.total) : done ? 100 : 0;
            return (
              <div key={name} className={`stage ${stage?.status ?? ""}`} data-testid={`stage-${name}`}>
                <h3><span className="muted mono">0{i + 1}</span> {name}</h3>
                <Status value={stage?.status ?? "PENDING"} />
                <div className="big">{stage && stage.status !== "PENDING" ? num(stage.processed) : "—"}</div>
                <div className="bar" aria-hidden="true"><i style={{ width: `${share}%` }} /></div>
                <span className="muted mono">{stage ? `${stage.failures} flagged · ${stage.duration_ms == null ? "…" : `${stage.duration_ms} ms`}` : ""}</span>
                <p>{stage?.description}</p>
              </div>
            );
          })}
        </div>
        {run?.error && <div className="notice error" role="alert">{run.error}</div>}
        {run && <ul className="logs" aria-label="Processing log">{run.stages.flatMap((st) => st.log.map((line, i) => <li key={st.name + i}><b>{st.name}</b>{line}</li>))}</ul>}
      </Panel>

      {sum.total_records != null && run && (
        <Panel title={`Run ${run.id} intake`} flush>
          <div className="stats">
            {([["Records received", sum.total_records], ["Valid", sum.valid_records], ["Invalid", sum.invalid_records], ["Duplicates", sum.duplicate_records], ["Unsupported", sum.unsupported_records], ["Rejected files", sum.parsing_errors]] as [string, number][])
              .map(([k, v]) => <div className="stat" key={k}><b>{num(v ?? 0)}</b><span>{k}</span></div>)}
          </div>
          <div className="body cols-2">
            <table>
              <thead><tr><th>File</th><th>Status</th><th className="num">Records</th></tr></thead>
              <tbody>{sum.files?.map((f, i) => <tr key={i}><td className="mono">{f.label}{f.error && <div className="dim">{f.error}</div>}</td><td><Status value={f.status} /></td><td className="num">{f.received}</td></tr>)}</tbody>
            </table>
            <table>
              <thead><tr><th>Why records were not accepted</th><th className="num">Count</th></tr></thead>
              <tbody>
                {Object.entries(sum.reasons ?? {}).map(([k, v]) => <tr key={k}><td>{k}</td><td className="num">{v}</td></tr>)}
                {!Object.keys(sum.reasons ?? {}).length && <tr><td className="muted" colSpan={2}>No records were rejected.</td></tr>}
              </tbody>
            </table>
          </div>
        </Panel>
      )}

      {s?.loaded ? (
        <>
          <Panel title="Connected dataset" flush aside={<Link className="button" to="/graph">Explore graph</Link>}>
            <div className="stats">
              {([["Patient records", "patients"], ["Conditions", "conditions"], ["Observations", "observations"], ["Medications", "medications"], ["Notes", "notes"], ["Imported records", "imported_records"], ["Graph nodes", "graph_nodes"], ["Graph edges", "graph_edges"]] as const)
                .map(([label, key]) => <div className="stat" key={key}><b data-testid={`count-${key}`}>{num(s.counts[key])}</b><span>{label}</span></div>)}
            </div>
          </Panel>
          <Scorecards summary={s} />
          <ReviewQueue version={version} onDecided={refresh} />
          <RecordPreview version={version} />
        </>
      ) : (
        <div className="empty">No data yet. Load the sample dataset to run the pipeline on 200 synthetic patients.</div>
      )}

      {!!runs.data?.length && (
        <Panel title="Processing history">
          <table>
            <thead><tr><th>Run</th><th>Source</th><th>Started (UTC)</th><th>Status</th><th className="num">Records</th><th /></tr></thead>
            <tbody>{runs.data.map((r) => (
              <tr key={r.id}><td className="mono">{r.id}</td><td>{r.trigger}</td><td className="mono">{r.started_at.slice(0, 19).replace("T", " ")}</td><td><Status value={r.status} /></td><td className="num">{r.summary.total_records ?? "—"}</td>
                <td><button className="small" aria-pressed={run?.id === r.id} onClick={() => setRun(r)}>View run {r.id}</button></td></tr>
            ))}</tbody>
          </table>
        </Panel>
      )}

      <dialog ref={dialog} aria-labelledby="reset-title">
        <div className="stack">
          <h2 id="reset-title">Clear all imported data?</h2>
          <p className="dim">This removes patient records, the graph, run history and match decisions from the local database. Synthetic source files, reference data and the pseudonym key are kept.</p>
          <div className="row"><button className="primary" onClick={reset}>Clear data</button><button onClick={() => dialog.current?.close()}>Cancel</button></div>
        </div>
      </dialog>
    </div>
  );
}
