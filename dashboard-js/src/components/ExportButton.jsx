import { useState } from "react";
import { api } from "../api/client";

export default function ExportButton({ dataset }) {
  const [busy, setBusy] = useState(false);

  return (
    <button
      disabled={busy}
      onClick={async () => {
        setBusy(true);
        try {
          await api.downloadCsv(dataset);
        } finally {
          setBusy(false);
        }
      }}
      className="btn btn-export"
    >
      {busy ? "Exporting…" : `Export ${dataset}.csv`}
    </button>
  );
}
