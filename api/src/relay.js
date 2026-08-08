/** Node is a pure gateway: whatever the Python engine returned (status,
 * JSON/CSV/empty body) is what the browser gets. */
export async function relay(engineRes, res) {
  res.status(engineRes.status);

  if (engineRes.status === 204) {
    res.end();
    return;
  }

  const contentType = engineRes.headers.get("content-type") || "";

  if (contentType.includes("text/csv")) {
    const disposition = engineRes.headers.get("content-disposition");
    if (disposition) res.setHeader("Content-Disposition", disposition);
    res.type("text/csv").send(await engineRes.text());
    return;
  }

  if (contentType.includes("application/json")) {
    res.json(await engineRes.json());
    return;
  }

  res.send(await engineRes.text());
}
