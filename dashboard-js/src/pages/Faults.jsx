import { useEffect, useState } from "react";
import { api } from "../api/client";
import EmptyState from "../components/EmptyState";

export default function Faults() {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    api.faults().then(setRows).catch((e) => setError(String(e)));
  }, []);

  return (
    <div className="stack">
      <h2 className="section-title">§9.3 fault verification</h2>
      <p className="text-muted">
        Each row is a real run of the fault engine's integration tests against the live Ledger stack —
        proof the injector produces its documented signature and clears cleanly.
      </p>

      {error && <p className="text-error">{error}</p>}
      {!error && !rows && <p className="text-muted">Loading…</p>}

      {rows && rows.length === 0 && (
        <EmptyState
          title="No verification runs recorded"
          detail="Run the fault_verification integration tests against a live demo stack."
        />
      )}

      {rows && rows.length > 0 && (
        <table className="data-table">
          <thead>
            <tr>
              <th>Fault</th>
              <th>Target</th>
              <th>Expected signature</th>
              <th>Observed</th>
              <th>Result</th>
              <th>Run at</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id} className="align-top">
                <td className="cell-strong">{r.fault_kind}</td>
                <td className="cell-muted">{r.target_project}</td>
                <td className="cell-muted">{r.expected_signature}</td>
                <td className="cell-muted">{r.observed_signature ?? "—"}</td>
                <td>
                  <span className={r.passed ? "status-pass" : "status-fail"}>
                    {r.passed ? "passed" : "failed"}
                  </span>
                </td>
                <td className="text-muted">{r.run_at}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
