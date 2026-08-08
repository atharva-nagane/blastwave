const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8080";
const API_TOKEN = import.meta.env.VITE_API_TOKEN ?? "";

async function request(path) {
  const res = await fetch(`${API_URL}${path}`, {
    headers: { Authorization: `Bearer ${API_TOKEN}` },
  });
  if (!res.ok) {
    throw new Error(`${path} failed: ${res.status}`);
  }
  return res.json();
}

async function post(path, body) {
  const res = await fetch(`${API_URL}${path}`, {
    method: "POST",
    headers: { Authorization: `Bearer ${API_TOKEN}`, "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    throw new Error(`${path} failed: ${res.status}`);
  }
  return res.status === 204 ? undefined : res.json();
}

export const FAULT_KINDS = [
  "net_latency",
  "net_loss",
  "cpu_pressure",
  "mem_pressure",
  "process_kill",
  "dependency_fault",
];

/** @typedef {"incidents"|"sessions"|"agent_runs"} ExportDataset */

async function downloadCsv(dataset) {
  const res = await fetch(`${API_URL}/analytics/export?dataset=${dataset}&format=csv`, {
    headers: { Authorization: `Bearer ${API_TOKEN}` },
  });
  if (!res.ok) {
    throw new Error(`export failed: ${res.status}`);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${dataset}.csv`;
  link.click();
  URL.revokeObjectURL(url);
}

export const api = {
  overview: () => request("/analytics/overview"),
  incidents: () => request("/incidents"),
  incident: (id) => request(`/incidents/${id}`),
  investigation: (id) => request(`/incidents/${id}/investigation`),
  investigate: (incidentId) => post("/investigate", { incident_id: incidentId }),
  injectFault: (faultKind) => post("/incidents/inject", { fault_kind: faultKind }),
  resolveIncident: (id) => post(`/incidents/${id}/resolve`, {}),
  drills: () => request("/drills"),
  sessions: () => request("/sessions"),
  faults: () => request("/analytics/faults"),
  downloadCsv,
};
