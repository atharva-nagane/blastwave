import express from "express";

import { asyncHandler } from "../asyncHandler.js";
import { relay } from "../relay.js";

export function sessionsRouter(engineClient) {
  const router = express.Router();

  router.get(
    "/sessions",
    asyncHandler(async (req, res) => {
      const engineRes = await engineClient.get("/sessions");
      await relay(engineRes, res);
    })
  );

  router.post(
    "/sessions",
    asyncHandler(async (req, res) => {
      const engineRes = await engineClient.post("/sessions", req.body);
      await relay(engineRes, res);
    })
  );

  router.post(
    "/sessions/:id/submit",
    asyncHandler(async (req, res) => {
      const engineRes = await engineClient.post(`/sessions/${req.params.id}/submit`, req.body);
      await relay(engineRes, res);
    })
  );

  return router;
}
