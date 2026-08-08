import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, FAULT_KINDS } from "../api/client";
import EmptyState from "../components/EmptyState";
import ExportButton from "../components/ExportButton";

export default function Incidents() {
  const [incidents, setIncidents] = useState(null);
  const [error, setError] = useState(null);
  const [faultKind, setFaultKind] = useState(FAULT_KINDS[0]);
  const [injecting, setInjecting] = useState(false);

  const load = () => api.incidents().then(setIncidents).catch((e) => setError(String(e)));
  useEffect(() => {
    load();
  }, []);

  const inject = async () => {
    setInjecting(true);
    setError(null);
    try {
      await api.injectFault(faultKind);
      await load();
    } catch (e) {
      setError(String(e));
    } finally {
      setInjecting(false);
    }
  };

  return (
    <div className="stack">
      <div className="row-between">
        <h2 className="section-title">Incidents</h2>
        <ExportButton dataset="incidents" />
      </div>

      <div className="row inject-bar">
        <span className="label-caps">Live inject</span>
        <select value={faultKind} onChange={(e) => setFaultKind(e.target.value)} className="select">
          {FAULT_KINDS.map((k) => (
            <option key={k} value={k}>
              {k}
            </option>
          ))}
        </select>
        <button onClick={inject} disabled={injecting} className="btn">
          {injecting ? "Injecting…" : "Inject into live stack"}
        </button>
      </div>

      {error && <p className="text-error">{error}</p>}
      {!error && !incidents && <p className="text-muted">Loading…</p>}

      {incidents && incidents.length === 0 && (
        <EmptyState title="No incidents yet" detail="Inject a fault above, or POST /incidents, to open one." />
      )}

      {incidents && incidents.length > 0 && (
        <table className="data-table data-table--hoverable">
          <thead>
            <tr>
              <th>Title</th>
              <th>Started</th>
              <th>Status</th>
              <th>Source</th>
              <th>Fault kind</th>
            </tr>
          </thead>
          <tbody>
            {incidents.map((i) => (
              <tr key={i.id}>
                <td>
                  <Link to={`/incidents/${i.id}`} className="link">
                    {i.title}
                  </Link>
                </td>
                <td className="cell-muted">{i.started_at}</td>
                <td>
                  <span className={i.ended_at ? "status-resolved" : "status-open"}>
                    {i.ended_at ? "resolved" : "open"}
                  </span>
                </td>
                <td className="cell-muted">{i.source}</td>
                <td className="cell-muted">{i.fault_kind ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
