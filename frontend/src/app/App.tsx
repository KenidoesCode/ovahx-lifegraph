import { BrowserRouter, Navigate, NavLink, Route, Routes } from "react-router-dom";
import { Synthetic } from "../components/ui";
import Ask from "../pages/Ask";
import Export from "../pages/Export";
import Graph from "../pages/Graph";
import Ingest from "../pages/Ingest";

const HOSTED = !["localhost", "127.0.0.1"].includes(window.location.hostname);
const PAGES = [["ingest", "Ingest"], ["graph", "Graph"], ["ask", "Ask"], ["export", "Export"]];

export default function App() {
  return (
    <BrowserRouter>
      <div className="shell">
        <aside className="sidebar">
          <div className="brand">
            <img src="/symbol.svg" alt="" />
            <div><b>OVAHX</b><span>LifeGraph</span></div>
          </div>
          <nav className="nav" aria-label="Primary">
            {PAGES.map(([path, label], i) => (
              <NavLink key={path} to={`/${path}`}><span className="mono" aria-hidden="true">0{i + 1}</span>{label}</NavLink>
            ))}
          </nav>
          <div className="side-foot">
            <Synthetic />
            <p>Connecting health data into intelligence.</p>
            <p>{HOSTED ? "Public" : "Local"} demonstration. Not for clinical use.</p>
          </div>
        </aside>
        <main className="main">
          {HOSTED && <div className="notice">Public demo with synthetic data. Never upload real patient information: everything here is visible to every visitor, and it is wiped whenever the server restarts.</div>}
          <Routes>
            <Route path="/ingest" element={<Ingest />} />
            <Route path="/graph" element={<Graph />} />
            <Route path="/ask" element={<Ask />} />
            <Route path="/export" element={<Export />} />
            <Route path="*" element={<Navigate to="/ingest" replace />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  );
}
