import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ErrorNote, PageHead, Panel, Status } from "../components/ui";
import { get, post } from "../services/api";

const memory: { result: any; text: string; drug: string; condition: string; page: number; run: number | null } =
  { result: null, text: "", drug: "Losartan", condition: "CKD", page: 0, run: null };
const PAGE = 10;

export const graphLink = (ids: string[]) => `/graph?${ids.map((i) => `focus=${encodeURIComponent(i)}`).join("&")}&from=ask`;

const Facts = ({ items }: { items: [string, React.ReactNode][] }) => (
  <dl>{items.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
);

const Kidney = ({ r }: { r: any }) => (
  <article className="evidence" data-testid="evidence">
    <div className="row" style={{ justifyContent: "space-between" }}>
      <div className="row"><b className="mono">PATIENT {r.patient_id}</b><Status value={r.result} /></div>
      <Link className="button" to={graphLink(r.node_ids)}>Show path in graph</Link>
    </div>
    <Facts items={[
      ["Condition", r.condition], ["Age band", r.age_band],
      ["Earliest creatinine", `${r.earliest.value} ${r.earliest.unit} · ${r.earliest.date}`],
      ["Latest creatinine", `${r.latest.value} ${r.latest.unit} · ${r.latest.date}`],
      ["Interval", `${r.interval_days} days`], ["Increase", `${r.increase_pct}%`],
      ["Records", `${r.condition_source_ref} ${r.earliest.source_ref} ${r.latest.source_ref}`],
      ["Reported as", `${r.earliest.original_value} ${r.earliest.original_unit} → ${r.latest.original_value} ${r.latest.original_unit}`],
    ]} />
    <p className="dim">{r.reason} Dates are shifted for this patient; the interval is preserved.</p>
  </article>
);

const Medication = ({ r }: { r: any }) => (
  <article className="evidence" data-testid="evidence">
    <div className="row" style={{ justifyContent: "space-between" }}>
      <div className="row"><b className="mono">PATIENT {r.patient_id}</b><Status value={r.result} /></div>
      <Link className="button" to={graphLink(r.node_ids)}>Show path in graph</Link>
    </div>
    <Facts items={[["Condition", `${r.condition} (${r.condition_source_ref})`], ["Medication", `${r.medication} (${r.medication_source_ref})`], ["Record status", r.record_status], ["Record date", r.record_date ?? "not given"], ["Age band", r.age_band]]} />
    <p className="dim">{r.reason}</p>
  </article>
);

function Source({ s, link }: { s: any; link?: string }) {
  if (!s) return <span className="muted">none</span>;
  return (
    <div>
      {s.name}
      <div className="muted">{s.source_database}{s.source_record_id ? ` · ${s.source_record_id}` : " · no source identifier"}</div>
      <div className="row"><span className="muted">Record</span><Status value={s.verification_status} /></div>
      {s.link_status && <div className="row"><span className="muted">{link}</span><Status value={s.link_status} /></div>}
    </div>
  );
}

const Biology = ({ rows }: { rows: any[] }) => (
  <Panel title="Gene, protein and pathway associations">
    <div className="scroll-x">
      <table>
        <thead><tr><th>Gene</th><th>Protein</th><th>Pathways</th><th>Relationship</th><th /></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.gene.id} data-testid="evidence">
            <td><Source s={r.gene} /></td><td><Source s={r.protein} /></td>
            <td><div className="stack">{r.pathways.map((p: any) => <Source key={p.id} s={p} link="Gene in pathway" />)}</div></td>
            <td>{r.relationship}<div className="muted">{r.relationship_source}{r.relationship_record_id && ` · ${r.relationship_record_id}`}</div><Status value={r.relationship_status} />{r.relationship_evidence && <div className="muted">{r.relationship_evidence}</div>}</td>
            <td><Link className="button" to={graphLink(r.node_ids)}>Show path</Link></td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  </Panel>
);

