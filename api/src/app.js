import cors from "cors";
import express from "express";
import morgan from "morgan";

import { requireOperatorToken } from "./auth.js";
import { analyticsRouter } from "./routes/analytics.js";
import { drillsRouter } from "./routes/drills.js";
import { incidentsRouter } from "./routes/incidents.js";
import { investigateRouter } from "./routes/investigate.js";
import { sessionsRouter } from "./routes/sessions.js";

/** config and engineClient are passed in rather than imported as
 * singletons so tests can build the app against a stub engine client
 * without touching real env vars or a running Python process. */
export function createApp(config, engineClient) {
  const app = express();

  app.use(cors());
  app.use(morgan("dev"));
  app.use(express.json());

  app.get("/health", (req, res) => res.type("text/plain").send("ok"));

  const authed = express.Router();
  authed.use(requireOperatorToken(config));
  authed.use(incidentsRouter(engineClient));
  authed.use(investigateRouter(engineClient));
  authed.use(drillsRouter(engineClient));
  authed.use(sessionsRouter(engineClient));
  authed.use(analyticsRouter(engineClient));
  app.use(authed);

  // eslint-disable-next-line no-unused-vars
  app.use((err, req, res, next) => {
    console.error(err);
    res.status(502).json({ error: "upstream engine request failed" });
  });

  return app;
}
