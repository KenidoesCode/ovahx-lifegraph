import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import GraphCanvas, { NODE_TYPES } from "../components/GraphCanvas";
import { ErrorNote, Status, Synthetic } from "../components/ui";
import { get } from "../services/api";
import type { GEdge, GNode, GraphData, NodeDetail, Summary } from "../types";

// Exploration survives moving between screens.
const memory = {
  nodes: [] as GNode[], edges: [] as GEdge[], positions: new Map<string, { x: number; y: number }>(),
  selected: null as string | null, run: 0 as number | null, deep: "",
};

const merge = <T extends { id: string }>(a: T[], b: T[]) => [...new Map([...a, ...b].map((x) => [x.id, x])).values()];

const Swatch = ({ type }: { type: string }) => (
  <svg viewBox="0 0 16 14" aria-hidden="true">
    {type === "patient" && <rect x="0" y="3" width="16" height="9" rx="3" fill="#F3F4F6" />}
    {type === "condition" && <path d="M8 0 15 7 8 14 1 7Z" fill="#737982" stroke="#F3F4F6" />}
    {type === "lab" && <circle cx="8" cy="7" r="5" fill="#1B1F25" stroke="#A5AAB2" />}
    {type === "medication" && <path d="M4 1H12L15.5 7 12 13H4L.5 7Z" fill="#3A414C" stroke="#A5AAB2" />}
    {type === "gene" && <rect x="4" y="3" width="8" height="8" fill="#A5AAB2" />}
    {type === "protein" && <rect x="3" y="2" width="10" height="10" rx="3" fill="#1B1F25" stroke="#A5AAB2" />}
    {type === "pathway" && <path d="M5 1h6l4 4v4l-4 4H5L1 9V5Z" fill="none" stroke="#F3F4F6" strokeWidth="2" />}
  </svg>
);

