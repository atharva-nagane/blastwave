import { useEffect, useState } from "react";
import { api } from "../api/client";
import StatTile from "../components/StatTile";

export default function Overview() {
  const [counts, setCounts] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    api.overview().then(setCounts).catch((e) => setError(String(e)));
  }, []);

  if (error) return <p className="text-error">{error}</p>;
  if (!counts) return <p className="text-muted">Loading…</p>;

  return (
    <div className="stat-grid">
      <StatTile label="Open incidents" value={counts.open_incidents} />
      <StatTile label="Drills available" value={counts.drills_available} />
      <StatTile label="Sessions this week" value={counts.sessions_this_week} />
      <StatTile label="Weakest fault category" value={counts.weakest_fault_category ?? "—"} />
    </div>
  );
}
