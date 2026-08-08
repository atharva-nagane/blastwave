from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel

from blastwave_engine.api.auth import require_internal_token
from blastwave_engine.api.state import get_state
from blastwave_engine.runner import (
    DiagnosisSubmission,
    DrillNotFoundError,
    NotADrillProjectError,
    RunnerError,
    SessionNotFoundError,
    SessionResult,
    StartedSession,
    UnknownFaultKindError,
)

router = APIRouter(dependencies=[Depends(require_internal_token)])


class SessionSummary(BaseModel):
    id: str
    drill_id: str
    operator_id: str
    started_at: str
    submitted_at: Optional[str] = None
    score_total: Optional[float] = None


class StartRequest(BaseModel):
    drill_id: str
    operator_id: str


def _runner_status(exc: RunnerError) -> HTTPException:
    if isinstance(exc, (DrillNotFoundError, SessionNotFoundError)):
        code = status.HTTP_404_NOT_FOUND
    elif isinstance(exc, (UnknownFaultKindError, NotADrillProjectError)):
        code = status.HTTP_422_UNPROCESSABLE_ENTITY
    else:
        code = status.HTTP_500_INTERNAL_SERVER_ERROR
    return HTTPException(status_code=code, detail=str(exc))


@router.get("/sessions")
async def list_sessions(request: Request) -> list[SessionSummary]:
    state = get_state(request)
    async with state.db.acquire_cm() as conn:
        cursor = await conn.execute(
            "select id, drill_id, operator_id, started_at, submitted_at, score_total "
            "from sessions order by started_at desc"
        )
        rows = await cursor.fetchall()
    return [SessionSummary(**dict(r)) for r in rows]


@router.post("/sessions")
async def start_session(request: Request, body: StartRequest) -> StartedSession:
    state = get_state(request)
    try:
        return await state.runner.start_session(body.drill_id, body.operator_id)
    except RunnerError as exc:
        raise _runner_status(exc) from exc


@router.post("/sessions/{session_id}/submit")
async def submit(request: Request, session_id: str, body: DiagnosisSubmission) -> SessionResult:
    state = get_state(request)
    try:
        return await state.runner.submit_diagnosis(session_id, body)
    except RunnerError as exc:
        raise _runner_status(exc) from exc
