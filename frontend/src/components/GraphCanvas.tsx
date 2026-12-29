import cytoscape, { type Core, type ElementDefinition } from "cytoscape";
import { useEffect, useRef } from "react";
import type { GEdge, GNode } from "../types";

export const NODE_TYPES: [string, string][] = [
  ["patient", "Patient"], ["condition", "Condition"], ["lab", "Lab result"], ["medication", "Medication"],
  ["gene", "Gene"], ["protein", "Protein"], ["pathway", "Pathway"],
];

const node = (type: string, shape: string, w: number, h: number, extra: object = {}) =>
  ({ selector: `node[type="${type}"]`, style: { shape, width: w, height: h, ...extra } });

const STYLE: any[] = [
  { selector: "node", style: { label: "data(label)", color: "#F3F4F6", "font-family": "Inter Variable, sans-serif", "font-size": 10, "text-valign": "bottom", "text-margin-y": 4, "text-wrap": "wrap", "text-max-width": 110, "background-color": "#1B1F25", "border-width": 1.5, "border-color": "#A5AAB2", "text-background-color": "#101216", "text-background-opacity": 0.85, "text-background-padding": 1 } },
  node("patient", "round-rectangle", 46, 26, { "background-color": "#F3F4F6", "border-color": "#F3F4F6" }),
  node("condition", "diamond", 44, 44, { "background-color": "#737982", "border-color": "#F3F4F6" }),
  node("lab", "ellipse", 22, 22),
  node("medication", "hexagon", 34, 30, { "background-color": "#3A414C" }),
  node("gene", "rectangle", 18, 18, { "background-color": "#A5AAB2" }),
  node("protein", "round-rectangle", 24, 24),
  node("pathway", "octagon", 52, 52, { "background-color": "#101216", "border-width": 3, "border-color": "#F3F4F6" }),
  { selector: "edge", style: { width: 1, "line-color": "#4A515C", "target-arrow-color": "#4A515C", "target-arrow-shape": "triangle", "arrow-scale": 0.7, "curve-style": "bezier", "font-size": 8, color: "#A5AAB2", "text-rotation": "autorotate", "text-background-color": "#101216", "text-background-opacity": 1 } },
  { selector: "edge.labelled, edge:selected", style: { label: "data(label)" } },
  { selector: 'edge[type="PUBLISHED_RESEARCH_ASSOCIATION"], edge[type="ASSOCIATED_WITH"]', style: { "line-style": "dashed" } },
  { selector: ".new", style: { "border-style": "double", "border-width": 6, "border-color": "#F3F4F6", "line-color": "#D0C9B9" } },
  { selector: "node:selected", style: { "border-width": 4, "border-color": "#F3F4F6", "font-weight": "bold" } },
  { selector: ".dim", style: { opacity: 0.18 } },
  { selector: "node.path", style: { "border-width": 5, "border-color": "#F3F4F6" } },
  { selector: "edge.path, edge:selected", style: { width: 3, "line-color": "#F3F4F6", "target-arrow-color": "#F3F4F6" } },
  { selector: ".hidden", style: { display: "none" } },
];

interface Props {
  nodes: GNode[]; edges: GEdge[]; hidden: Set<string>; highlight: string[]; allLabels: boolean; fitSignal: number;
  selected: string | null; onSelectNode: (id: string) => void; onSelectEdge: (id: string) => void;
  positions: Map<string, { x: number; y: number }>;
}

