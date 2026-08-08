/** Pure function (no reads from process.env at import time) so tests can
 * pass a fake env object instead of mutating global state. */
export function loadConfig(env = process.env) {
  const operatorToken = env.BLASTWAVE_OPERATOR_TOKEN;
  const internalToken = env.BLASTWAVE_INTERNAL_TOKEN;

  if (!operatorToken) {
    throw new Error("missing required env var BLASTWAVE_OPERATOR_TOKEN");
  }
  if (!internalToken) {
    throw new Error("missing required env var BLASTWAVE_INTERNAL_TOKEN");
  }

  return {
    port: Number(env.PORT) || 8080,
    operatorToken,
    internalToken,
    // 9090 collides with Prometheus's host port mapping in the demo stack
    // (demo/docker-compose.yml), so the internal engine defaults to 9091.
    engineUrl: env.BLASTWAVE_ENGINE_URL || "http://127.0.0.1:9091",
  };
}
