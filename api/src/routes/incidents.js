import express from "express";

import { asyncHandler } from "../asyncHandler.js";
import { relay } from "../relay.js";

export function incidentsRouter(engineClient) {
  const router = express.Router();

  router.get(
    "/incidents",
    asyncHandler(async (req, res) => {
      const engineRes = await engineClient.get("/incidents");
      await relay(engineRes, res);
    })
  );

  router.post(
    "/incidents",
    asyncHandler(async (req, res) => {
      const engineRes = await engineClient.post("/incidents", req.body);
      await relay(engineRes, res);
    })
  );

  // Registered before /incidents/:id — a literal "inject" segment must
  // never be swallowed by the :id param route.
  router.post(
    "/incidents/inject",
    asyncHandler(async (req, res) => {
      const engineRes = await engineClient.post("/incidents/inject", req.body);
      await relay(engineRes, res);
    })
  );

  router.get(
    "/incidents/:id",
    asyncHandler(async (req, res) => {
      const engineRes = await engineClient.get(`/incidents/${req.params.id}`);
      await relay(engineRes, res);
    })
  );

  router.post(
    "/incidents/:id/resolve",
    asyncHandler(async (req, res) => {
      const engineRes = await engineClient.post(`/incidents/${req.params.id}/resolve`, {});
      await relay(engineRes, res);
    })
  );

  router.get(
    "/incidents/:id/investigation",
    asyncHandler(async (req, res) => {
      const engineRes = await engineClient.get(`/incidents/${req.params.id}/investigation`);
      await relay(engineRes, res);
    })
  );

  return router;
}