export default function GraphCanvas(props: Props) {
  const host = useRef<HTMLDivElement>(null);
  const cy = useRef<Core | null>(null);
  const handlers = useRef(props);
  handlers.current = props;

  useEffect(() => {
    const core = cytoscape({ container: host.current, style: STYLE, minZoom: 0.15, maxZoom: 3 });
    core.on("tap", "node", (e) => handlers.current.onSelectNode(e.target.id()));
    core.on("tap", "edge", (e) => handlers.current.onSelectEdge(e.target.id()));
    core.on("free position", "node", (e) => handlers.current.positions.set(e.target.id(), { ...e.target.position() }));
    cy.current = core;
    (window as any).lifegraphCy = core; // used by the end-to-end tests to click real nodes
    const resize = new ResizeObserver(() => core.resize());
    resize.observe(host.current!);
    return () => { resize.disconnect(); core.destroy(); cy.current = null; };
  }, []);

  // Add and remove only what changed, keeping the positions of everything already on screen.
  useEffect(() => {
    const core = cy.current!;
    const { nodes, edges, positions } = props;
    const wanted = new Set([...nodes.map((n) => n.id), ...edges.map((e) => e.id)]);
    core.elements().filter((el) => !wanted.has(el.id())).remove();
    const fresh: ElementDefinition[] = [];
    const known = nodes.filter((n) => positions.has(n.id)).length;
    nodes.forEach((n, i) => {
      if (core.getElementById(n.id).nonempty()) return;
      let position = positions.get(n.id);
      if (!position) {
        const link = edges.find((e) => (e.source === n.id && positions.has(e.target)) || (e.target === n.id && positions.has(e.source)));
        const anchor = link ? positions.get(link.source === n.id ? link.target : link.source)! : { x: 0, y: 0 };
        position = { x: anchor.x + 110 * Math.cos(i * 2.4), y: anchor.y + 110 * Math.sin(i * 2.4) };
      }
      fresh.push({ group: "nodes", data: { id: n.id, label: n.label, type: n.type }, position: { ...position }, classes: n.is_new ? "new" : "" });
    });
    edges.forEach((e) => {
      if (core.getElementById(e.id).empty()) fresh.push({ group: "edges", data: { id: e.id, source: e.source, target: e.target, label: e.label, type: e.type }, classes: e.is_new ? "new" : "" });
    });
    if (!fresh.length) return;
    const added = core.add(fresh);
    const addedNodes = added.nodes();
    if (addedNodes.empty()) return;
    const locked = core.nodes().difference(addedNodes).filter((n) => positions.has(n.id()));
    locked.lock();
    core.layout({ name: "cose", animate: false, randomize: false, fit: false, nodeRepulsion: () => 12000, idealEdgeLength: () => 95, gravity: 0.4, padding: 40, nodeDimensionsIncludeLabels: true }).run();
    locked.unlock();
    core.nodes().forEach((n) => { positions.set(n.id(), { ...n.position() }); });
    core.fit(undefined, 45);
    if (core.zoom() > 1.4) { core.zoom(1.4); core.center(); }
    if (known && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      addedNodes.style("opacity", 0);
      addedNodes.animate({ style: { opacity: 1 } }, { duration: 450, complete: () => { addedNodes.removeStyle("opacity"); } });
    }
  }, [props.nodes, props.edges]);

  useEffect(() => {
    const core = cy.current!;
    core.elements().removeClass("hidden dim path labelled");
    core.nodes().filter((n) => props.hidden.has(n.data("type"))).addClass("hidden");
    if (props.allLabels) core.edges().addClass("labelled");
    const path = core.nodes().filter((n) => props.highlight.includes(n.id()));
    if (path.nonempty()) {
      const lit = path.union(path.edgesWith(path));
      core.elements().difference(lit).addClass("dim");
      lit.addClass("path labelled");
    }
    core.elements().unselect();
    if (props.selected) {
      const el = core.getElementById(props.selected);
      el.select();
      // Labelling every edge of a hub would be unreadable.
      if (el.nonempty() && el.isNode() && el.connectedEdges().length <= 8) el.connectedEdges().addClass("labelled");
    }
  }, [props.hidden, props.highlight, props.allLabels, props.selected, props.nodes, props.edges]);

  useEffect(() => { if (props.fitSignal) cy.current!.fit(undefined, 45); }, [props.fitSignal]);
  useEffect(() => {
    if (props.selected && cy.current) {
      const el = cy.current.getElementById(props.selected);
      if (el.nonempty() && el.isNode()) cy.current.center(el);
    }
  }, [props.selected]);

  return <div ref={host} className="canvas" role="application" aria-label="Biological knowledge graph. Keyboard users can navigate with the search box and the side panel." />;
}
