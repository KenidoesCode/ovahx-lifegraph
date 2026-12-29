import { useEffect, useState, type ReactNode } from "react";
import { ErrorNote, Panel, Status } from "./ui";
import { get, post } from "../services/api";
import type { Card, ReviewItem } from "../types";

const CardCell = ({ c }: { c: Card }) => (
  <>
    <span className="mono">{c.patient_id}</span>
    <div className="muted">{c.age_band ? `age ${c.age_band} · ${c.observations} labs · ${c.conditions} conditions · ${c.medications} meds` : "merged"}</div>
    <div className="muted mono">{c.source_refs?.join(" ")}</div>
  </>
);

export function ReviewQueue({ version, onDecided }: { version: number; onDecided: () => void }) {
  const [items, setItems] = useState<ReviewItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const load = () => get<ReviewItem[]>("/review").then(setItems).catch((e) => setError(e.message));
  useEffect(() => { load(); }, [version]);

  async function decide(id: number, decision: "LINK" | "KEEP_SEPARATE") {
    setBusy(true);
    setError(null);
    try {
      await post(`/review/${id}`, { decision });
      await load();
      onDecided();
    } catch (e: any) {
      setError(e.message);
    }
    setBusy(false);
  }

  const pending = items.filter((i) => i.status === "PENDING").length;
  return (
    <Panel title="Match review queue" aside={<span className="muted" data-testid="pending-count">{pending} awaiting a human decision</span>}>
      <ErrorNote message={error} />
      {!items.length ? <p className="muted">No ambiguous matches.</p> : (
        <div className="scroll-x" style={{ maxHeight: 330, overflowY: "auto" }}>
          <table>
            <thead><tr><th>Incoming record</th><th>Possible match</th><th>Evidence</th><th>Why it is uncertain</th><th>Decision</th></tr></thead>
            <tbody>{items.map((i) => (
              <tr key={i.id}>
                <td><CardCell c={i.incoming} /></td>
                <td><CardCell c={i.candidate} /></td>
                <td className="mono">name {Math.round(i.evidence.name_similarity * 100)}%<br />birth date {i.evidence.birth_date}<br />phone {i.evidence.phone}</td>
                <td><Status value="REVIEW REQUIRED" /><div>{i.reason}</div></td>
                <td>{i.status === "PENDING" ? (
                  <div className="row">
                    <button className="small" disabled={busy} onClick={() => decide(i.id, "LINK")}>Link records</button>
                    <button className="small" disabled={busy} onClick={() => decide(i.id, "KEEP_SEPARATE")}>Keep separate</button>
                  </div>
                ) : <Status value={i.status} />}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

interface Preview { index: number; total: number; source_ref: string; patient_id: string; original: string; processed: string; planted: number; detected: number; false_positives: number }

const tags = (text: string): ReactNode[] =>
  text.split(/(\[(?:PERSON|PHONE|ADDRESS|RECORD_ID|ABHA_ID|DATE)\])/).map((part, i) => (i % 2 ? <span className="tag" key={i}>{part}</span> : part));

export function RecordPreview({ version }: { version: number }) {
  const [n, setN] = useState(1);
  const [data, setData] = useState<Preview | null>(null);
  const [missing, setMissing] = useState<string | null>(null);
  useEffect(() => {
    get<Preview>(`/ingest/preview?n=${n}`).then((d) => { setData(d); setMissing(null); }).catch((e) => { setData(null); setMissing(e.message); });
  }, [n, version]);

  return (
    <Panel title="Before and after: one synthetic note" label="Before and after" aside={data && (
      <div className="row">
        <span className="muted">{data.detected}/{data.planted} identifiers caught · {data.false_positives} false positives</span>
        <button className="small" disabled={n <= 1} onClick={() => setN(n - 1)}>Previous note</button>
        <span className="mono">{n} / {data.total}</span>
        <button className="small" disabled={n >= data.total} onClick={() => setN(n + 1)}>Next note</button>
      </div>
    )}>
      {!data ? <p className="muted">{missing}</p> : (
        <div className="cols-2">
          <div><h3>ORIGINAL SYNTHETIC SOURCE — SENSITIVE PREVIEW</h3><pre className="record" data-testid="original">{data.original}</pre></div>
          <div><h3>DE-IDENTIFIED OUTPUT · {data.patient_id} · {data.source_ref}</h3><pre className="record" data-testid="processed">{tags(data.processed)}</pre></div>
        </div>
      )}
    </Panel>
  );
}
