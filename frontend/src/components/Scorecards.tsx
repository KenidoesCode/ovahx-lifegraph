import { Panel } from "./ui";
import type { Summary } from "../types";
import { num, pct, score } from "../utils/format";

const Meter = ({ value, before }: { value: number | null; before?: boolean }) => (
  <div className="meter" aria-hidden="true"><i className={before ? "before" : ""} style={{ width: `${value ?? 0}%` }} /></div>
);

export default function Scorecards({ summary }: { summary: Summary }) {
  const q = summary.quality;
  const d = summary.deidentification;
  if (!q) return null;
  return (
    <div className="cols-2">
      <Panel title="Data quality" aside={<span className="muted">Before → after processing</span>}>
        <div className="stack">
          <table>
            <thead><tr><th>Dimension</th><th className="num">Before</th><th /><th className="num">After</th><th /></tr></thead>
            <tbody>
              <tr><td><b>Overall</b></td><td className="num" data-testid="quality-before">{score(q.before.overall)}</td><td><Meter before value={q.before.overall} /></td><td className="num" data-testid="quality-after"><b>{score(q.after.overall)}</b></td><td><Meter value={q.after.overall} /></td></tr>
              {q.methodology.map((m) => (
                <tr key={m.key}><td title={m.definition}>{m.label}</td><td className="num">{score(q.before.dimensions[m.key])}</td><td><Meter before value={q.before.dimensions[m.key]} /></td><td className="num">{score(q.after.dimensions[m.key])}</td><td><Meter value={q.after.dimensions[m.key]} /></td></tr>
              ))}
              <tr><td>Patient linkage (high confidence)</td><td className="num">N/A</td><td /><td className="num">{score(q.linkage.high_confidence_pct)}</td><td><Meter value={q.linkage.high_confidence_pct} /></td></tr>
            </tbody>
          </table>
          <p className="dim">
            {num(q.records_evaluated)} unique laboratory records evaluated; {q.records_excluded_from_dataset} could not enter the dataset and still count against the after score.
            {" "}{q.duplicates_removed} duplicates removed. Linkage: {q.linkage.high_confidence} high confidence, {q.linkage.review_required} review required, {q.linkage.unmatched} single-source.
          </p>
          <details>
            <summary>Scoring method</summary>
            <p className="dim">The overall score is the unweighted mean of the five dimensions above. Linkage is shown separately because it cannot be measured before processing.</p>
            <ul className="dim">{q.methodology.map((m) => <li key={m.key}><b>{m.label}.</b> {m.definition}</li>)}</ul>
          </details>
        </div>
      </Panel>
      <Panel title="De-identification evaluation" aside={<span className="muted">{d.notes_evaluated} free-text notes against planted inventory</span>}>
        <div className="stack">
          <table>
            <thead><tr><th>Identifier type</th><th className="num">Planted</th><th className="num">Detected</th><th className="num">Missed</th><th className="num">False pos.</th><th className="num">Precision</th><th className="num">Recall</th></tr></thead>
            <tbody>
              {[...Object.entries(d.by_type), ["All", d.overall] as const].map(([type, r]) => (
                <tr key={type} data-testid={`deid-${type}`}><td>{type === "All" ? <b>All</b> : type.replace("_", " ")}</td><td className="num">{r.planted}</td><td className="num">{r.detected}</td><td className="num">{r.missed ? <b>{r.missed}</b> : 0}</td><td className="num">{r.false_positives}</td><td className="num">{pct(r.precision)}</td><td className="num">{pct(r.recall)}</td></tr>
              ))}
            </tbody>
          </table>
          <p className="dim">
            {d.overall.missed > 0 && <><b>{d.overall.missed} identifiers were missed</b> and remain in the redacted note text, which is why notes are withheld from the graph and from exports by default. </>}
            These figures describe templated synthetic notes only. They are not a guarantee for real clinical text.
          </p>
        </div>
      </Panel>
    </div>
  );
}
