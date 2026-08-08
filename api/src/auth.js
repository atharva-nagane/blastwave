/** Single static shared-secret Bearer token, checked against
 * BLASTWAVE_OPERATOR_TOKEN. Applied to every route except GET /health. */
export function requireOperatorToken(config) {
  return (req, res, next) => {
    const header = req.get("authorization") || "";
    const token = header.startsWith("Bearer ") ? header.slice("Bearer ".length) : null;
    if (token !== config.operatorToken) {
      return res.status(401).json({ error: "unauthorized" });
    }
    next();
  };
}
