/** Thin HTTP client to the internal Python engine service. Takes the
 * fetch implementation as a parameter so tests can inject a stub instead
 * of hitting a real engine process. */
export function createEngineClient(config, fetchImpl = fetch) {
  async function request(path, { method = "GET", body, searchParams } = {}) {
    const url = new URL(path, config.engineUrl);
    if (searchParams) {
      for (const [key, value] of Object.entries(searchParams)) {
        if (value !== undefined && value !== null) {
          url.searchParams.set(key, value);
        }
      }
    }

    const headers = { Authorization: `Bearer ${config.internalToken}` };
    let requestBody;
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      requestBody = JSON.stringify(body);
    }

    return fetchImpl(url, { method, headers, body: requestBody });
  }

  return {
    get: (path, opts) => request(path, { ...opts, method: "GET" }),
    post: (path, body, opts) => request(path, { ...opts, method: "POST", body }),
  };
}
