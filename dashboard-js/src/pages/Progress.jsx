import { useEffect, useState } from "react";
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from "recharts";
import { api } from "../api/client";
import EmptyState from "../components/EmptyState";
import ExportButton from "../components/ExportButton";

export default function Progress() {
  const [sessions, setSessions] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    api.sessions().then(setSessions).catch((e) => setError(String(e)));
  }, []);

  const scored = sessions?.filter((s) => s.score_total !== null) ?? [];
  const chartData = scored
    .slice()
    .reverse()
    .map((s) => ({ started_at: s.started_at.slice(0, 10), score: s.score_total }));

  return (
    <div className="stack">
      <div className="row-between">
        <h2 className="section-title">Score over time</h2>
        <ExportButton dataset="sessions" />
      </div>

      {error && <p className="text-error">{error}</p>}

      {sessions && scored.length === 0 && (
        <EmptyState
          title="No scored sessions yet"
          detail="MTTR trend, score-over-time, and the operator × fault-category skill matrix populate once the drill runner (M4) starts recording sessions."
        />
      )}

      {scored.length > 0 && (
        <div className="chart-panel">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#262626" />
              <XAxis dataKey="started_at" stroke="#737373" fontSize={12} />
              <YAxis domain={[0, 100]} stroke="#737373" fontSize={12} />
              <Tooltip contentStyle={{ background: "#171717", border: "1px solid #262626" }} />
              <Line type="monotone" dataKey="score" stroke="#e5e5e5" strokeWidth={2} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
