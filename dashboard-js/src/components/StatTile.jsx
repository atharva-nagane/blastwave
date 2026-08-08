export default function StatTile({ label, value }) {
  return (
    <div className="stat-tile">
      <div className="label-caps">{label}</div>
      <div className="stat-tile-value">{value}</div>
    </div>
  );
}
