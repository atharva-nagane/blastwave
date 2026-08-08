from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel

from blastwave_engine.agent import Caps, TimeWindow, default_reasoner, write_postmortem
from blastwave_engine.agent.tools import Tools
from blastwave_engine.api.auth import require_internal_token
from blastwave_engine.api.state import get_state

router = APIRouter(dependencies=[Depends(require_internal_token)])


class InvestigateRequest(BaseModel):
    incident_id: str


def _parse_ts(s: str) -> Optional[int]:
    try:
        return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


@router.post("/investigate")
async def start(request: Request, body: InvestigateRequest) -> dict[str, Any]:
    state = get_state(request)
    async with state.db.acquire_cm() as conn:
        cursor = await conn.execute(
            "select started_at, ended_at from incidents where id = ?", (body.incident_id,)
        )
        row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    now = int(datetime.now(timezone.utc).timestamp())
    start_unix = (_parse_ts(row["started_at"]) if row["started_at"] else None) or (now - 300)
    end_unix = (_parse_ts(row["ended_at"]) if row["ended_at"] else None) or now
    window = TimeWindow(start_unix=start_unix - 30, end_unix=end_unix)

    tools = Tools("ledger", state.runtime, state.config.prometheus_url, state.config.loki_url, state.injection_log)
    reasoner = default_reasoner(state.config.llm_api_key, state.config.llm_api_url, state.config.llm_model)
    caps = Caps(max_steps=state.config.agent_max_steps)

    try:
        inv = await reasoner.investigate(body.incident_id, tools, window, caps)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc

    postmortem = write_postmortem(inv)

    async with state.db.acquire_cm() as conn:
        await conn.execute(
            "insert into investigations "
            "(id, incident_id, root_cause, confidence, evidence_chain, postmortem, status, completed_at) "
            "values (?, ?, ?, ?, ?, ?, 'concluded', ?)",
            (
                str(uuid.uuid4()),
                body.incident_id,
                inv.root_cause,
                inv.confidence,
                json.dumps([e.model_dump() for e in inv.evidence_chain]),
                postmortem,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        await conn.commit()

    response = inv.model_dump()
    response["postmortem"] = postmortem
    return response