export default function Ask() {
  const [templates, setTemplates] = useState<any[]>([]);
  const [result, setResult] = useState<any>(memory.result);
  const [text, setText] = useState(memory.text);
  const [drug, setDrug] = useState(memory.drug);
  const [condition, setCondition] = useState(memory.condition);
  const [page, setPage] = useState(memory.page);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [change, setChange] = useState<string | null>(null);
  Object.assign(memory, { result, text, drug, condition, page });

  useEffect(() => {
    get<any[]>("/query/templates").then(setTemplates).catch((e) => setError(e.message));
    // If data changed since the result was computed, it is stale: drop it from view.
    get<any>("/dashboard/summary").then((s) => {
      if (memory.result && memory.run !== s.latest_run) setChange("The dataset changed since this answer. Run the question again.");
    }).catch(() => {});
  }, []);

  async function run(body: object) {
    setBusy(true);
    setError(null);
    setChange(null);
    try {
      const next = await post<any>("/query/execute", body);
      const previous = memory.result;
      if (previous?.family === next.family && previous.question === next.question && next.family !== "biology") {
        const before = new Set(previous.results.map((r: any) => r.patient_id));
        const added = next.results.filter((r: any) => !before.has(r.patient_id)).map((r: any) => r.patient_id);
        if (next.count !== previous.count || added.length) setChange(`Answer changed: ${previous.count} → ${next.count}.${added.length ? ` New match: ${added.join(", ")}.` : ""}`);
      }
      setResult(next);
      setPage(0);
      memory.run = (await get<any>("/dashboard/summary")).latest_run;
    } catch (e: any) {
      setError(e.message);
      setResult(null);
    }
    setBusy(false);
  }

  const submit = (e: FormEvent) => { e.preventDefault(); if (text.trim()) run({ text }); };
  const rows: any[] = result?.results ?? [];
  const secondary: any[] = result?.age_ambiguous ?? result?.not_counted ?? [];
  const Card = result?.family === "kidney" ? Kidney : Medication;

  return (
    <div className="page">
      <PageHead title="Ask">Three structured research questions answered by deterministic rules over the connected records. This is not a chatbot.</PageHead>

      <div className="templates">
        {templates.map((t) => (
          <div key={t.id} className={`template ${result?.family === t.id ? "active" : ""}`} data-testid={`template-${t.id}`}>
            <strong>{t.text}</strong>
            <div className="row">
              {t.id === "medication" && <select aria-label="Medication" value={drug} onChange={(e) => setDrug(e.target.value)}>{t.options.map((o: string) => <option key={o}>{o}</option>)}</select>}
              {t.id === "biology" && <select aria-label="Condition" value={condition} onChange={(e) => setCondition(e.target.value)}>{t.options.map((o: any) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>}
              <button className="primary" disabled={busy} onClick={() => run({ family: t.id, ...(t.id === "medication" ? { medication: drug } : t.id === "biology" ? { condition } : {}) })}>Run question {templates.indexOf(t) + 1}</button>
            </div>
          </div>
        ))}
      </div>

      <form className="row" onSubmit={submit}>
        <input type="text" style={{ flex: 1 }} value={text} onChange={(e) => setText(e.target.value)} aria-label="Type a supported question" placeholder="Or type one of the three questions, e.g. “Which patients with hypertension are on losartan?”" />
        <button type="submit" disabled={busy || !text.trim()}>Interpret and run</button>
      </form>

      <ErrorNote message={error} />
      {error?.startsWith("I couldn't") && <div className="notice">Supported questions:<ul>{templates.map((t) => <li key={t.id}>{t.text}</li>)}</ul></div>}
      {change && <div className="notice warn" role="status" data-testid="change">{change}</div>}
      {busy && <p className="muted">Running…</p>}
      {!result && !busy && !error && <div className="empty">Run a question to see its answer and the records behind it.</div>}

      {result && (
        <>
          <Panel title="Interpreted question" flush>
            <div className="body stack">
              <p style={{ fontSize: 15 }}>{result.question}</p>
              <div className="row">{result.filters.map((f: string) => <span className="status" key={f}>{f}</span>)}</div>
              {result.rule && <p className="dim">Rule: {result.rule}</p>}
            </div>
            <div className="stats">
              <div className="stat"><b data-testid="count">{result.count}</b><span>{result.family === "biology" ? "associated genes" : "matching patients"}</span></div>
              {result.family === "biology" && <div className="stat"><b>{result.pathways.length}</b><span>condition pathways</span></div>}
              {result.family === "kidney" && <div className="stat"><b>{secondary.length}</b><span>age ambiguous</span></div>}
              {result.family === "medication" && <div className="stat"><b>{secondary.length}</b><span>historical, not counted</span></div>}
              {result.evaluated != null && <div className="stat"><b>{result.evaluated}</b><span>patients with the condition</span></div>}
            </div>
            <div className="body">
              <ul className="dim" style={{ margin: 0, paddingLeft: 18 }} aria-label="Limitations">{result.limitations.map((l: string) => <li key={l}>{l}</li>)}</ul>
              {result.excluded && <p className="muted">Excluded: {Object.entries(result.excluded).map(([k, v]) => `${k} (${v})`).join(" · ")}</p>}
            </div>
          </Panel>

          {result.family === "biology" ? (
            <>
              <Panel title="Pathways linked to the condition">
                <div className="row" style={{ alignItems: "stretch" }}>{result.pathways.map((p: any) => <div className="evidence" key={p.id}><Source s={p} link="Link to condition" /></div>)}</div>
              </Panel>
              <Biology rows={rows} />
            </>
          ) : (
            <>
              {!rows.length && <div className="empty">No patient matches this question in the current data.</div>}
              {rows.slice(page * PAGE, (page + 1) * PAGE).map((r) => <Card key={r.patient_id} r={r} />)}
              {rows.length > PAGE && (
                <div className="pager">
                  <button disabled={!page} onClick={() => setPage(page - 1)}>Previous page</button>
                  <span className="mono">page {page + 1} / {Math.ceil(rows.length / PAGE)}</span>
                  <button disabled={(page + 1) * PAGE >= rows.length} onClick={() => setPage(page + 1)}>Next page</button>
                </div>
              )}
              {!!secondary.length && (
                <details>
                  <summary>{result.family === "kidney" ? `Age ambiguous (${secondary.length}): meet the rule, but the age band cannot confirm over 50` : `Not counted (${secondary.length}): historical or unknown-status records`}</summary>
                  <div className="stack" style={{ marginTop: 10 }}>{secondary.map((r) => <Card key={r.patient_id} r={r} />)}</div>
                </details>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
