from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel

from blastwave_engine.api.auth import require_internal_token
from blastwave_engine.api.state import get_state
from blastwave_engine.compiler import (
    CompilerError,
    Drill,
    IncidentNotFoundError,
    NoFaultKindError,
    UnknownFaultKindError,
    compile_from_incident,
    persist,
)

router = APIRouter(dependencies=[Depends(require_internal_token)])


class DrillSummary(BaseModel):
    id: str
    title: str
    difficulty: str
    fault_kind: str
    source_incident_id: Optional[str] = None
    created_at: str


class CompileRequest(BaseModel):
    incident_id: str


@router.get("/drills")
async def list_drills(request: Request) -> list[DrillSummary]:
    state = get_state(request)
    async with state.db.acquire_cm() as conn:
        cursor = await conn.execute(
            "select id, title, difficulty, fault_kind, source_incident_id, created_at "
            "from drills order by created_at desc"
        )
        rows = await cursor.fetchall()
    return [DrillSummary(**dict(r)) for r in rows]


@router.post("/drills")
async def compile_drill(request: Request, body: CompileRequest) -> Drill:
    state = get_state(request)
    try:
        drill = await compile_from_incident(state.db, body.incident_id)
    except IncidentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (NoFaultKindError, UnknownFaultKindError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except CompilerError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc

    try:
        await persist(state.db, drill)
    except CompilerError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc

    return drill
