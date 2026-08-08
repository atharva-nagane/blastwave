import express from "express";

import { asyncHandler } from "../asyncHandler.js";
import { relay } from "../relay.js";

export function drillsRouter(engineClient) {
  const router = express.Router();

  router.get(
    "/drills",
    asyncHandler(async (req, res) => {
      const engineRes = await engineClient.get("/drills");
      await relay(engineRes, res);
    })
  );

  router.post(
    "/drills",
    asyncHandler(async (req, res) => {
      const engineRes = await engineClient.post("/drills", req.body);
      await relay(engineRes, res);
    })
  );

  return router;
}