export default function Graph() {
  const [params] = useSearchParams();
  const [nodes, setNodes] = useState<GNode[]>(memory.nodes);
  const [edges, setEdges] = useState<GEdge[]>(memory.edges);
  const [selected, setSelected] = useState<string | null>(memory.selected);
  const [detail, setDetail] = useState<NodeDetail | null>(null);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [highlight, setHighlight] = useState<string[]>([]);
  const [allLabels, setAllLabels] = useState(false);
  const [fitSignal, setFit] = useState(0);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [results, setResults] = useState<GNode[] | null>(null);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [loading, setLoading] = useState(false);
  const searchBox = useRef<HTMLDivElement>(null);

  memory.nodes = nodes;
  memory.edges = edges;
  memory.selected = selected;

  const show = useCallback((data: GraphData, replace = false) => {
    if (replace) memory.positions.clear();
    setNodes((n) => (replace ? data.nodes : merge(n, data.nodes)));
    setEdges((e) => (replace ? data.edges : merge(e, data.edges)));
    setNote(data.truncated ? `${data.truncated} more neighbours not shown, to keep the view readable.` : "");
  }, []);

  const run = useCallback(async (work: () => Promise<void>) => {
    setLoading(true);
    setError(null);
    try { await work(); } catch (e: any) { setError(e.message); }
    setLoading(false);
  }, []);

  const open = (focus: string, replace = false, limit = 25) => run(async () => {
    if (replace) setHighlight([]);
    show(await get<GraphData>(`/graph/node/${encodeURIComponent(focus)}/neighbours?limit=${limit}`), replace);
    setSelected(focus);
  });

  // First visit: honour a deep link from Ask, and refresh anything changed by a new import.
  useEffect(() => {
    run(async () => {
      const s = await get<Summary>("/dashboard/summary");
      setSummary(s);
      const focus = params.getAll("focus");
      if (focus.length) {
        const ids = focus.map((f) => `focus=${encodeURIComponent(f)}`).join("&");
        show(await get<GraphData>(`/graph?${ids}&expand=false`), true);
        setHighlight(focus);
        setSelected(focus[0]);
      } else if (memory.nodes.length && memory.run !== s.latest_run) {
        const ids = memory.nodes.slice(0, 60).map((n) => `focus=${encodeURIComponent(n.id)}`).join("&");
        const refreshed = await get<GraphData>(`/graph?${ids}&expand=false`);
        const around = memory.selected ? await get<GraphData>(`/graph/node/${encodeURIComponent(memory.selected)}/neighbours?limit=60`).catch(() => null) : null;
        setNodes(merge(refreshed.nodes, around?.nodes ?? []));
        setEdges(merge(refreshed.edges, around?.edges ?? []));
      }
      memory.run = s.latest_run;
    });
  }, [params]);

  useEffect(() => {
    if (!selected || selected.includes("|")) return setDetail(null);
    get<NodeDetail>(`/graph/node/${encodeURIComponent(selected)}`).then(setDetail).catch(() => { setDetail(null); setSelected(null); });
  }, [selected, nodes]);

  useEffect(() => {
    if (results === null && !query) return;
    const t = setTimeout(() => {
      get<GNode[]>(`/graph/search?q=${encodeURIComponent(query)}${typeFilter ? `&type=${typeFilter}` : ""}`).then(setResults).catch((e) => setError(e.message));
    }, 150);
    return () => clearTimeout(t);
  }, [query, typeFilter]);

  useEffect(() => {
    const close = (e: Event) => { if (!searchBox.current?.contains(e.target as Node)) setResults(null); };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, []);

  const collapse = () => {
    // Remove neighbours of the selected node that connect to nothing else on screen.
    const degree = new Map<string, Set<string>>();
    edges.forEach((e) => [[e.source, e.target], [e.target, e.source]].forEach(([a, b]) => degree.set(a, (degree.get(a) ?? new Set()).add(b))));
    const drop = new Set([...(degree.get(selected!) ?? [])].filter((n) => degree.get(n)!.size === 1));
    drop.forEach((id) => memory.positions.delete(id));
    setNodes(nodes.filter((n) => !drop.has(n.id)));
    setEdges(edges.filter((e) => !drop.has(e.source) && !drop.has(e.target)));
  };

  const clear = () => {
    memory.positions.clear();
    setNodes([]); setEdges([]); setSelected(null); setHighlight([]); setNote("");
  };

  const openFirstMatch = () => run(async () => {
    // Search again on Enter: the listed results may still belong to an earlier keystroke.
    const found = await get<GNode[]>(`/graph/search?q=${encodeURIComponent(query)}${typeFilter ? `&type=${typeFilter}` : ""}`);
    if (!found.length) return;
    setResults(null);
    setQuery("");
    await open(found[0].id);
  });

  const edge = selected ? edges.find((e) => e.id === selected) : undefined;
  const label = (id: string) => nodes.find((n) => n.id === id)?.label ?? id;
  const newCount = nodes.filter((n) => n.is_new).length;
  const fromAsk = params.get("from") === "ask";

  return (
    <div className="graph-page">
      <div className="page-head">
        <div><h1>Biological graph</h1><p>Patient records and reference biology in one connected view. Patients are never linked to genes.</p></div>
        <div className="row">{fromAsk && <Link className="button" to="/ask">Back to query</Link>}<Synthetic /></div>
      </div>

      <div className="row">
        <div className="search" ref={searchBox}>
          <input type="search" value={query} placeholder="Search patient, gene, condition…" aria-label="Search the graph" size={30}
            onChange={(e) => setQuery(e.target.value)} onFocus={() => setResults((r) => r ?? []) }
            onKeyDown={(e) => { if (e.key === "Escape") setResults(null); if (e.key === "Enter" && query.trim()) openFirstMatch(); }} />
          {results && query && (
            <ul aria-label="Search results">
              {results.map((r) => <li key={r.id}><button onClick={() => { open(r.id); setResults(null); setQuery(""); }}><span>{r.label}</span><span className="muted">{r.type}</span></button></li>)}
              {!results.length && <li className="muted" style={{ padding: 6 }}>No matches</li>}
            </ul>
          )}
        </div>
        <select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)} aria-label="Limit search to a node type">
          <option value="">All types</option>
          {NODE_TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <select value="" aria-label="Start from a condition" onChange={(e) => e.target.value && open(e.target.value, true)}>
          <option value="">Condition cohort…</option>
          <option value="condition:T2DM">Type 2 diabetes</option>
          <option value="condition:HTN">Hypertension</option>
          <option value="condition:CKD">Chronic kidney disease</option>
        </select>
        <button disabled={!nodes.length} onClick={() => setFit((f) => f + 1)}>Fit to screen</button>
        <button disabled={!nodes.length} aria-pressed={allLabels} onClick={() => setAllLabels(!allLabels)}>Relationship labels</button>
        <button disabled={!highlight.length} onClick={() => setHighlight([])}>Clear highlight</button>
        <button disabled={!nodes.length} onClick={clear}>Reset view</button>
        <button disabled={!summary?.loaded} onClick={() => run(async () => {
          const data = await get<GraphData>("/graph/new");
          if (!data.nodes.length) return setError("No newly imported patients yet. Load the additional dataset on the Ingest screen.");
          setHighlight([]); show(data, true); setSelected(null);
        })}>Show newly imported</button>
        <span className="row" role="group" aria-label="Show node types">
          {NODE_TYPES.map(([v, l]) => (
            <label className="check" key={v}><input type="checkbox" checked={!hidden.has(v)} onChange={() => { const next = new Set(hidden); next.has(v) ? next.delete(v) : next.add(v); setHidden(next); }} />{l}</label>
          ))}
        </span>
      </div>

      <div className="graph-grid">
        <div className="canvas-wrap">
          <GraphCanvas nodes={nodes} edges={edges} hidden={hidden} highlight={highlight} allLabels={allLabels} fitSignal={fitSignal}
            selected={selected} onSelectNode={setSelected} onSelectEdge={setSelected} positions={memory.positions} />
          {!nodes.length && (
            <div className="canvas-empty">
              {summary && !summary.loaded
                ? <><p>No patient data yet.</p><Link className="button" to="/ingest">Go to Ingest</Link><p className="muted">Reference biology can still be explored.</p></>
                : <p className="dim">Choose a starting point. The whole dataset is never drawn at once.</p>}
              <div className="row">
                {summary?.loaded && <button onClick={() => open("condition:T2DM", true, 12)}>Type 2 diabetes cohort</button>}
                {summary?.loaded && <button onClick={() => open("patient:OVH-P-0001", true)}>First patient</button>}
                <button onClick={() => open("gene:INS", true)}>Gene: INS</button>
              </div>
            </div>
          )}
          <div className="canvas-note stack" aria-live="polite">
            {loading && <span className="muted">Loading…</span>}
            {note && <span className="muted">{note}</span>}
            {newCount > 0 && <span>Double-bordered nodes ({newCount}) arrived with the latest import.</span>}
            <ErrorNote message={error} />
          </div>
          <div className="legend" aria-label="Legend">
            {NODE_TYPES.map(([v, l]) => <span key={v}><Swatch type={v} />{l}</span>)}
            <span>Dashed line: reference association</span>
          </div>
        </div>

        <aside className="panel details" aria-label="Details">
          <header><h2>Details</h2>{nodes.length > 0 && <span className="muted mono">{nodes.length} nodes · {edges.length} edges</span>}</header>
          <div className="body stack">
            {edge ? (
              <>
                <b>{edge.label}</b>
                <p className="mono">{label(edge.source)} → {label(edge.target)}</p>
                <p className="dim">{edge.props.explanation}</p>
                {edge.props.verification_status && <><Status value={edge.props.verification_status} /><p className="muted">Source: {edge.props.source_database} {edge.props.source_record_id ?? ""}</p>{edge.props.evidence && <p className="dim">{edge.props.evidence}</p>}</>}
                {edge.props.statuses && <p>Record status: {edge.props.statuses.join(", ")}</p>}
                {!!edge.props.source_refs?.length && <><h3>Source records</h3><p className="mono">{edge.props.source_refs.join(" ")}</p></>}
              </>
            ) : detail ? (
              <>
                <div><b>{detail.node.label}</b><div className="muted">{detail.node.type}{detail.node.is_new && " · newly imported"}</div></div>
                <p className="dim">{detail.node.props.description}</p>
                {detail.node.props.verification_status && <Status value={detail.node.props.verification_status} />}
                <div className="row">
                  <button className="small" onClick={() => open(detail.node.id)}>Expand neighbours</button>
                  <button className="small" disabled={!nodes.some((n) => n.id === detail.node.id)} onClick={collapse}>Collapse neighbours</button>
                </div>
                <dl>
                  <dt>id</dt><dd className="mono">{detail.node.id}</dd>
                  {Object.entries(detail.node.props).filter(([k, v]) => v !== null && v !== "" && !["description", "verification_status"].includes(k))
                    .map(([k, v]) => <div key={k} style={{ display: "contents" }}><dt>{k.replace(/_/g, " ")}</dt><dd>{String(v)}</dd></div>)}
                </dl>
                {!!detail.source_refs.length && <div><h3>Source records</h3><p className="mono">{detail.source_refs.slice(0, 12).join(" ")}{detail.source_refs.length > 12 && ` and ${detail.source_refs.length - 12} more`}</p></div>}
                <div>
                  <h3>Connected ({detail.related_total})</h3>
                  <ul className="related">{detail.related.map((r, i) => (
                    <li key={i}><button onClick={() => open(r.id)}>{r.label}</button><div className="muted">{r.relationship}{r.verification_status && ` · ${r.verification_status}`}</div></li>
                  ))}</ul>
                </div>
              </>
            ) : <p className="muted">Select a node or a relationship to see what it is and where it came from.</p>}
          </div>
        </aside>
      </div>
    </div>
  );
}
