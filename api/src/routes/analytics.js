import express from "express";

import { asyncHandler } from "../asyncHandler.js";
import { relay } from "../relay.js";

export function analyticsRouter(engineClient) {
  const router = express.Router();

  router.get(
    "/analytics/export",
    asyncHandler(async (req, res) => {
      const engineRes = await engineClient.get("/analytics/export", {
        searchParams: { dataset: req.query.dataset, format: req.query.format },
      });
      await relay(engineRes, res);
    })
  );

  router.get(
    "/analytics/overview",
    asyncHandler(async (req, res) => {
      const engineRes = await engineClient.get("/analytics/overview");
      await relay(engineRes, res);
    })
  );

  router.get(
    "/analytics/faults",
    asyncHandler(async (req, res) => {
      const engineRes = await engineClient.get("/analytics/faults");
      await relay(engineRes, res);
    })
  );

  return router;
}
