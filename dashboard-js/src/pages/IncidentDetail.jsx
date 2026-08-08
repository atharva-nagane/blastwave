import { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { api } from "../api/client";

export default function IncidentDetail() {
  const { id = "" } = useParams();
  const [incident, setIncident] = useState(null);
  const [investigation, setInvestigation] = useState(null);
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);

  const loadInvestigation = () =>
    api.investigation(id).then(setInvestigation).catch(() => setInvestigation(null));

  useEffect(() => {
    api.incident(id).then(setIncident).catch((e) => setError(String(e)));
    loadInvestigation();
  }, [id]);

  const run = async (label, fn) => {
    setBusy(label);
    setError(null);
    try {
      await fn();
      const fresh = await api.incident(id);
      setIncident(fresh);
      await loadInvestigation();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(null);
    }
  };

  if (error) return <p className="text-error">{error}</p>;
  if (!incident) return <p className="text-muted">Loading…</p>;

  return (
    <div className="stack-lg">
      <div>
        <Link to="/incidents" className="link-muted">
          ← incidents
        </Link>
        <h2 className="detail-title">{incident.title}</h2>
        <div className="detail-meta">
          {incident.alert_name} · {incident.source} · fault {incident.fault_kind ?? "—"} ·{" "}
          {incident.ended_at ? "resolved" : "open"}
        </div>
      </div>

      <div className="row">
        <button onClick={() => run("investigate", () => api.investigate(id))} disabled={!!busy} className="btn">
          {busy === "investigate" ? "Running agent…" : "Run RCA agent"}
        </button>
        {!incident.ended_at && (
          <button onClick={() => run("resolve", () => api.resolveIncident(id))} disabled={!!busy} className="btn">
            {busy === "resolve" ? "Resolving…" : "Resolve (clear fault)"}
          </button>
        )}
      </div>

      {!investigation && <p className="text-muted">No investigation yet — run the agent.</p>}

      {investigation && (
        <div className="stack-lg">
          <div className="card">
            <div className="label-caps">Root cause</div>
            <div className="card-value">
              {investigation.root_cause ?? "inconclusive — not enough evidence"}
              {investigation.confidence != null && (
                <span className="confidence-note">(confidence {investigation.confidence.toFixed(2)})</span>
              )}
            </div>
          </div>

          <div>
            <div className="section-label">Evidence chain ({investigation.evidence_chain.length})</div>
            <ol className="evidence-list stack-sm">
              {investigation.evidence_chain.map((e, i) => (
                <li key={i} className="evidence-item">
                  <span className="evidence-tool">{e.tool}</span>
                  <span className="evidence-arrow">→</span>
                  {e.inference}
                </li>
              ))}
            </ol>
          </div>

          {investigation.postmortem && (
            <div>
              <div className="section-label">Postmortem</div>
              <pre className="postmortem">{investigation.postmortem}</pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
