import express from "express";

import { asyncHandler } from "../asyncHandler.js";
import { relay } from "../relay.js";

export function investigateRouter(engineClient) {
  const router = express.Router();

  router.post(
    "/investigate",
    asyncHandler(async (req, res) => {
      const engineRes = await engineClient.post("/investigate", req.body);
      await relay(engineRes, res);
    })
  );

  return router;
}
