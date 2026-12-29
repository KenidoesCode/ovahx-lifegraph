import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ErrorNote, PageHead, Panel, Status } from "../components/ui";
import { ApiError, download, get, post } from "../services/api";
import type { Finding, Preview } from "../types";
import { num, score } from "../utils/format";

const initial = { cohort: "all", condition: null as string | null, medication: null as string | null, age_band: null as string | null, include_notes: false, exclude_refs: [] as string[] };
const DRUGS = ["Amlodipine", "Atorvastatin", "Glimepiride", "Insulin glargine", "Losartan", "Metformin", "Ramipril", "Telmisartan"];
const BANDS = ["<30", "30–39", "40–49", "50–59", "60–69", "70–79", "80+"];

export default function Export() {
  const [filters, setFilters] = useState(initial);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [history, setHistory] = useState<any[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const loadHistory = () => get<any[]>("/export/history").then(setHistory).catch(() => {});
  useEffect(() => { loadHistory(); }, []);

  async function runPreview(next = filters) {
    setBusy(true); setError(null); setDone(null);
    try { setPreview(await post<Preview>("/export/preview", next)); }
    catch (e: any) { setPreview(null); setError(e.message); }
    setBusy(false);
  }

  const change = (patch: Partial<typeof initial>) => { setFilters({ ...filters, exclude_refs: [], ...patch }); setPreview(null); setDone(null); };

  async function save(path: string, body: object, name: string) {
    setBusy(true); setError(null); setDone(null);
    try { await download(path, body, name); setDone(`Downloaded ${name}`); }
    catch (e: any) {
      setError(e.message);
      if (e instanceof ApiError && e.body?.findings) await post<Preview>("/export/preview", filters).then(setPreview);
    }
    setBusy(false);
    loadHistory();
  }

  function exclude(findings: Finding[]) {
    const next = { ...filters, exclude_refs: [...new Set([...filters.exclude_refs, ...findings.map((f) => f.record_ref)])] };
    setFilters(next);
    runPreview(next);
  }

  const m = preview?.metadata;
  return (
    <div className="page">
      <PageHead title="Export">Take a de-identified cohort out of LifeGraph. Every export is scanned for identifiers before it is generated.</PageHead>

      <Panel title="Cohort">
        <div className="row">
          <label>Base <select value={filters.cohort} onChange={(e) => change({ cohort: e.target.value })}><option value="all">All patients</option><option value="kidney">Kidney query matches</option></select></label>
          <label>Condition <select value={filters.condition ?? ""} onChange={(e) => change({ condition: e.target.value || null })}><option value="">Any</option><option value="T2DM">Type 2 diabetes</option><option value="HTN">Hypertension</option><option value="CKD">Chronic kidney disease</option></select></label>
          <label>Medication <select value={filters.medication ?? ""} onChange={(e) => change({ medication: e.target.value || null })}><option value="">Any</option>{DRUGS.map((d) => <option key={d}>{d}</option>)}</select></label>
          <label>Age band <select value={filters.age_band ?? ""} onChange={(e) => change({ age_band: e.target.value || null })}><option value="">Any</option>{BANDS.map((b) => <option key={b}>{b}</option>)}</select></label>
          <label className="check"><input type="checkbox" checked={filters.include_notes} onChange={(e) => change({ include_notes: e.target.checked })} />Include redacted notes</label>
          <button className="primary" disabled={busy} onClick={() => runPreview()}>Preview export</button>
        </div>
        {!!filters.exclude_refs.length && <p className="dim">{filters.exclude_refs.length} flagged record(s) excluded. <button className="small" onClick={() => change({})}>Restore them</button></p>}
      </Panel>

      <ErrorNote message={error} />
      {error?.startsWith("No patient data") && <Link className="button" to="/ingest">Go to Ingest</Link>}
      {done && <div className="notice" role="status">{done}</div>}
      {busy && <p className="muted">Working…</p>}
      {!preview && !busy && !error && <div className="empty">Choose a cohort and preview it. Nothing is generated until the privacy scan has run.</div>}

      {preview && (
        <>
          <Panel title="Privacy scan" aside={<Status value={preview.blocked ? "BLOCKED" : "SUCCESS"} />}>
            {preview.blocked ? (
              <div className="stack">
                <div className="notice error" role="alert" data-testid="blocked">Export blocked: {preview.findings.length} identifier hit(s). The values are not shown. Flagged records are withheld from the preview.</div>
                <div style={{ maxHeight: 220, overflow: "auto" }}>
                  <table>
                    <thead><tr><th>Record</th><th>Table</th><th>Field</th><th>Identifier category</th></tr></thead>
                    <tbody>{preview.findings.map((f, i) => <tr key={i}><td className="mono">{f.record_ref}</td><td>{f.table}</td><td className="mono">{f.field}</td><td>{f.category.replace(/_/g, " ")}</td></tr>)}</tbody>
                  </table>
                </div>
                <div><button onClick={() => exclude(preview.findings)}>Exclude flagged records and rescan</button></div>
              </div>
            ) : <p data-testid="clean">No known or planted identifier was found in this output. A clean scan does not prove the data is anonymous.</p>}
          </Panel>

          <Panel title="Contents" flush aside={
            <div className="row">
              <button className="primary" disabled={busy || preview.blocked} onClick={() => save("/export/csv", filters, "lifegraph-synthetic-export.zip")}>Download CSV</button>
              <button className="primary" disabled={busy || preview.blocked} onClick={() => save("/export/json", filters, "lifegraph-synthetic-export.json")}>Download JSON</button>
              <button disabled={busy} onClick={() => save("/export/dictionary", {}, "lifegraph-data-dictionary.csv")}>Download data dictionary</button>
            </div>}>
            <div className="stats">
              {Object.entries(m.record_counts as Record<string, number>).map(([k, v]) => <div className="stat" key={k}><b data-testid={`export-${k}`}>{num(v)}</b><span>{k.replace("_", " ")}</span></div>)}
              <div className="stat"><b>{score(m.quality_score.overall)}</b><span>dataset quality score</span></div>
            </div>
            <div className="body stack">
              <p className="mono dim">{m.classification}</p>
              <p className="muted">CSV downloads as a zip: one file per table plus the data dictionary and metadata.</p>
              {Object.entries(preview.sample).map(([table, rows]) => rows.length > 0 && (
                <div key={table}>
                  <h3>{table.replace("_", " ")} · first {rows.length}</h3>
                  <div className="scroll-x"><table><thead><tr>{Object.keys(rows[0]).map((k) => <th key={k}>{k}</th>)}</tr></thead>
                    <tbody>{rows.map((r, i) => <tr key={i}>{Object.values(r).map((v, j) => <td className="mono" key={j}>{String(v ?? "")}</td>)}</tr>)}</tbody></table></div>
                </div>
              ))}
            </div>
          </Panel>

          <div className="cols-2">
            <Panel title="Applied terminology mappings">
              <table><thead><tr><th>Source name</th><th>Standard name</th><th>LOINC</th><th>Unit</th></tr></thead>
                <tbody>{m.terminology_mappings.map((t: any, i: number) => <tr key={i}><td className="mono">{t.source_name}</td><td>{t.standard_name}</td><td className="mono">{t.loinc}</td><td className="mono">{t.canonical_unit}</td></tr>)}</tbody></table>
            </Panel>
            <Panel title="Known limitations">
              <ul className="dim" style={{ margin: 0, paddingLeft: 18 }}>{m.known_limitations.map((l: string) => <li key={l}>{l}</li>)}</ul>
            </Panel>
          </div>

          <Panel title="Data dictionary">
            <div style={{ maxHeight: 320, overflow: "auto" }}>
              <table><thead><tr><th>Table</th><th>Field</th><th>Description</th><th>Type</th><th>Allowed values</th><th>Transformation</th><th>Sensitivity</th><th>Limitations</th></tr></thead>
                <tbody>{preview.data_dictionary.map((d) => <tr key={d.table + d.field}><td>{d.table}</td><td className="mono">{d.field}</td><td>{d.description}</td><td>{d.data_type}</td><td>{d.allowed_values}</td><td>{d.transformation}</td><td>{d.sensitivity}</td><td>{d.limitations}</td></tr>)}</tbody></table>
            </div>
          </Panel>
        </>
      )}

      {!!history.length && (
        <Panel title="Export history">
          <table><thead><tr><th>When (UTC)</th><th>Format</th><th>Status</th><th className="num">Patients</th></tr></thead>
            <tbody>{history.map((h) => <tr key={h.id}><td className="mono">{h.created_at.slice(0, 19).replace("T", " ")}</td><td>{h.format.toUpperCase()}</td><td><Status value={h.status} /></td><td className="num">{h.counts.patients}</td></tr>)}</tbody></table>
        </Panel>
      )}
    </div>
  );
}
